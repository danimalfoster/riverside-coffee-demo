# Deploying the dashboard to Streamlit Community Cloud

Streamlit Community Cloud hosts the dashboard for free. It installs `app/requirements.txt`
(only the dashboard's packages) and reads `.streamlit/config.toml` for the theme.

## 1. Create the app

1. Sign in at [share.streamlit.io](https://share.streamlit.io) with GitHub and allow access to
   `riverside-coffee-demo`.
2. Choose **Create app**, then **Deploy a public app from GitHub**.
3. Fill in:
   - Repository: `danimalfoster/riverside-coffee-demo`
   - Branch: `main`
   - Main file path: `app/streamlit_app.py`
   - App URL: pick a name, for example `riverside-coffee`
4. Open **Advanced settings**, set Python to 3.12, and paste the secrets below.

## 2. Secrets

Secrets use TOML. The key goes between triple quotes so its line breaks are kept:

```toml
SNOWFLAKE_ACCOUNT = "ORGNAME-ACCOUNTNAME"
SNOWFLAKE_REPORTER_PRIVATE_KEY = """-----BEGIN PRIVATE KEY-----
...the rest of the key file...
-----END PRIVATE KEY-----"""
```

To copy the key file to the clipboard without opening it, run this in PowerShell:

```powershell
Get-Content -Raw "$HOME\.snowflake\keys\riverside_reporter.p8" | Set-Clipboard
```

Only the read-only `riverside_reporter` key goes here, the same one the chat service uses.

## 3. Deploy

Choose **Deploy**. The first build takes a few minutes. After that, every push to `main`
redeploys the app. Free apps go to sleep after several days with no visitors; the next visitor
wakes them up, which takes about a minute.
