"""Daily job: scrape website -> fetch CRM -> match -> save proposals for review.

This never writes to the CRM. Changes only happen when someone approves them in app.py.
"""
import json
import sqlite3
from collections import Counter

import crm
import match
import scrape

DB = "proposals.db"


def connect():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    db.execute("""
        CREATE TABLE IF NOT EXISTS proposals (
            key TEXT PRIMARY KEY,      -- same change = same key on every run
            type TEXT,
            account_id TEXT,
            account_name TEXT,
            current TEXT,              -- JSON
            proposed TEXT,             -- JSON
            evidence TEXT,
            actions TEXT,              -- JSON list of API calls to run on approval
            status TEXT DEFAULT 'pending',  -- pending, running, approved, rejected, error
            result TEXT DEFAULT '',
            new_account_id TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            decided_at TEXT
        )""")
    return db


def save_proposals(db, proposals):
    """Refresh the pending list.

    Rejected proposals never come back. Approved ones normally disappear because the
    CRM is fixed; if the same problem shows up again, it goes back to pending.
    """
    # An account with a half-finished change needs a retry, not new proposals.
    unfinished = {row["account_id"] for row in
                  db.execute("SELECT account_id FROM proposals WHERE status IN ('error', 'running')")}
    rejected = {row["key"] for row in db.execute("SELECT key FROM proposals WHERE status = 'rejected'")}
    # A pending row only has a date if it was approved before and came back.
    approved_at = {row["key"]: row["decided_at"] for row in db.execute(
        "SELECT key, decided_at FROM proposals WHERE status IN ('approved', 'pending') AND decided_at IS NOT NULL")}

    db.execute("DELETE FROM proposals WHERE status = 'pending'")
    for p in proposals:
        if p["account_id"] in unfinished or p["key"] in rejected:
            continue
        evidence = p["evidence"]
        date = approved_at.get(p["key"])
        if date:
            evidence = f"CAME BACK: already approved on {date} UTC, but the problem is there again. {evidence}"
        db.execute(
            """INSERT OR REPLACE INTO proposals
               (key, type, account_id, account_name, current, proposed, evidence, actions, decided_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (p["key"], p["type"], p["account_id"], p["account_name"], json.dumps(p["current"]),
             json.dumps(p["proposed"]), evidence, json.dumps(p["actions"]), date))
    db.commit()


def main():
    scrape.main()
    crm.main()
    with open("data/locations.json") as f:
        locations = json.load(f)
    with open("data/crm_accounts.json") as f:
        accounts = json.load(f)
    with open("data/crm_contacts.json") as f:
        contacts = json.load(f)
    if not locations or not accounts:
        raise SystemExit("Website or CRM returned nothing, so no proposals were changed.")

    db = connect()
    save_proposals(db, match.build_proposals(locations, accounts, contacts))
    pending = [row["type"] for row in db.execute("SELECT type FROM proposals WHERE status = 'pending'")]
    print(f"{len(pending)} pending proposals")
    for type, count in Counter(pending).most_common():
        print(f"  {type}: {count}")


if __name__ == "__main__":
    main()
