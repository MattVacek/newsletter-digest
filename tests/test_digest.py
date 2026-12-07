from email.message import EmailMessage
from types import SimpleNamespace

import pytest

import digest


def make_raw(sender="News <news@example.com>", subject="Hello", plain=None, html=None, unsubscribe=True):
    m = EmailMessage()
    m["From"], m["Subject"], m["Date"] = sender, subject, "Mon, 07 Dec 2026 06:00:00 +0100"
    if unsubscribe:
        m["List-Unsubscribe"] = "<mailto:u@example.com>"
    if plain:
        m.set_content(plain)
    if html:
        if plain:
            m.add_alternative(html, subtype="html")
        else:
            m.set_content(html, subtype="html")
    return m.as_bytes()


class FakeIMAP:
    def __init__(self, messages):
        self.messages = messages  # uid(bytes) -> raw
        self.seen, self.copied, self.created = [], [], []

    def select(self, box):
        return "OK", [b"1"]

    def uid(self, cmd, *args):
        if cmd == "search":
            return "OK", [b" ".join(self.messages)]
        if cmd == "fetch":
            return "OK", [(b"x", self.messages[args[0]])]
        if cmd == "copy":
            self.copied.append(args[0])
            return "OK", [None]
        if cmd == "store":
            self.seen.append(args[0])
            return "OK", [None]

    def create(self, name):
        self.created.append(name)
        return "NO", [b"exists"]

    def logout(self):
        pass


def settings(**kw):
    base = dict(email="me@example.com", password="pw", imap_host="i", smtp_host="s", smtp_port=465,
                recipient="me@example.com", api_key="k")
    base.update(kw)
    return digest.Settings(**base)


def test_html_only_newsletter_is_converted_to_text():
    raw = make_raw(html="<html><style>p{}</style><p>Big <a href='https://x.io/a'>news</a></p><script>x()</script></html>")
    item = digest.parse(raw, [])
    assert "Big news (https://x.io/a)" in item["content"]
    assert "x()" not in item["content"] and "p{}" not in item["content"]


def test_long_plain_text_preferred_over_html():
    raw = make_raw(plain="plain " * 100, html="<p>html version</p>")
    assert digest.parse(raw, [])["content"].startswith("plain")


def test_without_sender_list_unsubscribe_header_decides():
    assert digest.parse(make_raw(plain="x"), []) is not None
    assert digest.parse(make_raw(plain="x", unsubscribe=False), []) is None


def test_sender_list_overrides_header():
    raw = make_raw(sender="A <a@example.com>", plain="x", unsubscribe=False)
    assert digest.parse(raw, ["a@example.com"])["address"] == "a@example.com"
    assert digest.parse(make_raw(plain="x"), ["a@example.com"]) is None


def test_content_is_capped():
    raw = make_raw(plain="y" * (digest.MAX_CHARS_PER_EMAIL + 500))
    assert len(digest.parse(raw, [])["content"]) == digest.MAX_CHARS_PER_EMAIL


def test_user_message_wraps_each_newsletter():
    msg = digest.build_user_message([{"from": "A", "address": "a@x", "subject": "S", "date": "d", "content": "C"}])
    assert '<newsletter index="1">' in msg and "Subject: S" in msg


def test_summarise_uses_prompt_language_and_model():
    calls = {}

    class Client:
        class messages:
            @staticmethod
            def create(**kw):
                calls.update(kw)
                return SimpleNamespace(content=[SimpleNamespace(type="text", text=" digest ")])

    out = digest.summarise(settings(language="Czech", model="m1"), [
        {"from": "A", "address": "a@x", "subject": "S", "date": "d", "content": "C"}], client=Client)
    assert out == "digest"
    assert calls["model"] == "m1" and "Czech" in calls["system"] and "{language}" not in calls["system"]


@pytest.fixture
def mailbox(monkeypatch):
    fake = FakeIMAP({b"1": make_raw(plain="one"), b"2": make_raw(plain="private", unsubscribe=False)})
    monkeypatch.setattr(digest, "connect_imap", lambda s: fake)
    monkeypatch.setattr(digest, "summarise", lambda s, items: f"{len(items)} items")
    sent = []
    monkeypatch.setattr(digest, "send", lambda s, msg: sent.append(msg))
    return fake, sent


def test_run_sends_then_marks_only_newsletters(mailbox):
    fake, sent = mailbox
    assert digest.run(settings()) == "1 items"
    assert len(sent) == 1 and "Newsletter digest" in sent[0]["Subject"]
    assert fake.seen == [b"1"] and fake.copied == [b"1"]


def test_dry_run_sends_and_marks_nothing(mailbox, capsys):
    fake, sent = mailbox
    digest.run(settings(), dry_run=True)
    assert sent == [] and fake.seen == []
    assert "1 items" in capsys.readouterr().out


def test_failed_send_leaves_mail_unread(mailbox, monkeypatch):
    fake, _ = mailbox
    monkeypatch.setattr(digest, "send", lambda s, m: (_ for _ in ()).throw(OSError("smtp down")))
    with pytest.raises(OSError):
        digest.run(settings())
    assert fake.seen == []


def test_empty_archive_folder_only_marks_read(mailbox):
    fake, _ = mailbox
    digest.run(settings(archive_folder=""))
    assert fake.copied == [] and fake.seen == [b"1"]


def test_missing_settings_explain_what_to_run(monkeypatch):
    for k in ("EMAIL_ADDRESS", "EMAIL_APP_PASSWORD", "ANTHROPIC_API_KEY", "EMAIL_PROVIDER", "IMAP_HOST", "SMTP_HOST"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(SystemExit, match="install.py --configure"):
        digest.Settings.from_env()


def test_provider_preset_fills_servers(monkeypatch):
    monkeypatch.setenv("EMAIL_PROVIDER", "seznam")
    monkeypatch.setenv("EMAIL_ADDRESS", "a@seznam.cz")
    monkeypatch.setenv("EMAIL_APP_PASSWORD", "x")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.delenv("IMAP_HOST", raising=False)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("DIGEST_TO", raising=False)
    s = digest.Settings.from_env()
    assert (s.imap_host, s.smtp_host, s.recipient) == ("imap.seznam.cz", "smtp.seznam.cz", "a@seznam.cz")


def test_email_has_html_alternative():
    msg = digest.build_email(settings(), "# Title\n\n- point", "Subj")
    html = msg.get_body(preferencelist=("html",)).get_content()
    assert "<h1>Title</h1>" in html
