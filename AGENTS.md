# Instructions for AI assistants installing Newsletter Digest

You are helping a person, who may not be technical, install this on their own computer so
that they get a daily email summarising their newsletters. Do as much as you can yourself.
Ask them only for what needs a human: approving commands, installing Python if it's missing,
creating an API key and an app password, and filling in the setup page.

## Hard rules

1. **Never ask the user to paste an API key or password into the chat.** If they paste one
   anyway, don't repeat it, and tell them to enter it on the setup page instead.
2. **Never read, print, cat or open `.env`**, and never put secrets in commands you run. To
   check the setup, run `digest.py --check`. It prints only OK or failed for each part.
3. Don't change application code to get the install working. Report the exact error instead.
   Editing `prompt.md` or `senders.txt` is fine if the user asks for it.

## Before you start, ask the user

- Which mailbox gets their newsletters. **Outlook/Hotmail can't be used** (Microsoft requires
  OAuth). Suggest Gmail, or a separate newsletters-only address.
- What time the digest should arrive, and in which language.
- **Which newsletter sender addresses to include.** This list is required. Only these senders
  are ever read or sent to the model. That is the point of the app, so don't suggest
  "include everything". Help them find the addresses: the "From" line of each newsletter.
  Sender addresses are not secret, so they can tell you in the chat.

## Steps

1. **Find Python 3.10+.** Try `python3 --version`, then `python --version` (on Windows also
   `py -3 --version`). Use whichever works. If none do, the user has to install it:
   - Windows: `winget install Python.Python.3.12`, or python.org/downloads (tick "Add
     python.exe to PATH"). Then open a new terminal.
   - macOS: `brew install python` if Homebrew is present, otherwise python.org/downloads.
   - Linux: `sudo apt install python3 python3-venv` or the distro equivalent.
2. **Get the code:** `git clone https://github.com/MattVacek/newsletter-digest.git`. Without
   git, download `https://github.com/MattVacek/newsletter-digest/archive/refs/heads/main.zip`
   and unzip it. Ask where the folder should go; the home folder is a good default.
3. **Install dependencies:** `python install.py --deps-only`. Takes under a minute, no input.
4. **Prepare the user** for the setup page. They need:
   - An Anthropic API key from https://console.anthropic.com/settings/keys, with a small
     prepaid credit (5 USD lasts months).
   - An **app password** for their mailbox. It is not their normal password.
     Gmail: turn on 2-step verification, then https://myaccount.google.com/apppasswords.
     Seznam: Nastavení → Hesla pro aplikace. iCloud: https://support.apple.com/102654.
     The setup page links these too.
5. **Run the setup page:** `python install.py --configure`.
   - It opens a browser tab and **blocks until the user saves the form**. Saving tests the
     API key and the mailbox login (reading and sending) before writing anything. Errors show
     on the page itself.
   - If your command runner has a short timeout, run this in the background or ask the user
     to run it in their own terminal.
   - No browser (headless or remote machine)? Add `--no-browser` and give the user the printed
     `http://127.0.0.1:...` link.
   - Success prints `Saved .env: {"ANTHROPIC_API_KEY": "set", ...}`. Those are status flags only.
6. **Try it:** `.venv/bin/python digest.py --dry-run` (Windows:
   `.venv\Scripts\python digest.py --dry-run`). It prints a digest built from the current
   unread newsletters and changes nothing in the mailbox. "Found 0 unread newsletter(s)" means
   there's nothing unread from newsletter senders right now. That isn't an error.
7. **Schedule it:** `.venv/bin/python schedule.py --time 07:00` (use the user's time; on
   Windows use the `.venv\Scripts\python` path). Confirm with `--status`.
   Tell the user the computer must be on and awake at that time.
8. **Tell the user** that the first real digest arrives at the scheduled time, and that
   `python install.py --configure` reopens the settings.

## If you can't run commands

If you're a chat assistant without a terminal, walk the user through the same steps one at a
time. Give them one command, wait for their output, then continue. Rules 1 and 2 still apply.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Could not log in to your mailbox" on the page | Wrong address, normal password instead of an app password, or IMAP disabled in the mailbox settings (Gmail: Settings → Forwarding and POP/IMAP) |
| "Reading mail works, but sending failed" | SMTP blocked or wrong port. For "Other", try 587 instead of 465 |
| `No module named venv` (Linux) | `sudo apt install python3-venv`, delete `.venv`, rerun step 3 |
| "No scheduler found" (Linux) | `sudo apt install cron` |
| Digest never arrives on schedule | Check `schedule.py --status` and `data/digest.log` / `data/cron.log`. Was the computer asleep? |
| Model not found | Have the user set `MODEL=` in `.env` to a current Claude model ID (rule 2: they edit it) |

## Layout

- `digest.py`: fetch (IMAP search per allowlisted sender, peek only) → drop messages that fail
  DKIM/SPF/DMARC → summarise
  (Claude) → send (SMTP) → only then mark as read and copy to the archive folder.
- `prompt.md`: the instructions Claude gets. `{language}` is filled in from settings.
- `install.py`: installer and local setup page (stdlib only until `.venv` exists).
- `schedule.py`: Task Scheduler on Windows, cron on macOS/Linux.
- `data/`: logs. Gitignored.
