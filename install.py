#!/usr/bin/env python3
"""Newsletter Digest installer. Works on Windows, macOS and Linux with Python 3.10+.

    python install.py              # everything: dependencies, then the setup page
    python install.py --deps-only  # only create .venv and install dependencies
    python install.py --configure  # only open the setup page (API key, mailbox)
    python install.py --no-browser # print the setup page link instead of opening it

The setup page runs on 127.0.0.1 only. The API key and email app password you type
there are tested and written straight to .env. Nothing secret is printed to the
terminal, so an AI assistant running this script never sees them.

Uses only the standard library until the virtual environment exists.
"""
import argparse
import html
import json
import os
import secrets
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(ROOT, ".venv")
ENV_PATH = os.path.join(ROOT, ".env")
SENDERS_PATH = os.path.join(ROOT, "senders.txt")
MIN_PY = (3, 10)


def venv_python():
    if os.name == "nt":
        return os.path.join(VENV, "Scripts", "python.exe")
    return os.path.join(VENV, "bin", "python")


def say(msg):
    print(f"[newsletter-digest] {msg}", flush=True)


# ---------------------------------------------------------------- dependencies

def install_deps():
    if sys.version_info < MIN_PY:
        sys.exit(f"Python {MIN_PY[0]}.{MIN_PY[1]}+ is required, this is {sys.version.split()[0]}.")
    py = venv_python()
    if not os.path.exists(py):
        say("Creating virtual environment in .venv ...")
        subprocess.check_call([sys.executable, "-m", "venv", VENV])
    say("Installing dependencies (this can take a minute) ...")
    subprocess.check_call([py, "-m", "pip", "install", "--quiet", "--upgrade", "pip"])
    subprocess.check_call([py, "-m", "pip", "install", "--quiet", "-r", os.path.join(ROOT, "requirements.txt")])
    say("Dependencies installed.")


# ---------------------------------------------------------------- .env helpers

def read_env():
    values = {}
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    values[k.strip()] = v.strip()
    return values


def write_env(updates):
    values = read_env()
    values.update(updates)
    lines = [f"{k}={v}" for k, v in values.items()]
    tmp = ENV_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("# Written by install.py. Do not commit, do not paste into chats.\n")
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, ENV_PATH)
    if os.name != "nt":
        os.chmod(ENV_PATH, 0o600)


def check_anthropic_key(key):
    """Return None if the key works, else a short reason. Never logs the key."""
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/models?limit=1",
        headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15):
            return None
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return "Anthropic rejected this key. Check that you copied all of it."
        return f"Anthropic answered with HTTP {e.code}. Try again in a minute."
    except Exception:
        return "Could not reach api.anthropic.com. Check your internet connection."


# ---------------------------------------------------------------- setup page


def check_mailbox(provider, address, password, imap_host="", smtp_host="", smtp_port=""):
    """Log in to IMAP and SMTP with the given values. Return None or a short reason."""
    import digest
    p = digest.PROVIDERS.get(provider, {})
    s = digest.Settings(email=address, password=password,
                        imap_host=imap_host or p.get("imap", ""), smtp_host=smtp_host or p.get("smtp", ""),
                        smtp_port=int(smtp_port or p.get("port", 465)), recipient=address, api_key="")
    if not s.imap_host or not s.smtp_host:
        return "Fill in the IMAP and SMTP servers for your provider."
    try:
        digest.connect_imap(s).logout()
    except Exception:
        return ("Could not log in to your mailbox. Check the address and that you used an app password "
                "(see the link under the field), not your normal password.")
    try:
        import smtplib, ssl
        ctx = ssl.create_default_context()
        if s.smtp_port == 465:
            srv = smtplib.SMTP_SSL(s.smtp_host, 465, context=ctx, timeout=30)
        else:
            srv = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30)
            srv.starttls(context=ctx)
        srv.login(s.email, s.password)
        srv.quit()
    except Exception:
        return "Reading mail works, but sending failed. Check the SMTP server and port."
    return None


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Newsletter Digest setup</title>
<style>
 body{{font:16px/1.5 system-ui,sans-serif;max-width:560px;margin:48px auto;padding:0 20px;color:#111}}
 h1{{font-size:24px;margin:0 0 4px}} p.sub{{color:#555;margin:0 0 20px}} h2{{font-size:17px;margin:30px 0 0}}
 label{{display:block;font-weight:600;margin:16px 0 6px}}
 input,select,textarea{{width:100%;box-sizing:border-box;padding:10px;font:inherit;border:1px solid #bbb;border-radius:6px}}
 small{{color:#666;display:block;margin-top:4px}}
 button{{margin-top:26px;padding:12px 20px;font:inherit;font-weight:600;border:0;border-radius:6px;background:#111;color:#fff;cursor:pointer}}
 .err{{background:#fde8e8;border:1px solid #e99;padding:10px;border-radius:6px}}
 .ok{{background:#e6f6ea;border:1px solid #8c8;padding:14px;border-radius:6px}}
 #custom{{display:none}}
</style>
<h1>Newsletter Digest setup</h1>
<p class="sub">Everything you type here is saved only to the <code>.env</code> file on this computer.
The assistant helping you install does not see it. Saving tests the connections first, which takes a few seconds.</p>
{body}
<script>
 var sel=document.getElementById('provider'),c=document.getElementById('custom');
 function t(){{if(sel&&c)c.style.display=sel.value==='other'?'block':'none'}}
 if(sel){{sel.onchange=t;t()}}
</script>
</html>"""

HELP = {
    "gmail": "https://myaccount.google.com/apppasswords",
    "seznam": "https://napoveda.seznam.cz/cz/email/hesla-pro-aplikace/",
    "icloud": "https://support.apple.com/102654",
    "yahoo": "https://help.yahoo.com/kb/SLN15241.html",
    "fastmail": "https://www.fastmail.help/hc/en-us/articles/360058752854",
}

FORM = """{error}
<form method="post" action="/save?t={token}" autocomplete="off">
 <h2>1. Claude</h2>
 <label for="key">Anthropic API key</label>
 <input id="key" name="key" type="password" placeholder="sk-ant-..." {key_required}>
 <small>{key_hint}</small>

 <h2>2. Mailbox that receives your newsletters</h2>
 <label for="provider">Email provider</label>
 <select id="provider" name="provider">{provider_options}</select>
 <small>Outlook and Hotmail are not supported: Microsoft only allows sign-in through its own login flow.</small>
 <div id="custom">
  <label for="imap">IMAP server</label><input id="imap" name="imap" value="{imap}" placeholder="imap.example.com">
  <label for="smtp">SMTP server</label><input id="smtp" name="smtp" value="{smtp}" placeholder="smtp.example.com">
  <label for="port">SMTP port</label><input id="port" name="port" value="{port}" placeholder="465">
 </div>
 <label for="addr">Email address</label>
 <input id="addr" name="addr" type="email" value="{addr}" required>
 <label for="pw">App password</label>
 <input id="pw" name="pw" type="password" {pw_required}>
 <small>{pw_hint} Create one here: {help_links}</small>

 <h2>3. The digest</h2>
 <label for="to">Send the digest to</label>
 <input id="to" name="to" type="email" value="{to}" placeholder="same as above">
 <label for="lang">Language of the digest</label>
 <input id="lang" name="lang" value="{lang}">
 <label for="senders">Newsletter senders to digest (one address per line)</label>
 <textarea id="senders" name="senders" rows="6" placeholder="news@example.com" required>{senders}</textarea>
 <small>Only these senders are ever read or sent to Claude. Everything else in your mailbox is left alone.
 Tip: copy the address from a newsletter's "From" line.</small>
 <button>Test and save</button>
</form>"""

DONE = """<div class="ok"><b>Saved, and the connections work.</b> You can close this tab and go back to your assistant.<br>
Try it with <code>python digest.py --dry-run</code>, then set up the daily run with <code>python schedule.py</code>.</div>"""


def run_setup_page(open_browser=True):
    sys.path.insert(0, ROOT)
    import digest

    token = secrets.token_urlsafe(16)
    done = threading.Event()
    existing = read_env()
    have_key = bool(existing.get("ANTHROPIC_API_KEY"))
    have_pw = bool(existing.get("EMAIL_APP_PASSWORD"))
    senders_now = ""
    if os.path.exists(SENDERS_PATH):
        with open(SENDERS_PATH, encoding="utf-8") as f:
            senders_now = f.read()

    def form(error="", v=None):
        v = v or {}
        cur = v.get("provider", existing.get("EMAIL_PROVIDER", "gmail"))
        opts = "".join(
            f'<option value="{k}"{" selected" if k == cur else ""}>{k.capitalize()}</option>'
            for k in list(digest.PROVIDERS) + ["other"])
        links = ", ".join(f'<a href="{u}" target="_blank">{k.capitalize()}</a>' for k, u in HELP.items())
        e = html.escape
        return PAGE.format(body=FORM.format(
            token=token,
            error=f'<p class="err">{e(error)}</p>' if error else "",
            provider_options=opts,
            imap=e(v.get("imap", existing.get("IMAP_HOST", ""))),
            smtp=e(v.get("smtp", existing.get("SMTP_HOST", ""))),
            port=e(v.get("port", existing.get("SMTP_PORT", ""))),
            addr=e(v.get("addr", existing.get("EMAIL_ADDRESS", ""))),
            to=e(v.get("to", existing.get("DIGEST_TO", ""))),
            lang=e(v.get("lang", existing.get("DIGEST_LANGUAGE", "English"))),
            senders=e(v.get("senders", senders_now)),
            help_links=links,
            key_required="" if have_key else "required",
            key_hint=("A key is already saved. Leave empty to keep it." if have_key else
                      'Create one at <a href="https://console.anthropic.com/settings/keys" target="_blank">console.anthropic.com</a>. '
                      "A daily digest costs a few cents a month."),
            pw_required="" if have_pw else "required",
            pw_hint=("A password is already saved. Leave empty to keep it." if have_pw else
                     "Not your normal password: an app password made for this program."),
        ))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, body, code=200):
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _token_ok(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            return secrets.compare_digest(q.get("t", [""])[0], token)

        def do_GET(self):
            if not self._token_ok():
                return self._send("Open the link printed by install.py.", 403)
            self._send(form())

        def do_POST(self):
            if not self._token_ok():
                return self._send("Forbidden", 403)
            length = int(self.headers.get("Content-Length", 0))
            raw = urllib.parse.parse_qs(self.rfile.read(length).decode("utf-8"), keep_blank_values=True)
            v = {k: raw.get(k, [""])[0].strip() for k in
                 ("key", "provider", "imap", "smtp", "port", "addr", "to", "lang", "senders")}
            pw = raw.get("pw", [""])[0].strip().replace(" ", "")  # Gmail shows app passwords with spaces
            safe_v = {k: x for k, x in v.items() if k != "key"}  # never echo secrets back into the page

            key = v["key"] or existing.get("ANTHROPIC_API_KEY", "")
            pw = pw or existing.get("EMAIL_APP_PASSWORD", "")
            if not key:
                return self._send(form("Paste your Anthropic API key.", safe_v))
            if not pw:
                return self._send(form("Enter an app password for your mailbox.", safe_v))
            sender_list = [l.strip() for l in v["senders"].splitlines() if l.strip() and not l.strip().startswith("#")]
            if not sender_list:
                return self._send(form("Add at least one newsletter sender address.", safe_v))
            bad = [a for a in sender_list if "@" not in a or " " in a]
            if bad:
                return self._send(form("These don't look like email addresses: " + ", ".join(bad), safe_v))
            if v["provider"] != "other":
                v["imap"] = v["smtp"] = v["port"] = ""
            if v["key"]:
                problem = check_anthropic_key(v["key"])
                if problem:
                    return self._send(form(problem, safe_v))
            problem = check_mailbox(v["provider"], v["addr"], pw, v["imap"], v["smtp"], v["port"])
            if problem:
                return self._send(form(problem, safe_v))

            write_env({
                "ANTHROPIC_API_KEY": key,
                "EMAIL_PROVIDER": v["provider"],
                "IMAP_HOST": v["imap"], "SMTP_HOST": v["smtp"], "SMTP_PORT": v["port"],
                "EMAIL_ADDRESS": v["addr"],
                "EMAIL_APP_PASSWORD": pw,
                "DIGEST_TO": v["to"],
                "DIGEST_LANGUAGE": v["lang"] or "English",
            })
            with open(SENDERS_PATH, "w", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(a.lower() for a in sender_list) + "\n")
            self._send(PAGE.format(body=DONE))
            done.set()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    url = f"http://127.0.0.1:{server.server_address[1]}/?t={token}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    say("Setup page is ready. Fill it in, in your browser:")
    say(url)
    if open_browser:
        webbrowser.open(url)
    say("Waiting for the form to be saved (Ctrl+C to cancel) ...")
    try:
        done.wait()
    except KeyboardInterrupt:
        say("Cancelled. Nothing was saved.")
        sys.exit(1)
    server.shutdown()
    env = read_env()
    status = {k: ("set" if env.get(k) else "missing")
              for k in ("ANTHROPIC_API_KEY", "EMAIL_ADDRESS", "EMAIL_APP_PASSWORD")}
    say("Saved .env: " + json.dumps(status))
    say("Next: python digest.py --dry-run   then   python schedule.py --time 07:00")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--deps-only", action="store_true")
    ap.add_argument("--configure", action="store_true")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    if not args.configure:
        install_deps()
    if args.deps_only:
        return
    in_venv = os.path.abspath(sys.executable) == os.path.abspath(venv_python())
    if not in_venv:
        if not os.path.exists(venv_python()):
            sys.exit("No .venv yet. Run: python install.py --deps-only")
        cmd = [venv_python(), os.path.abspath(__file__), "--configure"]
        if args.no_browser:
            cmd.append("--no-browser")
        sys.exit(subprocess.call(cmd))
    run_setup_page(open_browser=not args.no_browser)


if __name__ == "__main__":
    main()
