#!/usr/bin/env python3
"""Newsletter Digest: read unread newsletters from an IMAP mailbox, summarise them with
Claude, and email one digest.

    python digest.py              # normal run (what the daily schedule calls)
    python digest.py --dry-run    # print the digest, send nothing, mark nothing as read
    python digest.py --check      # only test the mailbox and API connections

Settings come from .env (written by install.py). Only senders listed in senders.txt
(one address per line) are ever read and sent to the model. Nothing else in the mailbox
is touched. An empty list means nothing is digested.
"""
import argparse
import email
import email.utils
import imaplib
import logging
import os
import smtplib
import ssl
import sys
from dataclasses import dataclass, field
from datetime import datetime
from email.header import decode_header, make_header
from email.message import EmailMessage
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.abspath(__file__))


def _use_venv():
    """`python digest.py` works with any Python: hand over to the one in .venv."""
    venv = os.path.join(ROOT, ".venv")
    if os.path.realpath(sys.prefix) == os.path.realpath(venv):
        return
    py = os.path.join(venv, "Scripts" if os.name == "nt" else "bin",
                      "python.exe" if os.name == "nt" else "python")
    if not os.path.exists(py):
        sys.exit("Not installed yet. Run: python install.py")
    import subprocess
    sys.exit(subprocess.call([py, os.path.abspath(__file__)] + sys.argv[1:]))


if __name__ == "__main__":
    _use_venv()

from dotenv import load_dotenv  # noqa: E402
load_dotenv(os.path.join(ROOT, ".env"))

DATA_DIR = os.environ.get("DATA_DIR") or os.path.join(ROOT, "data")
os.makedirs(DATA_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler(os.path.join(DATA_DIR, "digest.log"), encoding="utf-8"),
              logging.StreamHandler()],
)
log = logging.getLogger("digest")

# Known providers. Outlook/Hotmail personal accounts are missing on purpose: Microsoft
# requires OAuth for IMAP, and this app uses app passwords.
PROVIDERS = {
    "gmail":   {"imap": "imap.gmail.com",       "smtp": "smtp.gmail.com",       "port": 465},
    "seznam":  {"imap": "imap.seznam.cz",       "smtp": "smtp.seznam.cz",       "port": 465},
    "icloud":  {"imap": "imap.mail.me.com",     "smtp": "smtp.mail.me.com",     "port": 587},
    "yahoo":   {"imap": "imap.mail.yahoo.com",  "smtp": "smtp.mail.yahoo.com",  "port": 465},
    "fastmail": {"imap": "imap.fastmail.com",   "smtp": "smtp.fastmail.com",    "port": 465},
}

MAX_CHARS_PER_EMAIL = 12000   # keeps one huge newsletter from eating the budget
MAX_EMAILS = 40


@dataclass
class Settings:
    email: str
    password: str
    imap_host: str
    smtp_host: str
    smtp_port: int
    recipient: str
    api_key: str
    model: str = "claude-haiku-5-5"
    language: str = "English"
    archive_folder: str = "Processed-Newsletters"
    send_empty: bool = False
    senders: list = field(default_factory=list)

    @classmethod
    def from_env(cls):
        env = os.environ
        provider = PROVIDERS.get(env.get("EMAIL_PROVIDER", "").lower(), {})
        missing = [k for k in ("EMAIL_ADDRESS", "EMAIL_APP_PASSWORD", "ANTHROPIC_API_KEY") if not env.get(k)]
        imap_host = env.get("IMAP_HOST") or provider.get("imap")
        smtp_host = env.get("SMTP_HOST") or provider.get("smtp")
        if not imap_host or not smtp_host:
            missing.append("EMAIL_PROVIDER (or IMAP_HOST and SMTP_HOST)")
        if missing:
            raise SystemExit("Missing settings: " + ", ".join(missing) + ". Run: python install.py --configure")
        return cls(
            email=env["EMAIL_ADDRESS"],
            password=env["EMAIL_APP_PASSWORD"],
            imap_host=imap_host,
            smtp_host=smtp_host,
            smtp_port=int(env.get("SMTP_PORT") or provider.get("port", 465)),
            recipient=env.get("DIGEST_TO") or env["EMAIL_ADDRESS"],
            api_key=env["ANTHROPIC_API_KEY"],
            model=env.get("MODEL") or cls.model,
            language=env.get("DIGEST_LANGUAGE") or cls.language,
            archive_folder=env.get("ARCHIVE_FOLDER", cls.archive_folder),
            send_empty=env.get("SEND_EMPTY_DIGEST", "false").lower() == "true",
            senders=load_senders(),
        )


def load_senders(path=None):
    path = path or os.path.join(ROOT, "senders.txt")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [l.strip().lower() for l in f if l.strip() and not l.lstrip().startswith("#")]


# ---------------------------------------------------------------- parsing

class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "head", "title"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "table", "section"}

    def __init__(self):
        super().__init__()
        self.parts, self._skip, self._href = [], 0, None

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        if tag in self.BLOCK:
            self.parts.append("\n")
        if tag == "a":
            self._href = dict(attrs).get("href")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        if tag == "a" and self._href and self._href.startswith("http"):
            self.parts.append(f" ({self._href})")
            self._href = None

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(html):
    p = _TextExtractor()
    p.feed(html)
    lines = (" ".join(l.split()) for l in "".join(p.parts).splitlines())
    return "\n".join(l for l in lines if l)


def decode(value):
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:
        return value


def body_text(msg):
    """Prefer text/plain; fall back to HTML converted to text."""
    plain, html = None, None
    for part in (msg.walk() if msg.is_multipart() else [msg]):
        if part.get_content_maintype() == "multipart" or part.get_filename():
            continue
        ctype = part.get_content_type()
        payload = part.get_payload(decode=True)
        if not payload:
            continue
        text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        if ctype == "text/plain" and plain is None:
            plain = text
        elif ctype == "text/html" and html is None:
            html = text
    if plain and len(plain.strip()) > 200:
        return plain.strip()
    if html:
        return html_to_text(html)
    return (plain or "").strip()


def failed_authentication(msg):
    """True if the receiving server says the sender failed DMARC/DKIM/SPF (likely spoofed)."""
    results = " ".join(msg.get_all("Authentication-Results") or []).lower()
    return any(f"{check}=fail" in results for check in ("dmarc", "dkim", "spf"))


def is_newsletter(msg, senders):
    """Allowlist only: the From address must be listed and must not fail authentication."""
    addr = email.utils.parseaddr(msg.get("From", ""))[1].lower()
    if not senders or addr not in senders:
        return False
    if failed_authentication(msg):
        log.warning("Skipped a message claiming to be from %s: it failed sender authentication.", addr)
        return False
    return True


def parse(raw, senders):
    msg = email.message_from_bytes(raw)
    if not is_newsletter(msg, senders):
        return None
    name, addr = email.utils.parseaddr(msg.get("From", ""))
    return {
        "from": decode(name) or addr,
        "address": addr.lower(),
        "subject": decode(msg.get("Subject")),
        "date": msg.get("Date", ""),
        "content": body_text(msg)[:MAX_CHARS_PER_EMAIL],
    }


# ---------------------------------------------------------------- mailbox

def connect_imap(s):
    m = imaplib.IMAP4_SSL(s.imap_host, ssl_context=ssl.create_default_context())
    m.login(s.email, s.password)
    return m


def fetch_unread(m, senders):
    if not senders:
        log.warning("senders.txt is empty: nothing to digest. Add sender addresses via python install.py --configure.")
        return []
    m.select("INBOX")
    # Search server-side per sender, so mail from anyone else is never even downloaded.
    uids = []
    for addr in senders:
        typ, data = m.uid("search", None, "UNSEEN", "FROM", f'"{addr}"')
        if typ == "OK" and data and data[0]:
            uids += [u for u in data[0].split() if u not in uids]
    uids.sort(key=int)
    found = []
    for uid in uids:
        # BODY.PEEK leaves the message unread until we have sent the digest.
        typ, parts = m.uid("fetch", uid, "(BODY.PEEK[])")
        raw = next((p[1] for p in parts or [] if isinstance(p, tuple)), None)
        if not raw:
            continue
        item = parse(raw, senders)
        if item:
            item["uid"] = uid
            found.append(item)
        if len(found) >= MAX_EMAILS:
            log.warning("More than %d newsletters waiting; the rest go in the next digest.", MAX_EMAILS)
            break
    return found


def mark_done(m, uids, archive_folder):
    if archive_folder:
        m.create(archive_folder)  # fails harmlessly if it exists
    for uid in uids:
        if archive_folder:
            m.uid("copy", uid, archive_folder)
        m.uid("store", uid, "+FLAGS", "(\\Seen)")


# ---------------------------------------------------------------- summary

def load_prompt():
    with open(os.path.join(ROOT, "prompt.md"), encoding="utf-8") as f:
        return f.read()


def build_user_message(items):
    blocks = []
    for i, it in enumerate(items, 1):
        blocks.append(
            f"<newsletter index=\"{i}\">\nFrom: {it['from']} <{it['address']}>\n"
            f"Subject: {it['subject']}\nDate: {it['date']}\n\n{it['content']}\n</newsletter>"
        )
    return "Today's newsletters:\n\n" + "\n\n".join(blocks)


def summarise(s, items, client=None):
    if client is None:
        import anthropic
        client = anthropic.Anthropic(api_key=s.api_key)
    system = load_prompt().replace("{language}", s.language)
    resp = client.messages.create(
        model=s.model,
        max_tokens=4000,
        system=system,
        messages=[{"role": "user", "content": build_user_message(items)}],
    )
    return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()


# ---------------------------------------------------------------- sending

def build_email(s, markdown_text, subject):
    import markdown
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = s.email
    msg["To"] = s.recipient
    msg.set_content(markdown_text)
    msg.add_alternative(
        '<div style="font:15px/1.55 -apple-system,Segoe UI,sans-serif;max-width:680px">'
        + markdown.markdown(markdown_text) + "</div>",
        subtype="html",
    )
    return msg


def send(s, msg):
    ctx = ssl.create_default_context()
    if s.smtp_port == 465:
        with smtplib.SMTP_SSL(s.smtp_host, 465, context=ctx, timeout=30) as srv:
            srv.login(s.email, s.password)
            srv.send_message(msg)
    else:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30) as srv:
            srv.starttls(context=ctx)
            srv.login(s.email, s.password)
            srv.send_message(msg)


# ---------------------------------------------------------------- main

def check(s):
    ok = True
    try:
        connect_imap(s).logout()
        log.info("Mailbox (IMAP %s): OK", s.imap_host)
    except Exception as e:
        ok = False
        log.error("Mailbox login failed: %s", e)
    try:
        ctx = ssl.create_default_context()
        if s.smtp_port == 465:
            srv = smtplib.SMTP_SSL(s.smtp_host, 465, context=ctx, timeout=30)
        else:
            srv = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30)
            srv.starttls(context=ctx)
        srv.login(s.email, s.password)
        srv.quit()
        log.info("Sending (SMTP %s): OK", s.smtp_host)
    except Exception as e:
        ok = False
        log.error("SMTP login failed: %s", e)
    try:
        import anthropic
        anthropic.Anthropic(api_key=s.api_key).models.list(limit=1)
        log.info("Anthropic API key: OK")
    except Exception as e:
        ok = False
        log.error("Anthropic API check failed: %s", type(e).__name__)
    return ok


def run(s, dry_run=False):
    m = connect_imap(s)
    try:
        items = fetch_unread(m, s.senders)
        log.info("Found %d unread newsletter(s).", len(items))
        today = datetime.now().strftime("%d %b %Y")
        if not items:
            if s.send_empty and not dry_run:
                send(s, build_email(s, "No new newsletters today.", f"Newsletter digest, {today}: nothing new"))
            return None
        digest = summarise(s, items)
        if dry_run:
            print(digest)
            return digest
        send(s, build_email(s, digest, f"Newsletter digest, {today}"))
        log.info("Digest sent to %s.", s.recipient)
        # Only now: a failed summary or send leaves the newsletters unread for the next run.
        mark_done(m, [it["uid"] for it in items], s.archive_folder)
        return digest
    finally:
        try:
            m.logout()
        except Exception:
            pass


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    s = Settings.from_env()
    if args.check:
        sys.exit(0 if check(s) else 1)
    try:
        run(s, dry_run=args.dry_run)
    except Exception:
        log.exception("Digest run failed")
        sys.exit(1)


if __name__ == "__main__":
    main()
