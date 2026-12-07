#!/usr/bin/env python3
"""Run the digest every day at a set time. The computer has to be on (and awake) then.

    python schedule.py                # daily at 07:00
    python schedule.py --time 18:30
    python schedule.py --status
    python schedule.py --remove

Windows uses Task Scheduler. macOS and Linux use cron. Only the standard library.
"""
import argparse
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = "NewsletterDigest"
MARK = "# newsletter-digest"
PY = os.path.join(ROOT, ".venv", "Scripts" if os.name == "nt" else "bin",
                  "pythonw.exe" if os.name == "nt" else "python")
SCRIPT = os.path.join(ROOT, "digest.py")


def windows(args):
    if args.remove:
        return subprocess.call(["schtasks", "/Delete", "/TN", NAME, "/F"])
    if args.status:
        return subprocess.call(["schtasks", "/Query", "/TN", NAME])
    cmd = f'"{PY}" "{SCRIPT}"'
    return subprocess.call(["schtasks", "/Create", "/SC", "DAILY", "/TN", NAME,
                            "/TR", cmd, "/ST", args.time, "/F"])


def cron_lines():
    r = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
    return r.stdout.splitlines() if r.returncode == 0 else []


def unix(args):
    lines = [l for l in cron_lines() if MARK not in l]
    if args.status:
        mine = [l for l in cron_lines() if MARK in l]
        print("\n".join(mine) if mine else "Not scheduled.")
        return 0
    if not args.remove:
        h, m = args.time.split(":")
        log = os.path.join(ROOT, "data", "cron.log")
        lines.append(f'{int(m)} {int(h)} * * * cd "{ROOT}" && "{PY}" "{SCRIPT}" >> "{log}" 2>&1 {MARK}')
    text = "\n".join(lines) + "\n" if lines else ""
    return subprocess.run(["crontab", "-"], input=text, text=True).returncode


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--time", default="07:00", help="HH:MM, 24-hour, local time")
    ap.add_argument("--remove", action="store_true")
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", args.time):
        sys.exit("Use --time HH:MM, for example 07:00")
    if not os.path.exists(PY):
        sys.exit("Not installed yet. Run: python install.py")
    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
    try:
        rc = windows(args) if os.name == "nt" else unix(args)
    except FileNotFoundError:
        sys.exit("No scheduler found (crontab/schtasks). On Linux install cron, e.g. sudo apt install cron.")
    if rc == 0 and not (args.remove or args.status):
        print(f"[newsletter-digest] Scheduled daily at {args.time}.")
        if sys.platform == "darwin":
            print("[newsletter-digest] On macOS the Mac must be awake at that time.")
    sys.exit(rc)


if __name__ == "__main__":
    main()
