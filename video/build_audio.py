"""Turn each caption into a voiceover clip.

The narration reads the same captions as the screen, after check_script.py has passed, so the
spoken numbers are the checked numbers from week.json. Each clip's length sets how long its caption
stays up, so the voice and the visuals stay in step.

Two engines:
  google   Google Cloud Text-to-Speech, Chirp 3 HD voices (the default). Needs GOOGLE_TTS_API_KEY
           in .env, from a Google Cloud project with the Text-to-Speech API turned on. The first
           1 million Chirp 3 HD characters a month are free; a video is about 800.
  windows  Windows' free built-in voices. Robotic and Windows-only, but needs no account.

Usage:
    .venv\\Scripts\\python video\\build_audio.py                          # Google, default voice
    .venv\\Scripts\\python video\\build_audio.py --voice Kore
    .venv\\Scripts\\python video\\build_audio.py --list-voices            # Chirp 3 HD voices
    .venv\\Scripts\\python video\\build_audio.py --engine windows --voice Zira

Writes video/public/audio/*.wav and video/public/audio/audio.json.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_script import SCENES, TOKEN, problems  # noqa: E402

OUT = HERE / "public" / "audio"
MUSIC = HERE / "public" / "music" / "background.mp3"
GOOGLE_API = "https://texttospeech.googleapis.com/v1"
GOOGLE_DEFAULT_VOICE = "Charon"

# Street abbreviations read badly out loud.
ABBREVIATIONS = {r"\bRd\b": "Road", r"\bAve\b": "Avenue", r"\bHwy\b": "Highway", r"\bCtr\b": "Center",
                 r"\bSt\b": "Street"}


def speakable(text: str) -> str:
    """Rewrite a caption so the speech engine says it the way a person would."""
    text = re.sub(r"\$(\d+)K\b", r"\1 thousand dollars", text)          # $247K
    text = re.sub(r"\+(\d+(?:\.\d+)?)%", r"plus \1 percent", text)      # +0.4%
    text = re.sub(r"-(\d+(?:\.\d+)?)%", r"minus \1 percent", text)      # -9.5%
    text = re.sub(r"(\d+(?:\.\d+)?)%", r"\1 percent", text)             # 29%
    for pattern, word in ABBREVIATIONS.items():
        text = re.sub(pattern, word, text)
    return text.replace(" to Dec ", " to December ").replace("Nov ", "November ")


# ------------------------------------------------------------------ Google (Chirp 3 HD)

def _google_key() -> str:
    env_file = HERE.parent / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())
    key = os.environ.get("GOOGLE_TTS_API_KEY", "").strip()
    if not key:
        sys.exit("GOOGLE_TTS_API_KEY isn't set. Add it to .env (see docs/voiceover.md).")
    return key


def _google(path: str, body: dict | None = None) -> dict:
    # The key goes in a header, not the URL, so it never shows up in an error message or log.
    req = urllib.request.Request(
        f"{GOOGLE_API}/{path}",
        data=json.dumps(body).encode() if body is not None else None,
        headers={"X-Goog-Api-Key": _google_key(), "Content-Type": "application/json"},
        method="POST" if body is not None else "GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        try:
            message = json.loads(exc.read())["error"]["message"]
        except Exception:
            message = exc.reason
        sys.exit(f"Google Text-to-Speech returned {exc.code}: {message}")


def google_voices() -> list[str]:
    voices = _google("voices?languageCode=en-US")["voices"]
    return sorted(v["name"] for v in voices if "Chirp3-HD" in v["name"])


def google_speak(jobs: list[dict], voice: str, rate: float) -> None:
    name = voice if voice.startswith("en-") else f"en-US-Chirp3-HD-{voice}"
    for job in jobs:
        result = _google("text:synthesize", {
            "input": {"text": job["text"]},
            "voice": {"languageCode": "en-US", "name": name},
            # LINEAR16 comes back as a complete WAV file, header included.
            "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000, "speakingRate": rate},
        })
        Path(job["path"]).write_bytes(base64.b64decode(result["audioContent"]))


# ------------------------------------------------------------------ Windows (System.Speech)

POWERSHELL = r"""
param([string]$JobFile, [string]$Voice, [int]$Rate)
Add-Type -AssemblyName System.Speech
$jobs = Get-Content -Raw -Path $JobFile | ConvertFrom-Json
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.SelectVoice("Microsoft $Voice Desktop")
$synth.Rate = $Rate
foreach ($job in $jobs) {
    $synth.SetOutputToWaveFile($job.path)
    $synth.Speak($job.text)
}
$synth.Dispose()
"""


def windows_speak(jobs: list[dict], voice: str, rate: int) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        job_file = Path(tmp) / "jobs.json"
        ps_file = Path(tmp) / "speak.ps1"
        job_file.write_text(json.dumps(jobs), encoding="utf-8")
        ps_file.write_text(POWERSHELL, encoding="utf-8")
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_file),
             "-JobFile", str(job_file), "-Voice", voice, "-Rate", str(rate)],
            check=True,
        )


# ------------------------------------------------------------------ main

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--engine", default="google", choices=["google", "windows"])
    parser.add_argument("--voice", help=f"Google: a Chirp 3 HD voice such as {GOOGLE_DEFAULT_VOICE} or Kore "
                                        "(default Charon). Windows: Zira or David (default Zira).")
    parser.add_argument("--rate", type=float, help="Google: 0.25 to 2.0 (default 1.0). Windows: -10 to 10 (default 1).")
    parser.add_argument("--list-voices", action="store_true", help="list Google's en-US Chirp 3 HD voices and stop")
    args = parser.parse_args()

    if args.list_voices:
        print("\n".join(google_voices()))
        return

    script = json.loads((HERE / "script.json").read_text(encoding="utf-8"))
    week = json.loads((HERE / "public" / "week.json").read_text(encoding="utf-8"))
    found = problems(script, week)
    if found:
        sys.exit("Fix the script first (run check_script.py):\n  " + "\n  ".join(found))

    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.wav"):
        old.unlink()

    jobs, clips = [], {}
    for scene in SCENES:
        clips[scene] = []
        for i, caption in enumerate(script["scenes"][scene]):
            text = TOKEN.sub(lambda m: week["tokens"][m.group(1)], caption)
            name = f"{scene}-{i}.wav"
            jobs.append({"text": speakable(text), "path": str(OUT / name)})
            clips[scene].append({"file": f"audio/{name}", "spoken": speakable(text)})

    if args.engine == "google":
        voice = args.voice or GOOGLE_DEFAULT_VOICE
        google_speak(jobs, voice, args.rate or 1.0)
        voice_label = f"Google Chirp 3 HD {voice}"
    else:
        voice = args.voice or "Zira"
        if voice not in ("Zira", "David"):
            sys.exit("Windows voices are Zira and David.")
        windows_speak(jobs, voice, int(args.rate if args.rate is not None else 1))
        voice_label = f"Microsoft {voice}"

    for scene in SCENES:
        for clip in clips[scene]:
            with wave.open(str(HERE / "public" / clip["file"])) as w:
                clip["seconds"] = round(w.getnframes() / w.getframerate(), 3)

    (OUT / "audio.json").write_text(
        json.dumps({"week_start": week["week_start"], "voice": voice_label, "clips": clips,
                    # The video plays music only if a track is there (see docs/voiceover.md).
                    "music": "music/background.mp3" if MUSIC.exists() else None}, indent=2),
        encoding="utf-8",
    )
    total = sum(c["seconds"] for s in clips.values() for c in s)
    print("Music:", MUSIC.relative_to(HERE.parent) if MUSIC.exists() else "none (no video/public/music/background.mp3)")
    print(f"Wrote {sum(len(s) for s in clips.values())} clips ({total:.1f}s of speech, {voice_label}) to video/public/audio")
    for scene in SCENES:
        for clip in clips[scene]:
            print(f"  {clip['seconds']:5.1f}s  {clip['spoken']}")


if __name__ == "__main__":
    main()
