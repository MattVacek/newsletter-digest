import contextlib
import io
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import install


def test_setup_page_writes_env_without_printing_secrets(tmp_path, monkeypatch):
    monkeypatch.setattr(install, "ENV_PATH", str(tmp_path / ".env"))
    monkeypatch.setattr(install, "SENDERS_PATH", str(tmp_path / "senders.txt"))
    monkeypatch.setattr(install, "check_anthropic_key", lambda k: None if k == "sk-ant-good" else "bad key")
    monkeypatch.setattr(install, "check_mailbox",
                        lambda p, a, pw, *r: None if pw == "apppw" else "mailbox login failed")
    buf = io.StringIO()
    printed = []
    monkeypatch.setattr(install, "say", lambda m: printed.append(m))
    t = threading.Thread(target=install.run_setup_page, kwargs={"open_browser": False}, daemon=True)
    t.start()
    for _ in range(50):
        urls = [m for m in printed if m.startswith("http://127.0.0.1")]
        if urls:
            break
        time.sleep(0.1)
    url = urls[0].replace("/?", "/save?")

    def post(**d):
        return urllib.request.urlopen(url, urllib.parse.urlencode(d).encode()).read().decode()

    base = dict(provider="gmail", addr="me@gmail.com", to="", lang="Czech", senders="A@x.com\r\nb@y.com")
    try:
        urllib.request.urlopen(url.split("save?")[0])
        assert False, "page served without token"
    except urllib.error.HTTPError as e:
        assert e.code == 403
    page = post(key="sk-ant-bad", pw="apppw", **base)
    assert "bad key" in page and "sk-ant-bad" not in page
    assert "mailbox login failed" in post(key="sk-ant-good", pw="wrong", **base)
    assert "at least one" in post(key="sk-ant-good", pw="apppw", **{**base, "senders": " "})
    assert "look like email" in post(key="sk-ant-good", pw="apppw", **{**base, "senders": "notanemail"})
    assert "Saved" in post(key="sk-ant-good", pw="app pw", **base)  # spaces stripped -> apppw
    t.join(5)

    env = (tmp_path / ".env").read_text()
    assert "ANTHROPIC_API_KEY=sk-ant-good" in env and "EMAIL_APP_PASSWORD=apppw" in env
    assert "DIGEST_LANGUAGE=Czech" in env
    assert (tmp_path / "senders.txt").read_text() == "a@x.com\nb@y.com\n"
    joined = "\n".join(printed)
    assert "sk-ant-good" not in joined and "apppw" not in joined
