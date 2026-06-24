"""
Read leads LIVE from the Google Sheet (no local copy is made).

Reads the configured worksheet (default 'Merged'), keeps only rows where
`filter_column` == `filter_value` (default Source Tab == RE Garrison), and maps
each row to the fields the Double Nickel form needs.

Auth: a Google service account. Share the sheet (Viewer) with the service
account's client_email, and point config.service_account_file at its JSON key.
"""

import json
import os
import random
import re

import gspread
from google.oauth2.service_account import Credentials

SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]

# Column names as they appear in the 'Merged' header row.
COL_NAME = "Full Name"
COL_EMAIL = "Email Address"
COL_PHONE = "Primary Phone"
COL_ZIP = "ZIP/Postal Code"
COL_EXP = "How many years of experience do you have?"
COL_CDL = "Do you have a CDL A license?"
COL_QUAL = "Qualified_RE_Garrison"


def clean_phone(raw) -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    return digits[-10:] if len(digits) >= 10 else digits


def clean_zip(raw) -> str:
    return str(raw or "").split("-")[0].strip()


def map_experience(years) -> str:
    """Map the sheet's 'years of experience' to a value for the form.

    blank      -> "0"
    "0".."3"   -> as-is
    "4+" / >=4 -> a random pick from 4, 4.5, 5, 5.5, 6
    """
    s = str(years or "").strip().lower()
    if not s:
        return "0"
    if "4+" in s or "4 +" in s:
        return random.choice(["4", "4.5", "5", "5.5", "6"])
    m = re.search(r"\d+(?:\.\d+)?", s)
    if not m:
        return "0"
    n = float(m.group())
    if n >= 4:
        return random.choice(["4", "4.5", "5", "5.5", "6"])
    return str(int(n))  # 0, 1, 2, 3


def split_name(full):
    parts = str(full or "").split()
    if not parts:
        return "", "", ""
    if len(parts) == 1:
        return parts[0], "", ""
    if len(parts) == 2:
        return parts[0], "", parts[1]
    return parts[0], " ".join(parts[1:-1]), parts[-1]


def _load_credentials(cfg):
    """Prefer the GOOGLE_SERVICE_ACCOUNT_JSON env var (for Render/cloud);
    fall back to the local service_account.json file (for your laptop)."""
    raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
    if raw:
        info = json.loads(raw)
        return Credentials.from_service_account_info(info, scopes=SCOPES)
    return Credentials.from_service_account_file(
        cfg["service_account_file"], scopes=SCOPES
    )


def open_worksheet(cfg):
    client = gspread.authorize(_load_credentials(cfg))
    sh = client.open_by_key(cfg["spreadsheet_id"])
    return sh.worksheet(cfg["worksheet"])


def fetch_leads(cfg):
    """Return a list of dicts mapped to the form fields, read live from the sheet."""
    ws = open_worksheet(cfg)
    records = ws.get_all_records()  # list of dicts keyed by header row

    fcol = cfg["filter_column"]
    fval = str(cfg["filter_value"]).strip().lower()
    qualified_only = cfg.get("qualified_only", False)

    leads = []
    for r in records:
        if str(r.get(fcol, "")).strip().lower() != fval:
            continue
        if qualified_only and str(r.get(COL_QUAL, "")).strip().lower() != "qualified":
            continue

        first, middle, last = split_name(r.get(COL_NAME, ""))
        leads.append({
            "first_name": first,
            "middle_name": middle,
            "last_name": last,
            "full_name": str(r.get(COL_NAME, "") or "").strip(),
            "email": str(r.get(COL_EMAIL, "") or "").strip(),
            "phone": clean_phone(r.get(COL_PHONE, "")),
            "experience": map_experience(r.get(COL_EXP, "")),
            "zip_code": clean_zip(r.get(COL_ZIP, "")),
            "cdl_a": str(r.get(COL_CDL, "") or "").strip(),
        })

    limit = int(cfg.get("limit", 0) or 0)
    return leads[:limit] if limit > 0 else leads


if __name__ == "__main__":
    import json
    from pathlib import Path

    cfg = json.loads(Path("config.json").read_text())
    rows = fetch_leads(cfg)
    print(f"{len(rows)} leads from '{cfg['worksheet']}' "
          f"where {cfg['filter_column']} == {cfg['filter_value']}"
          f"{' (qualified only)' if cfg.get('qualified_only') else ''}")
    for r in rows[:5]:
        print(" ", r["full_name"], "|", r["email"], "|", r["phone"],
              "|", r["zip_code"], "| exp", r["experience"] or "-")
    if len(rows) > 5:
        print(f"  ... and {len(rows) - 5} more")
