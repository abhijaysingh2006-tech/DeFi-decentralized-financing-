# Alerting & Multi-Channel Notifications (`docs/alerts.md`)

## 1. Zero-Key In-App Alarm (Built-In)
With zero external keys, the web app provides a full severity-based alarm system:
- **Info**: Quiet toast notification.
- **Warning**: Toast + bell badge + soft Web Audio chime.
- **Critical**: Looping Web Audio alarm (generated locally, no audio files), red banner, full-screen accessible modal (`Escape` closes), flashing browser tab title, and mobile Vibration API.
- **Controls**: Top-bar **Enable alarm sound** toggle, **Test alarm**, volume slider, **Acknowledge**, **Snooze** (`15m` / `1h` / `Until tomorrow`), **Mute all 1h**, configurable re-alarm escalation, and cross-tab sync via `BroadcastChannel`.

## 2. Outbound Channels (`.env` Only — Never Stored in Browser)
| Channel | Required `.env` Variables | Notes |
|---|---|---|
| **Telegram** | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Free via `@BotFather`. Uses HTML escaping. |
| **Discord** | `DISCORD_WEBHOOK_URL` | Free `https://` webhook URL. |
| **ntfy Push** | `NTFY_TOPIC` (opt: `NTFY_SERVER`, `NTFY_TOKEN`) | Free mobile/desktop push app. |
| **Email (SMTP)** | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `ALERT_EMAIL_TO` | Sends both plain-text and HTML emails. |
| **Web Push** | `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` | Subscribe/unsubscribe via Settings > Notifications. |
| **HMAC Webhook** | `ALERT_WEBHOOK_URL`, `ALERT_WEBHOOK_SECRET` | `https://` only (SSRF-guarded), `X-Signature-256`. |
| **Twilio SMS/WhatsApp** | `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM`, `ALERT_PHONE_TO` | **Paid/trial only**; trial accounts only message verified numbers. |

## 3. Quiet Hours, Demo Safety & Reliability
- **Quiet Hours**: Default `23:00–07:00 Asia/Kolkata` — only `Critical` alerts dispatch externally.
- **Demo Safety**: Demo alerts stay in-app by default. Enabling **"Send demo alerts to my channels"** in Settings tags every external message with `[DEMO - SAMPLE DATA]`.
- **Reliability**: Exponential backoff + jitter, per-channel rate limiting & 60s circuit breaker, dead-letter tracking (`dlq`), and a **Resend** button in Alert Center.
