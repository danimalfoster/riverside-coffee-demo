"""Opens the Streamlit dashboard in a headless browser so Community Cloud doesn't put it to sleep.

Community Cloud sleeps an app after about 12 hours with no visitors, and a plain HTTP request
doesn't count as a visit. This loads the page like a person would. If the app is already asleep,
it clicks "Yes, get this app back up!" and waits for the dashboard to show data.

    python app/keep_awake.py [URL]

Exits 1 if the dashboard doesn't load, so the GitHub Actions run shows as failed.
"""

import os
import sys
import time

from playwright.sync_api import sync_playwright

DEFAULT_URL = "https://riverside-coffee-demo-gnxrrqjn62lnr9nsbmqzpq.streamlit.app/"
WAKE_BUTTON = "Yes, get this app back up"
# Text that only appears once the dashboard has pulled data from Snowflake.
LOADED_TEXT = "Net revenue"
WAIT_SECONDS = 240


def dashboard_loaded(page) -> bool:
    # The app runs inside an iframe on the streamlit.app page, so check every frame.
    for frame in page.frames:
        try:
            if frame.get_by_text(LOADED_TEXT, exact=True).count():
                return True
        except Exception:
            pass  # frame went away while the page was loading
    return False


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("DASHBOARD_URL", DEFAULT_URL)
    start = time.monotonic()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60_000)

        woke = False
        while time.monotonic() - start < WAIT_SECONDS:
            if dashboard_loaded(page):
                break
            button = page.get_by_role("button", name=WAKE_BUTTON)
            if not woke and button.count():
                print("App was asleep. Waking it up.")
                button.first.click()
                woke = True
            page.wait_for_timeout(3_000)
        else:
            print(f"Dashboard did not load within {WAIT_SECONDS} seconds: {url}")
            browser.close()
            return 1

        # Stay a little longer so the visit registers as a real session.
        page.wait_for_timeout(10_000)
        browser.close()

    state = "woken up" if woke else "already awake"
    print(f"Dashboard loaded ({state}) in {time.monotonic() - start:.0f} seconds.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
