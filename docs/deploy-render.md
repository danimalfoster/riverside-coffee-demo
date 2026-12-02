# Deploying the chat service to Render

`render.yaml` describes the service, so Render builds it the same way every time. The secrets
are entered in Render's dashboard and never go in the repo.

Cost: the `0.5c-512mb` plan is $7 a month and stays on, so visitors never wait for it to wake up.

## 1. Create the service

1. Sign in at [dashboard.render.com](https://dashboard.render.com) with GitHub, and give Render
   access to the `riverside-coffee-demo` repository.
2. Add a payment card (the service is a paid plan).
3. Choose **New**, then **Blueprint**, and pick `riverside-coffee-demo`. Render reads
   `render.yaml` and shows one service, `riverside-coffee-chat`.

## 2. Fill in the secrets

Render asks for each value marked `sync: false`:

| Name | Where it comes from |
| --- | --- |
| `ANTHROPIC_API_KEY` | The same key that's in your local `.env` |
| `RIVERSIDE_AGENT_ID` | From `.env` (starts with `agent_`) |
| `RIVERSIDE_ENVIRONMENT_ID` | From `.env` (starts with `env_`) |
| `SNOWFLAKE_ACCOUNT` | From `.env` (looks like `ORGNAME-ACCOUNTNAME`) |
| `SNOWFLAKE_REPORTER_PRIVATE_KEY` | The whole read-only key file, including the BEGIN and END lines |

To copy the key file to the clipboard without opening it, run this in PowerShell, then paste
into the field:

```powershell
Get-Content -Raw "$HOME\.snowflake\keys\riverside_reporter.p8" | Set-Clipboard
```

Only the read-only `riverside_reporter` key goes to Render. The loader and dbt keys stay on
your computer.

## 3. Deploy and check

Choose **Apply**. The first build takes a few minutes. When it's live, Render shows a URL like
`https://riverside-coffee-chat.onrender.com`.

- `https://<your-url>/api/health` should return `{"ok": true, ...}`.
- `https://<your-url>/` opens the plain test chat page.

After that, every merge to `main` redeploys automatically.

## Changing limits

The limits are environment variables with defaults in `chat_service/settings.py`. To change
one, add it under the service's **Environment** tab in Render (for example
`QUESTIONS_PER_DAY=300`). Render restarts the service with the new value.
