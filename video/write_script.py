"""Have Claude write the video's captions (script.json) for the week in public/week.json.

Claude sees the week's numbers and the list of {tokens} it may use, and writes one short
caption per scene. It never types a number: every number has to be a token, and check_script.py
rejects anything else. If the first draft fails the check, Claude gets the problems back and one
more try; if that fails too, this exits with an error and nothing gets rendered.

The closing caption is fixed, so the "Claude wrote this, the data is fake" note never changes.

To change a week's wording, put the edited captions in video/scripts/<week_start>.json (same
"scenes" layout as script.json, {tokens} for every number). This uses that file instead of
asking Claude, after the same checks.

Usage:
    .venv\\Scripts\\python video\\write_script.py        # needs ANTHROPIC_API_KEY in .env

About one request per week, a few cents.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import anthropic

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_script import SCENES, problems  # noqa: E402

MODEL = "claude-opus-5-5"
OUTRO = [
    "These numbers were pulled from Snowflake through an MCP server, and Claude wrote the script. All of the data is fake.",
]
WRITTEN = [s for s in SCENES if s != "outro"]

SCENE_GUIDE = """\
title: which week this covers. Use {week_label}.
kpis: net revenue, plus whichever of its changes are notable; orders and average ticket only if
  one of their changes is notable. If nothing moved much, say revenue was about flat.
trend: the shape of the last {trend_weeks} weeks of net revenue on the bar chart, in one idea.
stores: the best and worst store, if their changes are notable; otherwise how many stores grew.
categories: the biggest category by share, or the category that moved the most if that's notable.
rush: the busiest two hours of the day and their share of orders."""

RULES = """\
- Every number, date, name of a week, store, or category that comes from the data must be written
  as a {token} from the list. Never type a digit anywhere outside a token, not even "two" spelled
  as a number of weeks when a token exists for it.
- Exactly one caption per scene, one plain sentence of 18 words at most. The whole video should
  run about forty seconds, so pick the one thing worth saying in each scene. It's read out loud,
  so write the way a person talks.
- Only mention a percentage change when its *_notable token is "yes". A change marked "no" is too
  small to be worth saying: leave it out, or say "about flat" with no number.
- Only say what the numbers show. If a change is negative, say it fell; if it's tiny, don't call it
  strong. Don't invent reasons. You may mention a reason only when the background notes support it
  (for example, cold drinks selling less in winter).
- Talk about Riverside Coffee Co. in the third person ("Riverside's stores", "the chain"), never
  "we" or "our". Tokens marked yes/no, like {trend_high_is_this_week}, are facts for you to
  respect, not words to put in a caption.
- Plain, calm tone. No hype words (soared, crushed, impressive), no exclamation points, no em
  dashes, no questions to the viewer.
- Signed tokens like {revenue_wow} already start with + or -, and the voice reads them as "plus"
  and "minus". Never put a direction word (up, down, rose, fell, grew, dropped) right before one:
  write "had the biggest drop, at {bottom_store_change}", not "fell {bottom_store_change}".
- Don't start the sentence with a token that's a bare number.
- {trend_start_label} and {trend_high_label} are the Mondays that weeks start on, so always write
  "the week of {trend_start_label}", never "in {trend_start_label}" or "a {trend_high_label} high"."""

BACKGROUND = """\
Riverside Coffee Co. is a made-up Louisville coffee chain with 16 stores in three regions. All data
is fake. Cold drinks sell more in summer; hot drinks and oatmeal sell more in winter. Menu prices
rose 6% on 2026-03-01. Downtown stores get a bump in Derby week (the week before the first Saturday
in May). Brownsboro opened 2025-11-03 and Valley Station 2026-04-13."""

SCHEMA = {
    "type": "object",
    "properties": {name: {"type": "array", "items": {"type": "string"}} for name in WRITTEN},
    "required": WRITTEN,
    "additionalProperties": False,
}


def _load_env() -> None:
    env_file = HERE.parent / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


def prompt(week: dict) -> str:
    tokens = "\n".join(f"  {{{k}}} = {v}" for k, v in week["tokens"].items())
    stores = "\n".join(f"  {s['store']} ({s['region']}): {s['text']}" for s in week["stores"])
    cats = "\n".join(f"  {c['category']}: {c['share_text']} of revenue, {c['text']} vs last week"
                     for c in week["categories"])
    return f"""Write the voiceover for a forty-second video about last week's sales at Riverside Coffee Co.

Background:
{BACKGROUND}

Tokens you may use (the value is what viewers will see and hear):
{tokens}

For context only (don't quote these numbers; use tokens):
Stores, change from the week before:
{stores}
Categories:
{cats}

Scenes, in order:
{SCENE_GUIDE}

Rules:
{RULES}

Return JSON with a one-item array per scene."""


def draft(client: anthropic.Anthropic, messages: list[dict]) -> tuple[dict, str]:
    response = client.messages.create(
        model=MODEL,
        max_tokens=4000,
        thinking={"type": "adaptive"},
        output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
        messages=messages,
    )
    if response.stop_reason in ("max_tokens", "refusal"):
        sys.exit(f"Claude stopped early ({response.stop_reason}); no script written.")
    text = "".join(block.text for block in response.content if block.type == "text")
    return json.loads(text), text


def extra_problems(scenes: dict) -> list[str]:
    found = []
    for name in WRITTEN:
        captions = scenes.get(name, [])
        if len(captions) != 1:
            found.append(f"{name}: needs exactly one caption, got {len(captions)}")
        for caption in captions:
            if len(caption.split()) > 21:  # a little slack over the 18 asked for
                found.append(f"{name}: caption is too long ({len(caption.split())} words): {caption!r}")
    return found


def use_edited(week: dict) -> bool:
    """If video/scripts/<week_start>.json exists, use those captions instead of asking Claude.

    The file has the same "scenes" as script.json, with {tokens} for every number. The outro can
    be left out to keep the standard one. The edited captions get the same checks as Claude's.
    """
    path = HERE / "scripts" / f"{week['week_start']}.json"
    if not path.exists():
        return False
    edited = json.loads(path.read_text(encoding="utf-8"))
    scenes = edited.get("scenes", edited)
    script = {
        "week_start": week["week_start"],
        "written_by": f"Claude ({MODEL}), then edited by hand in video/scripts/{path.name}",
        "scenes": {**{name: scenes.get(name, []) for name in WRITTEN}, "outro": scenes.get("outro", OUTRO)},
    }
    found = problems(script, week) + extra_problems(script["scenes"])
    if found:
        sys.exit(f"{path.name} failed the check:\n  " + "\n  ".join(found))
    (HERE / "script.json").write_text(json.dumps(script, indent=2) + "\n", encoding="utf-8")
    print(f"Used the edited captions in video/scripts/{path.name}.")
    return True


def main() -> None:
    _load_env()
    week = json.loads((HERE / "public" / "week.json").read_text(encoding="utf-8"))
    if use_edited(week):
        return
    client = anthropic.Anthropic()
    messages = [{"role": "user", "content": prompt(week)}]

    for attempt in (1, 2):
        scenes, raw = draft(client, messages)
        script = {
            "week_start": week["week_start"],
            "written_by": f"Claude ({MODEL}) via the Claude API, from the week's numbers and tokens",
            "scenes": {**{name: scenes.get(name, []) for name in WRITTEN}, "outro": OUTRO},
        }
        found = problems(script, week) + extra_problems(script["scenes"])
        if not found:
            (HERE / "script.json").write_text(json.dumps(script, indent=2) + "\n", encoding="utf-8")
            print(f"Wrote video/script.json (attempt {attempt}).")
            return
        print(f"Attempt {attempt} failed the check:\n  " + "\n  ".join(found))
        messages += [
            {"role": "assistant", "content": raw},
            {"role": "user", "content": "That draft broke these rules:\n" + "\n".join(f"- {p}" for p in found)
             + "\nFix them and return the full JSON again."},
        ]
    sys.exit("Claude's script failed the check twice; nothing was written.")


if __name__ == "__main__":
    main()
