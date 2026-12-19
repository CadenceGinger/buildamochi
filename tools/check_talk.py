"""Headless browser check for Talking Mochi.

  python tools/check_talk.py --url http://127.0.0.1:8777/web/talk.html
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from playwright.sync_api import sync_playwright

parser = argparse.ArgumentParser()
parser.add_argument("--url", default="http://127.0.0.1:8777/web/talk.html")
parser.add_argument("--shot", default="")
args = parser.parse_args()

receipt = {"schema": "mochi-talk-check/1", "url": args.url, "clauses": {}, "errors": []}
passed = True


def clause(name, ok, detail=None):
    global passed
    receipt["clauses"][name] = {"ok": bool(ok), "detail": detail}
    passed = passed and bool(ok)
    print(("PASS " if ok else "FAIL ") + name, "" if detail is None else detail, flush=True)


def wait(page, expression, seconds):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if page.evaluate(expression):
            return True
        time.sleep(0.4)
    return False


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(headless=True, args=["--ignore-gpu-blocklist"])
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    started = time.time()
    page.goto(args.url)
    booted = wait(page, "!!document.getElementById('boot') && document.getElementById('boot').classList.contains('done')", 180)
    clause("talk_brain_starts", booted, {"seconds": round(time.time() - started, 1), "status": page.text_content("#bootText")})
    if booted:
        kernel = page.evaluate("window.talking.wasm")
        clause("kernel_0_110_1", bool(kernel and kernel.get("loaded")), kernel)
        report = page.evaluate("window.talking.report()")
        clause("cadence_0_110_1", report.get("report", {}).get("cadence") == "0.110.1", report.get("report"))

        page.evaluate("window.talking.pause(true); window.talking.hold('cookie')")
        page.evaluate("window.talking.hearText('banana')")
        page.wait_for_timeout(800)
        heard = page.text_content("#heardOut")
        clause("heard_new_word", "banana" in (heard or "").lower(), heard)
        page.evaluate("window.talking.pay()")
        page.wait_for_timeout(800)
        reward = page.text_content("#rewardOut")
        clause("reward_paid", "paid" in (reward or "").lower() or "good" in (reward or "").lower(), reward)

        page.evaluate("window.talking.hold('cookie'); window.talking.ask()")
        page.wait_for_timeout(1000)
        said = page.evaluate("(() => window.talking.speak().then(s => ({label: s.label, from: s.from, score: s.score})))()")
        clause("recalls_after_reward", (said.get("label") or "").lower() == "banana" or "banana" in (page.text_content("#saidOut") or "").lower(),
               {"said": said, "ui": page.text_content("#saidOut")})

        page.click("#save")
        clause("saves", wait(page, "document.getElementById('saved').textContent.startsWith('saved')", 30), page.text_content("#saved"))
        page.reload()
        again = wait(page, "!!document.getElementById('boot') && document.getElementById('boot').classList.contains('done')", 180)
        recalled = False
        detail = None
        if again:
            page.evaluate("window.talking.pause(true); window.talking.hold('cookie'); window.talking.ask()")
            page.wait_for_timeout(1200)
            spoken = page.evaluate("(() => window.talking.speak().then(s => ({label: s.label, from: s.from, score: s.score})))()")
            recalled = (spoken.get("label") or "").lower() == "banana" or "banana" in (page.text_content("#saidOut") or "").lower()
            detail = {"spoken": spoken, "ui": page.text_content("#saidOut"), "clips": page.text_content("#clipBook")}
        clause("reload_keeps_the_word", recalled, detail)
        if args.shot:
            page.screenshot(path=args.shot, full_page=True)
    clause("no_js_errors", not errors, errors[:5])
    receipt["errors"] = errors[:10]
    browser.close()

print(json.dumps(receipt))
sys.exit(0 if passed else 1)
