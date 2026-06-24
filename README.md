# RE Garrison form auto-fill (reads the live Google Sheet)

Reads leads **directly from your Google Sheet each run** — the `Merged` tab,
rows where `Source Tab = RE Garrison` — and fills the Double Nickel short-form
for each one. No copy of the sheet is created; the sheet stays the source of truth.

## 1. Create a service account and share the sheet (one-time, ~5 min)

1. Go to https://console.cloud.google.com/ → create or pick a project.
2. Enable the **Google Sheets API** (APIs & Services → Library → "Google Sheets API" → Enable).
3. APIs & Services → **Credentials** → Create credentials → **Service account**. Name it anything, create.
4. Open the service account → **Keys** → Add key → **Create new key** → **JSON**. A JSON file downloads.
5. Rename that file to `service_account.json` and put it in this folder (next to `fill_form.py`).
6. Open the JSON, copy the `"client_email"` value (looks like
   `name@project.iam.gserviceaccount.com`).
7. In your Google Sheet, click **Share**, paste that email, give it **Viewer**, and send.

That's the only access needed — Viewer on this one sheet. Nothing else is touched.

## 2. Install

```bash
cd form-autofill
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Google Chrome must be installed locally (the driver is fetched automatically).

## 3. Verify the sheet read (no browser)

```bash
python sheet_leads.py
```
Prints how many RE Garrison leads it found and a 5-row preview. If you see a
`403`/permission error, the sheet isn't shared with the service-account email yet.

## 4. Run

```bash
python fill_form.py --limit 1     # fill ONE lead, pause before submit (test first)
python fill_form.py               # fill each qualified lead, pause for your review
python fill_form.py --submit      # fill AND submit each qualified lead
python fill_form.py --all         # include every RE Garrison row, not just Qualified
python fill_form.py --submit --headless
```

## Config (`config.json`)

| key | meaning |
|---|---|
| `spreadsheet_id` | your sheet's ID (already set) |
| `worksheet` | tab to read — `Merged` |
| `filter_column` / `filter_value` | `Source Tab` = `RE Garrison` |
| `qualified_only` | `true` = only rows marked Qualified for RE Garrison |
| `service_account_file` | path to the JSON key |
| `auto_submit` | `true` submits without pausing |
| `limit` | `0` = all; or cap the number of leads |

## Notes
- Field mapping: Full Name → first/middle/last, Primary Phone → 10 digits,
  ZIP+4 → 5 digits. Experience: blank/0 → 0, 1/2/3 → as-is,
  "4+" → a random pick from 4, 4.5, 5, 5.5, 6.
- Some sheet rows have blank experience or junk names; with `auto_submit` off
  you can review each form before it's submitted.

---

## Running on Render (cloud)

Render is headless Linux with no Chrome, so the included `Dockerfile` installs
Chromium + chromedriver. The service is a **Cron Job**: it runs on a schedule
*and* can be run on demand from the dashboard's **"Trigger run"** button.

### Deploy steps
1. Push this folder to a GitHub repo. `.gitignore` keeps `service_account.json`
   out of git — **never commit the key.**
2. In Render: **New → Blueprint**, point it at the repo. It reads `render.yaml`
   and creates the `re-garrison-form-filler` cron job.
3. Open the service → **Environment** → add a secret:
   - `GOOGLE_SERVICE_ACCOUNT_JSON` = paste the **entire contents** of your
     `service_account.json` (the whole `{ ... }` block).
4. Deploy. It now runs on the schedule in `render.yaml`, and you can hit
   **Trigger run** anytime for an on-demand run.

### How credentials work in the cloud
`sheet_leads.py` reads `GOOGLE_SERVICE_ACCOUNT_JSON` from the environment when
present (Render), and falls back to the local `service_account.json` file
(your laptop). Same code, both places.

### Behavior is controlled by env vars (set in render.yaml / dashboard)
| env var | effect |
|---|---|
| `SUBMIT=true` | actually submit each form |
| `HEADLESS=true` | run Chrome with no display (required on Render) |
| `NO_PAUSE=true` | don't wait for keyboard between leads (required on a server) |
| `ALL=true` | include every RE Garrison row, not just Qualified |
| `LIMIT=5` | cap leads per run (use for first cloud test) |

`HEADLESS` and `NO_PAUSE` are already set in the Dockerfile.

### Scheduled vs on-demand
- **Scheduled:** edit `schedule:` in `render.yaml` (cron, UTC).
- **On-demand:** leave the schedule rare, and click **Trigger run** when needed.

### Cautions on a server
- Use the **starter** plan or higher — the free 512 MB tier often OOM-kills
  headless Chrome.
- Submitting many real applications from a datacenter IP can trip the form's
  bot/rate-limit protection. Start with `LIMIT=5`, watch the logs, then scale up.
- A cron run with `SUBMIT=true` re-submits the qualified leads every time it
  runs — there's no dedupe against past submissions. Keep the schedule
  infrequent (or rely on manual triggers) unless you add tracking.
