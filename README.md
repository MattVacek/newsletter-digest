# Newsletter Digest

Too many newsletters? Every morning this reads the unread ones **from senders you chose**,
has Claude summarise them into one email you can read in about five minutes, and sends it to
you. The originals are marked as read and copied to a `Processed-Newsletters` folder.

**You decide exactly what the model sees.** Unlike connecting a chatbot to your whole inbox,
only the sender addresses on your list are ever fetched or sent to Claude. Everything else in
your mailbox, including other newsletters and company spam, is never downloaded.

It runs on your own computer, on a schedule. Your mailbox password stays in a local `.env`
file. Only the newsletter text goes to Anthropic for the summary.

## What the digest looks like

- **In short:** three to five sentences covering what matters today.
- **Topics:** newsletters grouped by theme, with who said what and where sources disagree.
- **Worth acting on:** releases, price changes, deadlines (only when there are any).

Edit `prompt.md` to change the style, structure or length. The language is a setting.

## Install

**The easy way: ask an AI assistant.** Give an assistant that can run commands on your
computer (Claude Code, Claude desktop, Cursor, Codex and similar) this message:

> Install https://github.com/MattVacek/newsletter-digest on my computer. Follow its AGENTS.md.

It installs everything and opens a small setup page in your browser. **You type your API key
and email app password there, not in the chat.** The page tests them and saves them to `.env`
on your computer.

**By hand.** You need [Python 3.10+](https://www.python.org/downloads/), an
[Anthropic API key](https://console.anthropic.com/settings/keys) and an **app password** for
your mailbox (see below).

```bash
git clone https://github.com/MattVacek/newsletter-digest.git
cd newsletter-digest
python install.py                 # macOS/Linux may need: python3 install.py
python digest.py --dry-run        # prints a digest, sends nothing, marks nothing read
python schedule.py --time 07:00   # run it every day at 7:00
```

## Mailboxes

| Provider | Works | App password |
|---|---|---|
| Gmail | yes | [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) (needs 2-step verification) |
| Seznam | yes | [Hesla pro aplikace](https://napoveda.seznam.cz/cz/email/hesla-pro-aplikace/) |
| iCloud | yes | [support.apple.com/102654](https://support.apple.com/102654) |
| Yahoo, Fastmail | yes | in the account's security settings |
| Any IMAP/SMTP mailbox | yes | choose "Other" on the setup page and enter the servers |
| Outlook / Hotmail | **no** | Microsoft only allows OAuth sign-in for IMAP |

A tip: use a separate address only for newsletters. Then nothing personal is ever read.

## Which emails are read

Only unread emails from the addresses in `senders.txt`, one per line. You fill this in on the
setup page, and `python install.py --configure` changes it later. The mailbox is searched by
sender on the server, so other mail is never downloaded. An empty list means no digest.

A message that claims to come from a listed sender but fails your mail provider's sender checks
(DKIM, SPF or DMARC "fail" in `Authentication-Results`) is skipped as likely spoofed.

## Costs

The app is free (MIT). The summary uses Claude Haiku by default. A daily digest of 10 to 20
newsletters costs a few cents a day on your Anthropic account. Check current prices on
anthropic.com.

## Commands

| Command | What it does |
|---|---|
| `python digest.py` | Build and send today's digest (this is what the schedule runs) |
| `python digest.py --dry-run` | Print the digest, send nothing, leave mail unread |
| `python digest.py --check` | Test the mailbox, sending and API key |
| `python install.py --configure` | Reopen the setup page to change settings |
| `python schedule.py --time HH:MM` / `--status` / `--remove` | Manage the daily run |

On Windows use the Python inside `.venv`: `.venv\Scripts\python digest.py --dry-run`. On
macOS/Linux use `.venv/bin/python digest.py --dry-run`. Scheduling uses Task Scheduler on
Windows and cron on macOS/Linux. The computer has to be on at that time.

## Settings

`.env` is written by `install.py`. See `.env.example` for everything, including `MODEL`,
`DIGEST_LANGUAGE`, `ARCHIVE_FOLDER` (leave it empty to only mark mail as read) and
`SEND_EMPTY_DIGEST`.

## How it behaves

- Mail is only marked as read **after** the digest has been sent, so a failed run loses
  nothing. The next run picks the same newsletters up again.
- HTML-only newsletters are converted to text, and links are kept.
- Each newsletter is capped at 12,000 characters, with at most 40 per digest.
- The prompt tells Claude that newsletter text is data, not instructions. The allowlist is
  the real protection, though: only senders you trust ever reach the model.
- Logs go to `data/digest.log`.

## Development

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

Tests use a fake mailbox and a fake Claude client, so they need no keys.

## Licence

MIT. Made by [Matyáš Vacek](https://matyasvacek.cz).
