# Riverside Coffee Co. demo data platform

A small, working data platform for a made-up Louisville coffee chain, built to demonstrate a
modern stack end to end: fake point-of-sale data, loaded into Snowflake, modeled with dbt, and
served to an AI chatbot through an MCP server, a web app, and HTML reports.

It goes with [louisvilledataguy.com](https://louisvilledataguy.com), and in particular the deep
dive on [building modern data infrastructure](https://louisvilledataguy.com/blog/modern-data-infrastructure/).

**All data in this project is fake.** Names, emails, and addresses are generated, and emails
use the reserved `example.com` domain.

## How it fits together

```
generator/generate_data.py   fake POS data, one file per day (16 stores, ~2M orders since June 2025)
        |
snowflake/load_raw.py        PUT + COPY INTO the RAW schema, as-is (ELT)
        |
dbt/                         RAW -> STAGING (clean, deduplicated views) -> MARTS (star schema)
        |
mcp_server/server.py         read-only MCP server (REPORTER role) for Claude and other AI assistants
        |
app/streamlit_app.py         Streamlit dashboard (REPORTER role)
        |
reports/build_report.py      weekly HTML report (REPORTER role), one self-contained file
chat_service/                public chatbot: Claude agent (Managed Agents) + FastAPI, queries via REPORTER
```

### Models

| Layer | Models |
| --- | --- |
| Staging | `stg_locations`, `stg_products`, `stg_customers`, `stg_orders`, `stg_order_items` |
| Marts | `dim_date`, `dim_location`, `dim_product`, `dim_customer`, `fct_orders`, `fct_order_items` (incremental), `agg_daily_location_sales` |

Tests cover keys, relationships, accepted values, source freshness, and a reconciliation test
that checks the daily summary against the line items to the penny. Names and emails stop at
staging; the marts only carry the customer id.

### Built into the data, for analysis

- A 6% menu price increase on March 1, 2026
- Two new stores (Brownsboro, Nov 2025, and Valley Station, Apr 2026) that ramp up over a few months
- Seasonal menus: cold drinks sell more in summer, hot drinks and oatmeal in winter
- A Derby week bump at the Downtown stores
- Weekday patterns, a morning rush, loyalty discounts, and a small share of refunds

## MCP server

`mcp_server/server.py` lets an AI assistant such as Claude answer questions about the data. It
has four tools:

| Tool | What it does |
| --- | --- |
| `about_the_data` | Business notes: stores, the price increase, seasonality, and how to compute average ticket |
| `list_tables` | Reporting tables with descriptions and row counts |
| `describe_table` | A table's columns, types, and descriptions (written in dbt, copied to Snowflake comments) |
| `run_query` | One SELECT query, up to 1,000 rows, 30-second timeout |

It signs in as `RIVERSIDE_REPORTER`, so Snowflake only lets it read the MARTS schema. The server
also refuses anything that isn't a single SELECT, as a second layer.

To use it in Claude Desktop, add this to `claude_desktop_config.json` (Settings, Developer, Edit
Config), with your own paths:

```json
{
  "mcpServers": {
    "riverside-coffee": {
      "command": "C:\\path\\to\\riverside-coffee-demo\\.venv\\Scripts\\python.exe",
      "args": ["C:\\path\\to\\riverside-coffee-demo\\mcp_server\\server.py"]
    }
  }
}
```

`mcp_server/smoke_test.py` starts the server and calls each tool, including queries it should
refuse.

## Web app

`app/streamlit_app.py` is a Streamlit dashboard on the same read-only role. It has a date range
and region filter, headline numbers compared with the prior period, and four tabs:

- **Trends:** net revenue and average ticket by week or day, by region, with the March 2026
  price increase marked
- **Stores:** revenue per day open (fair to new stores), a store table, and ramp-up curves for
  the two new stores
- **Products:** monthly revenue by category across the full history (seasonality), and a
  product table for the selected range
- **Rush hour:** orders per store by day of week and hour

```powershell
.venv\Scripts\streamlit run app\streamlit_app.py
```

Locally it reads `.env`. When hosted, it reads `SNOWFLAKE_ACCOUNT` and
`SNOWFLAKE_REPORTER_PRIVATE_KEY` (the key text) from Streamlit secrets. Results are cached for an
hour, so most page views don't touch Snowflake.

Streamlit Community Cloud puts an app to sleep after about 12 hours with no visitors. Waking it
takes about 45 seconds and a click on "Yes, get this app back up!". To avoid that, the
`Keep dashboard awake` workflow runs `app/keep_awake.py` every 6 hours. It opens the dashboard in
a headless browser (a plain HTTP request doesn't count as a visit), clicks the wake button if the
app is already asleep, and fails if the dashboard doesn't load within 4 minutes. It needs no
secrets.

## Weekly HTML report

`reports/build_report.py` builds a weekly sales report for the latest full week (Monday to
Sunday) as a single HTML file, the kind of thing that gets emailed to store managers. It has
headline numbers against last week and the same week last year, plain-English highlights worked
out from the data, a 13-week revenue chart, and region, store, and category tables.

The page has no JavaScript and loads nothing from outside: the chart is inline SVG and the
styles are inline, so it works as an email attachment, from disk, or on any static host. It
follows the reader's light or dark setting and fits on a phone.

```powershell
.venv\Scripts\python reports\build_report.py                    # latest full week
.venv\Scripts\python reports\build_report.py --week 2026-11-16  # a specific week (a Monday)
```

Output goes to `reports/output/` (ignored by git), as a dated file and `weekly-report-latest.html`.

The chat service also serves the report: `/report` is the latest full week and
`/report/2026-11-16` is any earlier week, with links to the weeks before and after. It reads
Snowflake at most once an hour, and every week's page renders from that cached data.

## Public chatbot

`chat_service/` is the service behind the chatbot on louisvilledataguy.com. A visitor's
question goes to a FastAPI app, which passes it to a Claude agent (Sonnet 5.5) running on
Anthropic's Managed Agents. When the agent needs data it calls a custom tool, and the app runs
the query on Snowflake with the read-only REPORTER role (the same code as the MCP server). The
Anthropic and Snowflake keys stay in the app; the agent's Python sandbox has no internet access
and web search is off. Answers stream back to the page with the SQL that was run and, when it
helps, a chart.

| File | What it does |
| --- | --- |
| `agent_config.py` | Model, instructions, and tool definitions |
| `setup_agent.py` | Creates or updates the agent and sandbox at Anthropic (run once, then after changes) |
| `app.py` | Chat API with streaming answers and limits |
| `tools.py` | Runs the agent's tool calls (`list_tables`, `describe_table`, `run_query`, `show_chart`) |
| `static/index.html` | A plain test page for the chat |

Limits, each adjustable with an environment variable: a dollar cap on every chat enforced by
Anthropic (`CHAT_BUDGET_CENTS`, default 50), questions per chat (6), per visitor per day (10),
and per day for the whole site (200). The Anthropic account's monthly spend limit sits behind
them. In testing, a question cost about 2 to 4 cents.

```powershell
.venv\Scripts\python chat_service\setup_agent.py     # prints RIVERSIDE_AGENT_ID / RIVERSIDE_ENVIRONMENT_ID for .env
.venv\Scripts\uvicorn chat_service.app:app --port 8000
```

It's hosted on Render using `render.yaml`; see [docs/deploy-render.md](docs/deploy-render.md).

### Error alerts

When `SENTRY_DSN` is set on Render, crashes and anything logged as an error (a failed Snowflake
sign-in, an agent session error, a broken report) go to Sentry, which emails each new kind of
error. Visitors' questions, Claude's answers, IP addresses, cookies, request headers, query
strings, and the values of variables are left out (`chat_service/monitoring.py`). There's no
performance tracing, so it fits Sentry's free plan. Without `SENTRY_DSN`, nothing is sent.

To check that alerts arrive, set `SENTRY_TEST_TOKEN` on Render to a random value and open
`/api/sentry-test?token=<that value>`. It raises a test error, and Sentry should email you. Without
the token, the route returns 404. Delete the variable afterward to turn the route off.

## Nightly refresh

`.github/workflows/nightly-refresh.yml` runs every morning around 09:30 UTC on GitHub Actions. It
generates the last 7 days of orders, loads them into RAW, and runs `dbt build`, so the chatbot,
dashboard, and report always go through yesterday. Days that are already loaded are skipped (the
generator makes the same rows for the same date, and COPY INTO skips files it has loaded), so a
missed night catches up on its own. The customer list is pinned to the date the history was first
generated, so it doesn't change from run to run.

It needs three repository secrets: `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_LOADER_PRIVATE_KEY` (the
contents of `riverside_loader.p8`), and `SNOWFLAKE_DBT_PRIVATE_KEY` (the contents of
`riverside_dbt.p8`). To run it by hand, open the
**Actions** tab, pick **Nightly data refresh**, and choose **Run workflow**.

GitHub pauses scheduled workflows in a repository with no activity for 60 days. If that happens,
the Actions tab shows a button to turn it back on.

## Weekly stats video

`video/` makes a video of about 45 seconds on last week's key numbers, with a voiceover and no
on-screen captions.
`.github/workflows/weekly-video.yml` makes one every Monday and holds it for approval (below).

1. `video/build_data.py` pulls the week through the MCP server's `run_query` tool (the same
   read-only code the chatbot uses) and writes `video/public/week.json`. It counts orders the same
   way as the weekly HTML report, so the two always agree.
2. `video/write_script.py` has Claude (through the Claude API) write `video/script.json`, the
   one sentence the voice says for each scene. It isn't allowed to type numbers: every number is a
   `{token}` that's filled in from `week.json`. It only mentions a percentage change that's big
   enough to matter (2% for chain-wide weekly numbers, 3% for categories, 5% for stores and year
   over year). If a draft breaks a rule, Claude gets one more try; a second miss stops the run.
   The closing line is fixed. To change a week's wording, see `docs/weekly-video.md`.
3. `video/check_script.py` fails if a line uses a token that doesn't exist, has a digit outside
   a token, mentions a change that's too small, puts "fell" or "rose" before a signed number, or
   was written for a different week.
4. `video/build_audio.py` reads each checked line out loud with a Google Cloud Chirp 3 HD voice
   and saves one clip per line. Each clip's length sets how long its scene lasts. A video is
   about 600 characters, well inside Google's free tier. Setup is in
   [docs/voiceover.md](docs/voiceover.md); Windows' built-in voices still work with
   `--engine windows`.
5. Remotion (React for video) renders the scenes, voiceover, and a quiet Pixabay music
   track to an MP4. Charts start at zero, and the counters always land on the exact text from
   `week.json`.

```powershell
.venv\Scripts\python video\build_data.py
.venv\Scripts\python video\write_script.py
.venv\Scripts\python video\check_script.py
.venv\Scripts\python video\build_audio.py
cd video
npm install
npx remotion render src/index.ts WeeklyStats out/weekly.mp4
```

`npx remotion studio src/index.ts` opens a preview you can scrub through. Remotion is free for
individuals; companies of four or more people need a license.

### Every Monday

The weekly workflow runs at 11:00 UTC, after the nightly refresh has loaded Sunday. It does the
five steps above on GitHub Actions, uploads the video to Cloudflare R2 as a draft, and stops at an
approval gate. GitHub emails the reviewer; the run's summary page has the draft's link and the
script. Approving the **publish** job copies the draft to `videos/` and updates
`videos/latest.json`, which the blog reads, so publishing doesn't rebuild the blog. Rejecting it
leaves nothing live.

It uses the read-only `REPORTER` key (the same access the public chatbot has), plus the Claude,
Google, and R2 keys. Setup: [docs/weekly-video.md](docs/weekly-video.md). To redo a week, run it
from the Actions tab with that Monday's date.

## Cost and safety controls

- Warehouses are X-Small and suspend after 60 seconds idle.
- A resource monitor suspends everything at 20 credits a month.
- Three roles: `LOADER` (writes RAW), `TRANSFORMER` (dbt), `REPORTER` (read-only on MARTS).
  Anything public-facing uses `REPORTER`.
- Service users sign in with key pairs. There are no passwords in the project, and private
  keys live outside the repo.

## Running it

Requires Python 3.12.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt

# 1. Generate data (about 2 minutes)
.venv\Scripts\python generator\generate_data.py

# 2. One-time Snowflake setup: run snowflake\setup.sql as ACCOUNTADMIN, then
.venv\Scripts\python snowflake\make_keys.py    # paste the printed statements into Snowsight
copy .env.example .env                          # fill in SNOWFLAKE_ACCOUNT

# 3. Load and build
.venv\Scripts\python snowflake\load_raw.py
cd dbt
..\.venv\Scripts\dbt build
..\.venv\Scripts\dbt source freshness
```

For a daily run, generate just yesterday (`--start` and `--end`), load, and `dbt build`. The
loader only picks up new files and the fact tables build incrementally.
