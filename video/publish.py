"""Write latest.json, the small file the blog reads to find this week's video.

Usage (from the weekly workflow, after the draft is approved):
    python video/publish.py https://videos.example.com > latest.json
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOKEN = re.compile(r"\{([a-z_]+)\}")


def main() -> None:
    base = sys.argv[1].rstrip("/")
    week = json.loads((HERE / "public" / "week.json").read_text(encoding="utf-8"))
    script = json.loads((HERE / "script.json").read_text(encoding="utf-8"))
    fill = lambda caption: TOKEN.sub(lambda m: week["tokens"][m.group(1)], caption)  # noqa: E731
    json.dump({
        "week_start": week["week_start"],
        "week_end": week["week_end"],
        "week_label": week["tokens"]["week_label"],
        "video": f"{base}/videos/{week['week_start']}.mp4",
        # The captions double as a transcript on the blog page.
        "transcript": [fill(c) for scene in script["scenes"].values() for c in scene],
        "published_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }, sys.stdout, indent=2)


if __name__ == "__main__":
    main()
