# Weekly Video Setup

The weekly workflow (`.github/workflows/weekly-video.yml`) needs a place to put the videos
(Cloudflare R2), seven secrets, three variables, and an approval step. This is a one-time setup,
about 20 minutes. Run the commands from the repo folder in PowerShell.

## 1. Cloudflare R2

R2 is Cloudflare's file storage. The free tier covers 10 GB and has no download fees; a year of
weekly videos is about 260 MB. Cloudflare asks for a payment method before it turns R2 on, even
on the free tier.

1. In the Cloudflare dashboard, open **R2 Object Storage** and turn it on.
2. Create two buckets:
   - `riverside-videos`: the videos people watch. Under **Settings**, then **Public
     Development URL**, choose **Enable** and copy the `https://pub-....r2.dev` address. (A
     custom domain needs the domain's DNS on Cloudflare; louisvilledataguy.com's is at
     Namecheap, so this setup uses `r2.dev`.)
   - `riverside-video-private`: the music track. Leave public access off. Pixabay's license lets
     the track be used in videos but not shared as a file on its own.
3. Upload `video/public/music/background.mp3` to `riverside-video-private` as
   `music/background.mp3` (in the bucket, **Upload**, into a folder named `music`).
4. On `riverside-videos`, under **Settings**, then **CORS policy**, add this so the blog can read
   `latest.json`:

   ```json
   [
     {
       "AllowedOrigins": ["https://louisvilledataguy.com", "https://www.louisvilledataguy.com", "http://localhost:4321"],
       "AllowedMethods": ["GET", "HEAD"],
       "AllowedHeaders": ["*"],
       "MaxAgeSeconds": 3600
     }
   ]
   ```

5. Optional: under **Settings**, then **Object lifecycle rules**, delete objects with the prefix
   `drafts/` after 30 days, so rejected drafts don't pile up.
6. Back on the R2 overview page, choose **Manage API tokens**, then **Create API token**:
   permission **Object Read & Write**, applied to **both** buckets (a missing bucket shows up
   as `403 Forbidden` in the run). Copy the **Access Key ID** (32 characters) and **Secret
   Access Key** (64 characters); Cloudflare shows the secret once. Ignore the **Token value**.
   The **Account ID** (32 characters) is on the R2 overview page under **Account Details**.

## 2. GitHub Secrets

Each command reads a value from the clipboard or a file and hands it straight to GitHub, so it
never shows on screen. Copy the value first, then run the line.

Already on this PC:

```powershell
Get-Content -Raw ((Select-String -Path .env -Pattern '^SNOWFLAKE_REPORTER_KEY_PATH=').Line.Split('=',2)[1]) | gh secret set SNOWFLAKE_REPORTER_PRIVATE_KEY
```

```powershell
(Select-String -Path .env -Pattern '^GOOGLE_TTS_API_KEY=').Line.Split('=',2)[1] | gh secret set GOOGLE_TTS_API_KEY
```

`SNOWFLAKE_ACCOUNT` is already set for the nightly refresh.

For Claude, a separate key makes the video's spending easy to see and easy to turn off. Create one
at console.anthropic.com (**API keys**, **Create key**, named `riverside-weekly-video`), copy it,
and run:

```powershell
Get-Clipboard | gh secret set ANTHROPIC_API_KEY
```

From step 1, copy each value and run its line:

```powershell
Get-Clipboard | gh secret set R2_ACCOUNT_ID
```

```powershell
Get-Clipboard | gh secret set R2_ACCESS_KEY_ID
```

```powershell
Get-Clipboard | gh secret set R2_SECRET_ACCESS_KEY
```

## 3. GitHub Variables

These aren't secret. Use the public URL from step 1, with no slash at the end.

```powershell
gh variable set R2_PUBLIC_BUCKET --body riverside-videos
```

```powershell
gh variable set R2_PRIVATE_BUCKET --body riverside-video-private
```

```powershell
gh variable set R2_PUBLIC_URL --body "https://pub-YOUR-ID.r2.dev"
```

## 4. The Approval Step

In the repo on GitHub: **Settings**, **Environments**, **New environment**, named
`video-approval`. Check **Required reviewers** and add yourself. GitHub then emails you when a
draft is ready, and the publish job waits until you approve it (up to 30 days).

To make it fully automatic later, remove the required reviewer. Nothing else changes.

## 5. First Run

Open **Actions**, pick **Weekly video**, and choose **Run workflow**. The **Check setup** step
names anything that's missing. When the build finishes, the run's summary page has the draft's
link and its captions. Approve **publish** to make it live, or reject it and nothing goes out.

## Editing a Week's Script

If a draft's wording needs changes, reject it, then copy the captions from the run's summary
page into `video/scripts/<week start>.json`, for example `video/scripts/2026-12-07.json`:

```json
{
  "scenes": {
    "title": ["Riverside Coffee Co. sales for the week of {week_label}."],
    "kpis": ["Net revenue was {revenue}, {revenue_wow} week over week."],
    "trend": ["..."],
    "stores": ["..."],
    "categories": ["..."],
    "rush": ["..."]
  }
}
```

Keep every number as a `{token}` so it always matches the data; a typed number fails the check.
Each scene takes one or two captions. Leave out `outro` to keep the standard ending. Commit the
file to main, then open **Actions**, **Weekly video**, **Run workflow**, and enter the week's
Monday in the `week` box. The build uses your captions instead of Claude's and makes a new draft
to approve.

## Cost

About two cents a week for Claude, nothing for Google (well inside the free tier), and nothing
for R2 at this size. The run takes about ten minutes of GitHub Actions time, which is free for a
public repo.
