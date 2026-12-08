"""Check the video script before rendering: every number must come from week.json.

Claude writes script.json, but it isn't allowed to type numbers. Each caption may only use
{tokens} from week.json for numbers, so this fails if:
  - a caption uses a token that week.json doesn't have,
  - a caption has a digit anywhere outside a token,
  - the script was written for a different week than week.json,
  - a scene is missing or unknown, or a caption has an em dash (house style).

Usage:
    .venv\\Scripts\\python video\\check_script.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCENES = ["title", "kpis", "trend", "stores", "categories", "rush", "outro"]
TOKEN = re.compile(r"\{([a-z_]+)\}")


def problems(script: dict, week: dict) -> list[str]:
    found = []
    if script.get("week_start") != week["week_start"]:
        found.append(f"script is for {script.get('week_start')}, data is for {week['week_start']}")
    scenes = script.get("scenes", {})
    for name in SCENES:
        if not scenes.get(name):
            found.append(f"scene '{name}' has no captions")
    for name in scenes:
        if name not in SCENES:
            found.append(f"unknown scene '{name}'")
    for name, captions in scenes.items():
        for caption in captions:
            for token in TOKEN.findall(caption):
                if token not in week["tokens"]:
                    found.append(f"{name}: unknown token {{{token}}}")
            bare = TOKEN.sub("", caption)
            if re.search(r"\d", bare):
                found.append(f"{name}: number typed outside a token: {caption!r}")
            if "—" in caption:
                found.append(f"{name}: em dash in {caption!r}")
    return found


def main() -> None:
    script = json.loads((HERE / "script.json").read_text(encoding="utf-8"))
    week = json.loads((HERE / "public" / "week.json").read_text(encoding="utf-8"))
    found = problems(script, week)
    if found:
        print("Script check failed:")
        for p in found:
            print(f"  - {p}")
        sys.exit(1)
    print("Script check passed. Captions as they'll appear:")
    for name in SCENES:
        for caption in script["scenes"][name]:
            print(f"  [{name}] {TOKEN.sub(lambda m: week['tokens'][m.group(1)], caption)}")


if __name__ == "__main__":
    main()
