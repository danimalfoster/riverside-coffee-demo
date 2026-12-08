"""Turn each caption into a voiceover clip with Windows' built-in text-to-speech.

The narration reads the same captions as the screen, after check_script.py has passed, so the
spoken numbers are the checked numbers from week.json. Each clip's length sets how long its caption
stays up, so the voice and the visuals stay in step.

This uses Windows' free voices (System.Speech), which only exist on Windows and sound robotic.
It's for trying out the timing; a hosted voice can replace it later without touching the video.

Usage:
    .venv\\Scripts\\python video\\build_audio.py              # default voice (Zira)
    .venv\\Scripts\\python video\\build_audio.py --voice David

Writes video/public/audio/*.wav and video/public/audio/audio.json.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_script import SCENES, TOKEN, problems  # noqa: E402

OUT = HERE / "public" / "audio"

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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--voice", default="Zira", choices=["Zira", "David"])
    parser.add_argument("--rate", type=int, default=1, help="speaking speed, -10 to 10 (default 1, a bit faster than normal)")
    args = parser.parse_args()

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

    with tempfile.TemporaryDirectory() as tmp:
        job_file = Path(tmp) / "jobs.json"
        ps_file = Path(tmp) / "speak.ps1"
        job_file.write_text(json.dumps(jobs), encoding="utf-8")
        ps_file.write_text(POWERSHELL, encoding="utf-8")
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_file),
             "-JobFile", str(job_file), "-Voice", args.voice, "-Rate", str(args.rate)],
            check=True,
        )

    for scene in SCENES:
        for clip in clips[scene]:
            with wave.open(str(HERE / "public" / clip["file"])) as w:
                clip["seconds"] = round(w.getnframes() / w.getframerate(), 3)

    (OUT / "audio.json").write_text(
        json.dumps({"week_start": week["week_start"], "voice": f"Microsoft {args.voice}", "clips": clips}, indent=2),
        encoding="utf-8",
    )
    total = sum(c["seconds"] for s in clips.values() for c in s)
    print(f"Wrote {sum(len(s) for s in clips.values())} clips ({total:.1f}s of speech) to video/public/audio")
    for scene in SCENES:
        for clip in clips[scene]:
            print(f"  {clip['seconds']:5.1f}s  {clip['spoken']}")


if __name__ == "__main__":
    main()
