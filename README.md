# Bellhaven CRM sync

Compares the Bellhaven website (ground truth) with the CRM and proposes fixes.
A person approves each fix before anything is written to the CRM.

## Run

Set up once. Put `CRM_TOKEN=<your token>` in `.env`, then:

```bash
python3 -m venv venv && ./venv/bin/pip install -r requirements.txt
```

Find proposals and open the review page at http://127.0.0.1:5050:

```bash
./venv/bin/python pipeline.py && ./venv/bin/python app.py
```

## Files

| File | What it does |
| --- | --- |
| `scrape.py` | Website -> `data/locations.json` (home page + every directory page) |
| `crm.py` | CRM API wrapper; accounts and contacts -> `data/crm_*.json` |
| `match.py` | The rules: compares both lists and returns proposals. No network or database |
| `pipeline.py` | Daily job: scrape, fetch, match, save to `proposals.db`. Never writes to the CRM |
| `app.py` | Review page. Approve runs the API calls, Reject hides the proposal |
| `test_sync.py` | Tests for the rules and for re-runs. Run with `./venv/bin/python -m unittest` |

## Rules

- **Match** on normalized street plus zip or city. A name alone never matches; a near-identical
  name in the same city matches when the street differs (for example a PO Box).
- **Several accounts at one address:** keep the one already under Bellhaven, then the one with
  revenue or AR, then the most contacts, then the closest name. The others become Inactive with `duplicate_of_account` set,
  and their contacts move to the kept account.
- **Wrong parent:** change `parent_id`. If the account has revenue AND open AR, create a new
  Bellhaven account instead and only set `chow_current_account` on the old one.
- **Odd amounts** (AR without revenue, negative, empty): Needs Review.
- **Under Bellhaven but not on the website:** if another operator has an account at the same
  address, the location changed owner. Link to it with `chow_current_account` when there is
  revenue AND open AR, otherwise mark it as a duplicate. With no such account: Needs Review.
- **Renames** keep the old name in `note` as `Formerly: ...`.
- Care type wording differs between the two systems, so it is not compared.

## Running it every day

Fixed accounts produce no new proposals. Each proposal also has a stable key, so a rejected
one never comes back. If an approved fix is undone later, it returns to the list, marked `CAME BACK`.

- `cron.txt` runs the pipeline locally. On macOS, cron may need Full Disk Access to read
  a project inside Documents.
- `.github/workflows/daily.yml` runs the same check on GitHub every day, or on demand with the
  **Run workflow** button. It needs a repository secret named `CRM_TOKEN`.

GitHub Actions only reports how many proposals there are. It never writes to the CRM; review and
approval happen in the local app. Each Actions run starts on a fresh machine without
`proposals.db`, so a proposal rejected locally would still be counted there. In production the
decisions would live in a shared database that the daily job and the review app both use.
