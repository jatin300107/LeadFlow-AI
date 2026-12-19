# LeadFlow AI chatbot

A chatbot that saves each new enquiry to a CRM, keeps the conversation going, moves the lead through stages automatically (New → Engaged → Booked), and confirms bookings.

Built on Telegram (see "Why Telegram"). Stack: Python, FastAPI, Supabase (Postgres), Gemini.

## Bot links

- Primary: [https://telegram.me/thewhycobot](https://telegram.me/thewhycobot)
- Alternative: [https://t.me/thewhycobot](https://t.me/thewhycobot)

## How it works

```
Telegram → POST /webhook (FastAPI)
  1. Check the secret-token header; reject with 403 if wrong
  2. Parse the update and answer Telegram with 200 immediately
  Background task:
  3. Dedupe by update ID (processed_messages table)
  4. Get or create the lead by contact ID (unique column, so no duplicate rows)
  5. Gemini returns an intent and a draft reply as JSON
  6. Code decides the new stage (forward only)
  7. Build the final reply (booking confirmation is a fixed template)
  8. Save stage, last message and reply to the CRM
  9. Send the reply through the Telegram API
```

## Stage rules

| Event | Result |
|---|---|
| First message from a contact | Lead created as New |
| Next real message (more than a greeting or thanks) | Engaged |
| Clear request for a call, or "yes" to our offer | Booked (fixed confirmation with the booking link) |
| Question about an existing booking | No change; answered from stored details |
| Refusal, "maybe later", questions like "can I book?" | No change |
| Voice note, image, sticker (no text) | No change; fixed "text only" reply |

Stages never move backwards. The LLM labels intent; code decides the stage.

## Project structure

```
app/
  main.py        webhook routes, background processing
  channel.py     Telegram adapter: secret check, parsing, sending
  crm.py         Supabase access: dedupe, get/create lead, update
  stages.py      stage rules (the only place they live)
  intents.py     Intent enum and strict keyword fallback
  bot.py         prompt, LLM analysis, reply composition, fallbacks
  providers.py   Gemini provider (with second-model fallback)
  exceptions.py  custom exception hierarchy
  config.py      environment settings, validated at startup
sql/schema.sql
scripts/benchmark_llm.py
tests/test_stages.py
```

## Setup

Requirements: Python 3.10+, a Supabase project, a Telegram bot token (from @BotFather), a Gemini API key.

1. `pip install -r requirements.txt`
2. Run `sql/schema.sql` in the Supabase SQL editor.
3. Copy `.env.example` to `.env` and fill it in.
4. Run: `uvicorn app.main:app --reload --port 8000`
5. Expose it with `ngrok http 8000`, then register the webhook:

```
curl -X POST "https://api.telegram.org/bot<TOKEN>/setWebhook" \
  -d "url=https://<public-url>/webhook" \
  -d "secret_token=<TELEGRAM_WEBHOOK_SECRET>" \
  -d 'allowed_updates=["message"]'
```

Check it with `getWebhookInfo`. Run the tests with `python -m pytest`.

## Environment variables

| Variable | Purpose |
|---|---|
| TELEGRAM_BOT_TOKEN | Bot token from BotFather |
| TELEGRAM_WEBHOOK_SECRET | Random string (A-Z, a-z, 0-9, _ -) checked on every request |
| SUPABASE_URL, SUPABASE_KEY | Project URL and service_role key (server only) |
| LLM_PROVIDER | `gemini` |
| GEMINI_API_KEY, GEMINI_MODEL | Gemini credentials and primary model |
| GEMINI_FALLBACK_MODEL | Optional second model used on 429/5xx |
| LLM_TIMEOUT_SECONDS | Max wait per LLM call (default 8) |
| BOOKING_LINK | Link sent in booking confirmations |

Never commit `.env`.

## Deploy (Render)

- Build: `pip install -r requirements.txt`
- Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Add the environment variables in the dashboard, then re-run `setWebhook` with the Render URL.
- The free tier sleeps after about 15 minutes idle, so an uptime monitor pings `/health` every 10 minutes.

## Failure handling

| Failure | Behaviour |
|---|---|
| LLM 429/5xx | Retry on the second model |
| LLM timeout, bad JSON or both models fail | Strict keyword rules decide intent; fixed fallback reply |
| Database or unexpected error | Generic apology reply; error logged |
| Duplicate delivery | Ignored (no second reply) |
| Telegram send fails | Logged; the CRM row is still updated |
| Wrong secret token | 403 |

Custom exceptions live in `exceptions.py` (config, webhook, CRM and LLM errors) and are translated at the boundary of each module.

## Design decisions

- **Channel adapter.** All Telegram specifics are in `channel.py`, so changing the chat platform means rewriting one file.
- **LLM decides intent, code decides stage.** Rules stay testable, and the model can't mark someone Booked on its own.
- **Fixed booking confirmation.** It never depends on model output.
- **Strict keyword fallback.** It favours missing a booking over making a wrong one.
- **Acknowledge first, process in the background.** A slow LLM never causes webhook retries.

## Known limitations

- Not load-tested.
- The prompt sees only the first message and the last reply, not the full conversation.
- The bot can't cancel a booking; it points to the booking link.
- Background tasks are in-process, so a restart loses in-flight work.
- A message is marked processed before it is handled, so a crash mid-request drops it.
- Telegram doesn't expose phone numbers; leads are keyed by chat ID.
- Free-tier Gemini returns 503s under load.

## Why Telegram

The task prefers WhatsApp. Twilio's sandbox was not accessible from my account, and my Meta WhatsApp test account was locked (error 131031). Because messaging is isolated in `channel.py`, the stage rules, CRM and AI code are unchanged between channels.