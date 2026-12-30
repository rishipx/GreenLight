# Setup

The commands are for PowerShell.

## 1. Keys

- Create an LLM API key, for example at [console.groq.com](https://console.groq.com).
- In Telegram, message **@BotFather**, send `/newbot` and copy the token.
- Send your new bot any message, then get your user ID:

  ```powershell
  (Invoke-RestMethod "https://api.telegram.org/bot<BOT_TOKEN>/getUpdates").result.message.from.id
  ```

## 2. Configure

Copy `.env.example` to `.env` and fill in:

```text
LLM_API_KEY=
TELEGRAM_BOT_TOKEN=
TELEGRAM_ADMIN_IDS=
TELEGRAM_WEBHOOK_SECRET=
INGEST_API_KEY=
READ_API_KEY=
ALERTMANAGER_WEBHOOK_SECRET=
```

Use a different random string for each secret and key you make up. This prints one:

```powershell
[guid]::NewGuid().ToString("N")
```

Start the app with `docker compose up --build -d`.

## 3. Connect Telegram

Telegram needs a public HTTPS address to send button clicks to. For local testing, run a tunnel and leave it open:

```powershell
winget install --id Cloudflare.cloudflared
# open a new terminal
cloudflared tunnel --url http://localhost:8000
```

Register the address it prints. Repeat this whenever the address changes.

```powershell
Invoke-RestMethod "https://api.telegram.org/bot<BOT_TOKEN>/setWebhook" -Method Post -Body @{
  url = "<TUNNEL_URL>/api/v1/webhooks/telegram"
  secret_token = "<TELEGRAM_WEBHOOK_SECRET>"
}
```

## 4. Send a test alert

```powershell
$body = @{
  service_name = "payment-gateway"
  host_ip      = "192.168.1.104"
  severity     = "P0"
  error_trace  = "TooManyConnectionsError: too many clients already connected"
} | ConvertTo-Json

Invoke-RestMethod http://127.0.0.1:8000/api/v1/incidents/ingest -Method Post -ContentType "application/json" -Headers @{ "X-GreenLight-API-Key" = "<INGEST_API_KEY>" } -Body $body
```

On Linux or macOS, run `GREENLIGHT_API_KEY=<INGEST_API_KEY> bash examples/simulate_incident.sh`.

Approve the message on Telegram, then check the result with `docker compose logs worker`.

## Other settings

- Alertmanager: see [`examples/alertmanager.yml`](../examples/alertmanager.yml).
- `REMEDIATION_MODE=execute` runs the commands. The default, `dry-run`, only reports them.
- `APP_ENV=production` stops the app from starting if a secret or Telegram setting is missing.
- A job can run again after a crash, so runbooks must be safe to repeat.
- There are no database migrations. After changing a table, run `docker compose down -v`, which deletes the data.
