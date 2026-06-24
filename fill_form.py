"""
Fill the Double Nickel short-form for each RE Garrison lead read LIVE from the
Google Sheet (via sheet_leads.fetch_leads). No local copy of the sheet is made.

Usage:
    python fill_form.py                 # uses config.json; fills, waits before submit
    python fill_form.py --submit        # force-submit each lead
    python fill_form.py --headless      # no visible browser
    python fill_form.py --limit 1       # only the first matching lead (good for a test)
    python fill_form.py --all           # ignore qualified_only; include every RE Garrison row
"""

import argparse
import json
import os
import time
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager

from sheet_leads import fetch_leads


def build_driver(headless: bool) -> webdriver.Chrome:
    opts = Options()
    if headless:
        opts.add_argument("--headless=new")
    opts.add_argument("--window-size=1400,1000")
    opts.add_argument("--disable-blink-features=AutomationControlled")
    # Flags required to run Chrome in containers (Render/Docker).
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--disable-gpu")

    # In a container, Chrome/driver are installed at known paths. Honor env
    # overrides so the same code works locally (webdriver-manager) and on Render.
    chrome_bin = os.environ.get("CHROME_BIN")
    if chrome_bin:
        opts.binary_location = chrome_bin
    driver_path = os.environ.get("CHROMEDRIVER_PATH")
    service = Service(driver_path) if driver_path else \
        Service(ChromeDriverManager().install())
    return webdriver.Chrome(service=service, options=opts)


def env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


FIELD_HINTS = {
    "first_name": (["first name"], ["first name"]),
    "middle_name": (["middle name"], ["middle name"]),
    "last_name": (["last name"], ["last name"]),
    "email": (["email"], ["email"]),
    "phone": (["phone"], ["555", "phone"]),
    "experience": (["experience"], ["experience", "years"]),
    "zip_code": (["zip"], ["zip"]),
}

NATIVE_SETTER_JS = """
const el = arguments[0], val = arguments[1];
const proto = el.tagName === 'TEXTAREA'
  ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, val);
el.dispatchEvent(new Event('input', {bubbles: true}));
el.dispatchEvent(new Event('change', {bubbles: true}));
"""


def lc(s):
    return ("translate(" + s + ",'ABCDEFGHIJKLMNOPQRSTUVWXYZ',"
            "'abcdefghijklmnopqrstuvwxyz')")


def find_input(driver, key):
    labels, placeholders = FIELD_HINTS[key]
    for ph in placeholders:
        els = driver.find_elements(
            By.XPATH, f"//input[contains({lc('@placeholder')},'{ph.lower()}')]")
        if els:
            return els[0]
    for lb in labels:
        els = driver.find_elements(
            By.XPATH, f"//label[contains({lc('.')},'{lb.lower()}')]//following::input[1]")
        if els:
            return els[0]
    return None


def set_value(driver, el, value):
    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
    try:
        el.clear()
    except Exception:
        pass
    el.click()
    el.send_keys(str(value))
    driver.execute_script(NATIVE_SETTER_JS, el, str(value))
    el.send_keys(Keys.TAB)


def ensure_checkbox(driver, el, want=True):
    if el.is_selected() != want:
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
        try:
            el.click()
        except Exception:
            driver.execute_script("arguments[0].click();", el)


def click_submit(driver):
    btns = driver.find_elements(
        By.XPATH, f"//button[contains({lc('.')},'submit')] | //button[@type='submit']"
                  " | //input[@type='submit']")
    if not btns:
        print("    [warn] submit button not found")
        return False
    btn = btns[0]
    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
    end = time.time() + 10
    while time.time() < end:
        disabled = btn.get_attribute("disabled") or \
            (btn.get_attribute("aria-disabled") or "").lower() == "true"
        if not disabled and btn.is_enabled():
            break
        time.sleep(0.5)
    for how, fn in (
        ("native", lambda: btn.click()),
        ("js", lambda: driver.execute_script("arguments[0].click();", btn)),
        ("synthetic", lambda: driver.execute_script(
            "['pointerdown','mousedown','pointerup','mouseup','click']"
            ".forEach(t=>arguments[0].dispatchEvent(new MouseEvent(t,"
            "{bubbles:true,cancelable:true,view:window})));", btn)),
    ):
        try:
            fn()
            print(f"    submitted ({how})")
            return True
        except Exception:
            continue
    print("    [error] all submit strategies failed")
    return False


def fill_one(driver, wait, lead, cfg, do_submit):
    driver.get(cfg["form_url"])
    wait.until(EC.presence_of_element_located((By.TAG_NAME, "input")))
    time.sleep(2)

    for key in ("first_name", "middle_name", "last_name", "email",
                "phone", "experience", "zip_code"):
        val = lead.get(key, "")
        if val in ("", None):
            continue
        el = find_input(driver, key)
        if el is None:
            print(f"    [warn] field not found: {key}")
            continue
        set_value(driver, el, val)

    checkboxes = driver.find_elements(By.XPATH, "//input[@type='checkbox']")
    if checkboxes:
        ensure_checkbox(driver, checkboxes[0], cfg.get("accept_terms", True))
    if len(checkboxes) > 1:
        ensure_checkbox(driver, checkboxes[1], cfg.get("text_consent", True))

    time.sleep(1)
    if do_submit:
        ok = click_submit(driver)
        time.sleep(3)
        return ok
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--submit", action="store_true")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--all", action="store_true",
                    help="include every RE Garrison row (ignore qualified_only)")
    args = ap.parse_args()

    cfg = json.loads(Path(args.config).read_text())

    # Env vars let Render's cron command control behavior without code changes.
    # CLI flags still win when provided.
    if args.all or env_flag("ALL"):
        cfg["qualified_only"] = False
    if args.limit is not None:
        cfg["limit"] = args.limit
    elif os.environ.get("LIMIT"):
        cfg["limit"] = int(os.environ["LIMIT"])

    headless = args.headless or env_flag("HEADLESS")
    do_submit = args.submit or env_flag("SUBMIT") or cfg.get("auto_submit", False)

    # On a server there's no keyboard to press Enter; don't pause there.
    import sys
    interactive = sys.stdin.isatty() and not env_flag("NO_PAUSE")

    print("Reading leads live from Google Sheet...")
    leads = fetch_leads(cfg)
    print(f"  {len(leads)} lead(s) where {cfg['filter_column']} == "
          f"{cfg['filter_value']}"
          f"{' (qualified only)' if cfg.get('qualified_only') else ''}\n")
    if not leads:
        print("Nothing to do.")
        return

    driver = build_driver(headless)
    wait = WebDriverWait(driver, 25)
    results = []
    try:
        for i, lead in enumerate(leads, 1):
            print(f"[{i}/{len(leads)}] {lead['full_name']} <{lead['email']}>")
            try:
                res = fill_one(driver, wait, lead, cfg, do_submit)
                results.append((lead["full_name"], res))
            except Exception as e:
                print(f"    [error] {e.__class__.__name__}: {e}")
                results.append((lead["full_name"], False))

            if not do_submit and interactive:
                input("    Review the form, then press Enter for the next lead...")
    finally:
        driver.quit()

    if do_submit:
        ok = sum(1 for _, r in results if r)
        print(f"\nDone. Submitted {ok}/{len(results)}.")


if __name__ == "__main__":
    main()
