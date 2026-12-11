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


## Phone-Grade Alarm Mode (Telegram + ntfy)

### Honest Limits
Mobile operating systems (Android and iOS) control notification sounds and Do Not Disturb (DND) locally — a backend server cannot force a siren through OS-level DND. Instead, Phone Alarm Mode combines:
1. **Repeat-Until-Ack (`AlarmManager`)**: Critical alerts re-send every `ALARM_REPEAT_INTERVAL_MINUTES` (default `2`, capped at `ALARM_REPEAT_CAP` = `10` in Live, `2` in Demo) until acknowledged from Telegram, ntfy, or the Dashboard.
2. **Urgent Priority (`ntfy` Priority 5)**: Maps Critical alerts to ntfy Priority `5` (`Urgent`) with `rotating_light` tags and one-tap signed `Acknowledge` action buttons.
3. **Optional Telegram Audio (`TELEGRAM_SEND_ALARM_AUDIO=true`)**: Generates an in-memory dual-tone PCM WAV alarm clip and attaches it via `sendAudio` on Critical alerts.

### Phone Setup Checklist
- **Android**:
  - In **ntfy**, subscribe to a random >= 12 character topic (use the Settings > Notifications wizard generator). Long-press an urgent notification -> **Settings -> Override Do Not Disturb** -> ON, and assign a loud alarm ringtone.
  - In **Telegram**, open your bot chat -> tap the bot name -> **Notifications -> Customize -> Override Do Not Disturb** / custom sound.
- **iPhone (iOS)**:
  - iOS has no third-party siren override; instead go to **Settings -> Focus -> [Your Focus] -> Apps -> Add Telegram & ntfy**, and enable **Time-Sensitive Notifications** where available.

### Telegram Bot Commands (Allowlisted Chats Only)
- `/start`: Links and confirms your chat ID is in `TELEGRAM_CHAT_ID`.
- `/status`: Shows max protocol risk score, open alerts, and global mute state.
- `/alerts`: Lists the last 5 alerts.
- `/ack [id]`: Acknowledges the latest (or specified) alert and stops repeats everywhere.
- `/snooze [30m|1h]`: Snoozes the latest active alert.
- `/mute [1h]` / `/unmute`: Toggles global mute for the active mode.
- `/test`: Confirms bot connectivity.

### Security & Troubleshooting
- `TELEGRAM_MODE=polling` (default) requires no public webhook URL; set `TELEGRAM_MODE=webhook` + `TELEGRAM_WEBHOOK_SECRET` if deploying behind HTTPS.
- Inline keyboard and ntfy action buttons use HMAC-SHA256 expiring tokens with single-use nonce replay protection (`ALARM_CALLBACK_SECRET`).
- `NTFY_TOPIC` must be >= 12 characters and non-guessable because public ntfy topics are readable by anyone who knows the topic name.
