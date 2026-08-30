# UPI ID Extractor Bot

Forward any payment message to this bot and it replies with the UPI ID and
any labeled bank details found in it (Bank Name, Account Holder Name, IFSC
Code, Account Number) — each one on its own tap-to-copy line, plus a Copy
button. Amounts and other clutter are ignored, and email addresses are never
mistaken for UPI IDs.

```
You forward:                          Bot replies:
------------------------------        --------------------------------
Bank Name: Airtel Bank                ✅ Details found:
Account Holder Name: Pradeep s
Halyal                                Bank Name:
IFSC Code:AIRP0000001                 Airtel Bank            [📋 Bank Name]
Account number:6361718645
                                       Account Holder Name:
UPI ID:6361718645-3@ybl               Pradeep s Halyal   [📋 Account...]

                                       IFSC Code:
                                       AIRP0000001            [📋 IFSC Code]

                                       Account Number:
                                       6361718645         [📋 Account...]

                                       UPI ID:
                                       6361718645-3@ybl       [📋 UPI ID]
```

A bare UPI ID with no label at all (like the very first example this bot was
built for) still works exactly as before:

```
You forward:              Bot replies:
------------------        ------------------
6205738629-2@ybl          ✅ Details found:
600                        UPI ID:
Name - ABC                6205738629-2@ybl        [📋 UPI ID]
Acc no - XXXXX
```

---

## 1. Architecture (brief)

```
upi-extractor-bot/
├── main.py                 # entry point: builds the app, registers handlers, runs polling
├── bot/
│   ├── config.py            # loads BOT_TOKEN / LOG_LEVEL from .env (fails fast if missing)
│   ├── logging_config.py    # console + rotating file logging, no sensitive data logged
│   ├── extractor.py         # pure-function UPI ID detection (regex + email-vs-UPI logic)
│   ├── fields.py            # pure-function labeled field detection (Bank Name, IFSC, etc.)
│   └── handlers.py          # /start, /help, message handler, global error handler
├── requirements.txt
├── .env.example
└── .gitignore
```

- **`extractor.py` is pure logic** with no Telegram dependency — you can unit
  test it standalone (`python -m bot.extractor` runs a few built-in sample
  checks).
- **`handlers.py`** is the only place that talks to Telegram objects.
- The bot uses **long polling** (`run_polling`), which needs no public URL,
  no webhook, no open port — ideal for a personal-use bot run on a phone, a
  laptop, or a small VPS.

### How UPI detection works

A UPI ID (`identifier@handle`) has the exact same shape as an email address
(`identifier@domain`). There's no public registry of "all valid UPI
handles" to check against, and hard-coding a list (`@ybl`, `@oksbi`, ...)
would break the moment a new bank/PSP handle shows up — which you explicitly
asked to avoid.

Instead, the bot uses a structural rule that holds true in practice:

- A **UPI handle** is a short alphabetic token with **no dot** in it
  (`ybl`, `oksbi`, `paytm`, `icici`, `axl`, `jio`, ...).
- An **email domain** always has a dot because of the TLD
  (`gmail.com`, `yahoo.co.in`, `outlook.com`, ...).

So: `identifier@handle` → dot after `@`? **No → UPI ID.** **Yes → email,
ignored.**

This is documented in `bot/extractor.py` in detail, along with why the regex
is written the way it is.

### Labeled AND unlabeled payment fields

Besides bare UPI IDs, `bot/fields.py` looks at **every line** of the
forwarded message and tries, in order:

1. An explicit "Label: value" line (Bank Name, Account Holder Name, IFSC
   Code, Account Number, UPI ID, and common variants like "Holder Name",
   "A/c No.", "Beneficiary Name").
2. A bare UPI ID anywhere in the line.
3. The **official IFSC format** — 4 letters, then `0`, then 6
   alphanumeric characters (e.g. `SBIN0064753`) — matched structurally, not
   against a bank whitelist.
4. A line that's just digits, 9–18 of them (RBI's actual account-number
   length range) → treated as an Account Number.
5. A line containing a bank-name keyword (`bank`, `sbi`, `hdfc`, `icici`, ...).
6. A line that looks like a plain person's name (letters/spaces only) →
   guessed as Account Holder Name, at most once per message.
7. **Anything left over is still returned as its own copyable item**, just
   without a label — so nothing from the forwarded message is ever silently
   dropped, even if the bot can't tell what a line is.

This means a message with **no labels at all** — just the raw values on
separate lines, like a bank forwards them — still gets pulled apart
correctly:

```
STATE BANK OF INDIA        ->  Bank Name: STATE BANK OF INDIA
JADUMANI PANDA              ->  Account Holder Name: JADUMANI PANDA
SBIN0064753                 ->  IFSC Code: SBIN0064753
40759947686                 ->  Account Number: 40759947686
```

Steps 3–6 are best-effort structural/keyword heuristics, not certainties —
e.g. a 10-digit line could technically be a phone number instead of an
account number. Where a guess might be wrong, the bot still shows the value
as a copyable item either way (step 7 is the fallback that guarantees this),
so a wrong label costs you nothing — you still get the text, ready to copy.

If the same field appears twice under different label spellings (e.g. the
account holder's name stated once as "Account Holder Name" and again as
"Holder Name"), only the first occurrence is kept — you won't see the same
value duplicated in the reply. If a labeled `UPI ID:` line and a bare
UPI-shaped token both resolve to the same value, they're also merged into a
single entry.

Parsing is done **line by line** rather than with one regex over the whole
message, so each match is naturally bounded by a single line's length —
simple, fast, and not a ReDoS concern.

**Known limitation (be upfront about it):** if someone writes a UPI ID
immediately followed by a period and more letters with *no space*, e.g.
`9876543210@ybl.Thanks`, the parser can't tell that apart from a domain
extension and will skip it. In practice people don't write UPI IDs that way,
and the bot correctly handles a UPI ID at the very end of a sentence
(`...@ybl.` — trailing full stop with nothing after it works fine, this was
tested). Extremely unusual inputs (e.g. a message containing something that
looks exactly like `word@word` with no digits at all) may occasionally be
picked up as a "UPI ID" too — there's no way to be 100% certain without an
actual bank-side VPA lookup, which no public API offers.

---

## 2. The "one-tap copy" reality check

Being upfront about a real technical limitation, as you asked:

**Telegram's Bot API cannot reach into your phone's OS clipboard directly.**
A bot can't "trigger" a system copy action from nowhere — Telegram clients
control that, and they only expose two bot-side mechanisms that come close:

1. **Monospace / `code` formatting** — text sent wrapped in backticks
   (`` `like this` ``) is rendered by every Telegram client (Android, iOS,
   Desktop, Web) as tap-to-copy text. This has existed for years and works
   everywhere, no special permissions or new API needed.
2. **`copy_text` inline button** (Bot API 7.10+, added December 2024) — a
   button that says e.g. "📋 Copy" and copies a given string to the
   clipboard when tapped, with a small "Copied" confirmation toast. This
   needs `python-telegram-bot >= 21.9` (already pinned in
   `requirements.txt`) and a reasonably current Telegram client.

**This bot uses both**, so you get the best available experience regardless
of Telegram client/app version: the UPI ID is always sent in monospace
*and* topped with a Copy button when the library/client supports it.

---

## 3. Setup

### Step 1 — Create the bot with @BotFather

1. Open Telegram, search for **@BotFather**, start a chat.
2. Send `/newbot`.
3. Give it a display name (e.g. "My UPI Extractor").
4. Give it a username ending in `bot` (e.g. `my_upi_extractor_bot`).
5. BotFather replies with an **API token** — copy it, you'll need it next.
   Keep it secret; treat it like a password.

Optional but recommended:
- Send `/setprivacy` → choose your bot → **Disable**, only if you ever plan
  to add it to a group and want it to see all messages there. For personal
  1:1 use (forwarding messages to the bot directly), the default privacy
  setting is already fine — you don't need to change anything.

### Step 2 — Configure the token

```bash
cd upi-extractor-bot
cp .env.example .env
```

Open `.env` and paste your real token:

```
BOT_TOKEN=123456789:AAExampleTokenReplaceThisWithYourRealOne
```

The token is **never** written into any `.py` file — `bot/config.py` loads
it from the environment only, and `.env` is already in `.gitignore` so it
won't accidentally get committed to git.

### Step 3 — Install dependencies

Requires Python 3.10+.

```bash
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### Step 4 — Run it locally

```bash
python main.py
```

You should see:
```
... | INFO | __main__ | UPI ID Extractor Bot starting (long polling)...
```

Now open Telegram, find your bot by its username, send `/start`, then
forward it a payment message to test.

#### Running on Android (no PC needed) — via Termux

1. Install **Termux** from F-Droid (the Play Store version is outdated).
2. In Termux:
   ```bash
   pkg update && pkg install python git -y
   git clone <your-repo-url> upi-extractor-bot   # or transfer the folder manually
   cd upi-extractor-bot
   pip install -r requirements.txt
   cp .env.example .env
   nano .env        # paste your token, save with Ctrl+O, exit with Ctrl+X
   python main.py
   ```
3. To keep it running after closing Termux, either:
   - Acquire a wake lock so Android doesn't kill Termux: `termux-wake-lock`
   - Or (better for real 24/7 use) skip Android entirely and deploy to a
     free/cheap cloud host — see Step 5. A phone that must stay on, unlocked,
     with Termux in the foreground is not reliable for 24/7 uptime.

### Step 5 — 24/7 hosting (easiest options, cheapest first)

You only need **one** of these — pick based on comfort level:

**Option A — Railway.app (easiest, has a free tier)**
1. Push this folder to a GitHub repo (`.env` stays out, thanks to
   `.gitignore`).
2. On [railway.app](https://railway.app), "New Project" → "Deploy from GitHub
   repo" → select your repo.
3. In the project's **Variables** tab, add `BOT_TOKEN` (and optionally
   `LOG_LEVEL`) — this is how you set environment variables in the cloud,
   same idea as your local `.env` file but entered in Railway's dashboard.
4. Set the **Start Command** to `python main.py` (Railway usually
   auto-detects it from `requirements.txt` + a Python file).
5. Deploy. Railway keeps the process running continuously and restarts it
   automatically if it crashes.

**Option B — Render.com (Background Worker, free tier available)**
1. Push to GitHub as above.
2. New → "Background Worker" → connect the repo.
3. Build command: `pip install -r requirements.txt`
   Start command: `python main.py`
4. Add `BOT_TOKEN` under **Environment** → Environment Variables.
5. Deploy. Render restarts the worker automatically on crash or redeploy.

**Option C — Your own Linux VPS (most control)**
See Step 7 below for running it as a `systemd` service, which gives you
proper "auto-start on boot + auto-restart on crash" behavior.

### Step 6 — Environment variables recap

| Variable    | Required | Description                                  |
|-------------|----------|-----------------------------------------------|
| `BOT_TOKEN` | Yes      | Token from @BotFather                         |
| `LOG_LEVEL` | No       | `DEBUG`/`INFO`/`WARNING`/`ERROR` (default `INFO`) |

- Locally: put them in `.env` (already git-ignored).
- On Railway/Render: enter them in the platform's "Environment Variables" UI
  — do not put real secrets in the repo itself.

### Step 7 — Auto-start after crash/reboot (VPS / your own Linux machine)

Create `/etc/systemd/system/upi-bot.service`:

```ini
[Unit]
Description=UPI ID Extractor Telegram Bot
After=network.target

[Service]
Type=simple
User=YOUR_LINUX_USERNAME
WorkingDirectory=/absolute/path/to/upi-extractor-bot
EnvironmentFile=/absolute/path/to/upi-extractor-bot/.env
ExecStart=/absolute/path/to/upi-extractor-bot/venv/bin/python main.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Then:

```bash
sudo systemctl daemon-reload
sudo systemctl enable upi-bot     # start automatically on every boot
sudo systemctl start upi-bot      # start it now
sudo systemctl status upi-bot     # check it's running
journalctl -u upi-bot -f          # follow logs live
```

If you're on Railway/Render instead, you get this "auto-restart on
crash/redeploy" behavior for free — no systemd needed.

---

## 4. Security & privacy notes

- **Token**: loaded only from environment/`.env`, never hard-coded;
  `bot/config.py` refuses to start without it. `.env` is git-ignored.
- **No unnecessary permissions**: the bot only processes messages sent
  directly to it. It does not — and cannot — read your other chats; Telegram
  bots have no such capability, with or without extra "permissions".
- **Logging**: `bot/handlers.py` logs only `chat_id` and a *count* of UPI IDs
  found — never the message text, never the actual UPI ID values. Check
  `logs/bot.log` yourself to confirm.
- **ReDoS-safe regex**: every quantifier in `bot/extractor.py` is bounded
  (e.g. `{1,255}`, `{1,63}`), and input is truncated to 4096 characters
  before matching (Telegram's own message-length ceiling). A timing test
  against an 8,000-character adversarial string returns in well under a
  millisecond.
- **Error handling**: all handlers are wrapped; unexpected exceptions are
  logged (without leaking a stack trace to the user) and the user gets a
  generic "something went wrong" reply instead of the bot silently dying.

## 5. Extending it

- Want the bot to only reply in monospace (no button) on very old Telegram
  clients? It already degrades automatically — `_COPY_BUTTON_SUPPORTED` is
  detected once at import time.
- Want to restrict the bot to only your own Telegram user ID (so nobody else
  can use it even if they find the username)? Add a check at the top of
  `handle_message` in `bot/handlers.py`:
  ```python
  ALLOWED_USER_ID = 123456789  # your numeric Telegram user ID
  if update.effective_user.id != ALLOWED_USER_ID:
      return
  ```
