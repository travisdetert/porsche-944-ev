#!/usr/bin/env python3
"""Canonical, reproducible screenshots for the 944 EV head-unit app.

One command, deterministic output, no hardware and no hand-staging:

    python3 -m venv .venv-screenshots
    .venv-screenshots/bin/pip install playwright && .venv-screenshots/bin/playwright install chromium
    .venv-screenshots/bin/python scripts/screenshots.py

It drives the app's OWN frontend in a real Chromium at a fixed window size, forces
each view's state through the UI (and the `?still=` capture flag that freezes the
CAR scene's idle spin), and writes named PNGs to docs/screenshots/. The framing and
UI state are deterministic; exact pixels are not byte-identical run to run (the DRIVE/
DASH shots show live-sweeping telemetry, and the WebGL scene anti-aliases), but every
shot lands the same view in the same state. If the dev server isn't already up on
:8080 it starts a throwaway one and stops it on exit.

Add or change a shot by editing SHOTS below — the manifest IS the list of shots.
"""
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "docs", "screenshots")
SERVER = os.path.join(ROOT, "app", "backend", "server.py")
BASE = "http://localhost:8080"

# Fixed capture window (CSS px). device_scale_factor 2 → 2000x1120 PNGs.
VIEW = {"width": 1000, "height": 560}
DPR = 2
STILL = "-0.7"   # CAR yaw (radians) — a 3/4 hero angle, frozen for reproducibility

# --- Shot manifest -----------------------------------------------------------
# Each shot: name, the tab to show, and a list of UI actions to force its state.
# actions: ("tab", view) · ("click", css) · ("ghost", 0..100) · ("wait", ms)
# CAR shots load with ?still so the scene is frozen; others load the plain page.
SHOTS = [
    # --- app views ---
    {"name": "drive-map", "still": False, "actions": [
        ("tab", "drive"), ("wait", 2500)]},                     # live telemetry + driving map
    {"name": "dash-cluster", "still": False, "actions": [
        ("tab", "dash"), ("wait", 1200)]},                      # gauge cluster
    {"name": "build-plan", "still": False, "actions": [
        ("tab", "plan"), ("wait", 1200)]},                      # kanban build spine
    # --- CAR 3D twin (default tab; ?still freezes the spin) ---
    {"name": "car-hero", "still": True, "actions": [
        ("wait", 2800)]},                                       # realistic body on (default)
    {"name": "car-digital-twin", "still": True, "actions": [
        ("wait", 2500), ("click", "#realBtn"), ("wait", 800)]},  # schematic + EV components inside
    {"name": "car-hood", "still": True, "actions": [
        ("wait", 2500), ("click", "#hoodBtn"), ("wait", 900)]},  # pop-up hood open (schematic)
    {"name": "car-stripped", "still": True, "actions": [
        ("wait", 2500), ("click", "#realBtn"), ("click", "#lyShell"), ("wait", 800)]},  # shell stripped
    {"name": "car-driveline", "still": True, "actions": [
        ("wait", 2500), ("click", "#dlBtn"), ("ghost", 35), ("wait", 900)]},  # driveline, body ghosted
    {"name": "car-driveline-xray", "still": True, "actions": [
        ("wait", 2500), ("click", "#dlBtn"), ("wait", 900)]},   # driveline x-ray (body near-invisible)
]


def log(msg):
    print(msg, flush=True)


def wait_server(timeout=15):
    for _ in range(int(timeout * 4)):
        try:
            # localhost dev harness → the offline http-only mock; BASE is a constant, no external input
            urllib.request.urlopen(BASE + "/api/telemetry", timeout=1).read()  # nosemgrep
            return True
        except (urllib.error.URLError, ConnectionError, OSError):
            time.sleep(0.25)
    return False


def set_scenario(name):
    import json
    # localhost dev harness → the offline http-only mock; BASE is a constant, no external input
    req = urllib.request.Request(BASE + "/api/scenario",  # nosemgrep
                                 data=json.dumps({"scenario": name}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=2).read()  # nosemgrep
    except Exception:
        pass


def run_actions(page, actions):
    for act in actions:
        kind = act[0]
        if kind == "tab":
            page.click(f'nav button[data-view="{act[1]}"]')
        elif kind == "click":
            # JS click: the CAR control buttons can sit outside the viewport's
            # actionability check; the toggle handler fires the same either way.
            page.eval_on_selector(act[1], "el => el.click()")
        elif kind == "ghost":
            page.eval_on_selector(
                "#ghost",
                "(el, v) => { el.value = v; el.dispatchEvent(new Event('input', {bubbles:true})); }",
                act[1])
        elif kind == "wait":
            page.wait_for_timeout(act[1])


def main():
    os.makedirs(OUT, exist_ok=True)
    proc = None
    if not wait_server(timeout=1):
        log("• dev server not up — starting a throwaway one")
        proc = subprocess.Popen([sys.executable, SERVER],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait_server(timeout=15):
            log("✗ server did not come up on :8080")
            if proc:
                proc.terminate()
            return 1
    try:
        set_scenario("CITY")   # clean, non-fault baseline for the DRIVE/DASH shots
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx = browser.new_context(viewport=VIEW, device_scale_factor=DPR)
            total = len(SHOTS)
            for i, shot in enumerate(SHOTS, 1):
                page = ctx.new_page()
                url = BASE + ("/?still=" + STILL if shot["still"] else "/")
                page.goto(url, wait_until="load")   # app polls telemetry forever, so never "networkidle"
                run_actions(page, shot["actions"])
                dest = os.path.join(OUT, shot["name"] + ".png")
                page.screenshot(path=dest)
                page.close()
                log(f"  [{i}/{total}] {shot['name']}.png")
            browser.close()
        log(f"✓ {len(SHOTS)} screenshots → docs/screenshots/")
        return 0
    finally:
        if proc:
            proc.terminate()


if __name__ == "__main__":
    sys.exit(main())
