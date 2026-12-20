"""Review page: approve or reject proposals. Approving is the only thing that writes to the CRM."""
import json

import requests
from flask import Flask, redirect, render_template, request, url_for

import crm
import match
import pipeline

app = Flask(__name__)

# Type -> heading, in the order shown on the page
TYPES = {
    "change_of_ownership": "Change of ownership (create new account, link the old one)",
    "wrong_parent": "Wrong parent",
    "moved_away": "Moved to another operator",
    "duplicate": "Duplicates",
    "create": "Missing in CRM",
    "needs_review": "Needs review",
    "rename_rebrand": "Name change: rebrand",
    "rename_formatting": "Name change: formatting only",
    "field_fix": "Field fixes",
}


def load(row):
    p = dict(row)
    for field in ("current", "proposed", "actions"):
        p[field] = json.loads(p[field])
    return p


@app.get("/")
def index():
    db = pipeline.connect()
    open_rows = [load(r) for r in db.execute("SELECT * FROM proposals WHERE status IN ('pending', 'error') ORDER BY account_name")]
    history = [load(r) for r in db.execute("SELECT * FROM proposals WHERE status NOT IN ('pending', 'error') ORDER BY decided_at DESC")]
    groups = [(type, title, [p for p in open_rows if p["type"] == type]) for type, title in TYPES.items()]
    # The proposal that was just decided, so the page can say what happened to it
    last = db.execute("SELECT * FROM proposals WHERE key = ?", (request.args.get("last"),)).fetchone()
    return render_template("index.html", groups=groups, history=history, total=len(open_rows), last=last)


def check_unchanged(p):
    """Stop if the CRM no longer looks the way it did when the proposal was made."""
    first = p["actions"][0]
    if first["method"] == "create" and not p["new_account_id"]:
        for account in crm.list_accounts(zip=first["fields"]["billing_zip"]):
            if (account["name"], account["parent_id"]) == (first["fields"]["name"], match.BELLHAVEN):
                raise ValueError(f"Already exists as {account['account_id']}. Run pipeline.py again.")
    if p["type"] == "create":
        return
    live = crm.get_account(p["account_id"])
    for field, value in p["current"].items():
        if live[field] != value:
            raise ValueError(f"{field} is now {live[field]!r} in the CRM. Run pipeline.py again.")


def execute(db, p):
    """Run the proposal's API calls in order."""
    check_unchanged(p)
    new_id = p["new_account_id"]
    for action in p["actions"]:
        if action["method"] == "create":
            if new_id:
                continue  # created on an earlier try: do not create it twice
            new_id = crm.create_account(action["fields"])["account_id"]
            db.execute("UPDATE proposals SET new_account_id = ? WHERE key = ?", (new_id, p["key"]))
            db.commit()
        elif action["method"] == "update_contact":
            crm.update_contact(action["contact_id"], action["fields"])
        else:
            fields = {k: new_id if v == "NEW_ID" else v for k, v in action["fields"].items()}
            crm.update_account(action["account_id"], fields)


@app.post("/decide")
def decide():
    db = pipeline.connect()
    key = request.form["key"]
    approve = request.form["decision"] == "approve"

    # Claim the proposal first, so a double click cannot run it twice.
    claimed = db.execute(
        """UPDATE proposals SET status = ?, decided_at = CURRENT_TIMESTAMP
           WHERE key = ? AND status IN ('pending', 'error')""",
        ("running" if approve else "rejected", key)).rowcount
    db.commit()

    if claimed and approve:
        p = load(db.execute("SELECT * FROM proposals WHERE key = ?", (key,)).fetchone())
        try:
            execute(db, p)
            status, result = "approved", "Done"
        except requests.HTTPError as error:
            status, result = "error", f"{error}: {error.response.text[:300]}"
        except Exception as error:
            status, result = "error", str(error)
        db.execute("UPDATE proposals SET status = ?, result = ? WHERE key = ?", (status, result, key))
        db.commit()
    return redirect(url_for("index", last=key))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5050)
