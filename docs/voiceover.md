# Voiceover and Music for the Weekly Video

The weekly video's voiceover comes from Google Cloud Text-to-Speech (Chirp 3 HD voices), and the
background music is one track from Pixabay Music.

## Google Cloud Text-to-Speech

A video's narration is about 800 characters. Chirp 3 HD voices are free for the first 1 million
characters a month, so a weekly video stays well inside the free tier. Google still requires a
billing account on the project, and it charges only past the free amount.

One-time setup, in the Google Cloud console (console.cloud.google.com):

1. Create a project, for example `riverside-coffee-demo`.
2. Link a billing account to it (Billing in the left menu).
3. Go to APIs & Services > Library, search for **Cloud Text-to-Speech API**, and select Enable.
4. Go to APIs & Services > Credentials > Create credentials > API key.
5. Edit the new key. Under API restrictions, choose Restrict key and pick only Cloud
   Text-to-Speech API, then Save. A leaked key can then only make speech.
6. Optional: Billing > Budgets & alerts > Create budget, set to $1, so you'd get an email if usage
   ever went past the free tier.
7. Copy the key and add it to `.env` in the repo root without pasting it anywhere else:

   ```powershell
   Add-Content -Path .env -Value ("GOOGLE_TTS_API_KEY=" + (Get-Clipboard))
   ```

Then:

```powershell
.venv\Scripts\python video\build_audio.py --list-voices     # check the key works
.venv\Scripts\python video\build_audio.py                   # default voice, Charon
.venv\Scripts\python video\build_audio.py --voice Kore      # try another voice
```

The key is sent in a request header, never in the URL, so it doesn't show up in error messages.

## Music

The track lives at `video/public/music/background.mp3` and plays quietly under the voice for the
whole video, fading in at the start and out at the end. Pixabay Music's license allows use in
videos without credit. Keep a note of the track's page in `video/public/music/SOURCE.txt`.
