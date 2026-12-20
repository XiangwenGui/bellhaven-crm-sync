"""Small wrapper around the CRM API. Run it directly to save all accounts and contacts to data/."""
import json
import os

import requests
from dotenv import load_dotenv

load_dotenv()

API = "https://analyst-assessment-production.up.railway.app/api/v1"
HEADERS = {"Authorization": f"Bearer {os.environ['CRM_TOKEN']}"}


def request(method, path, **kwargs):
    response = requests.request(method, API + path, headers=HEADERS, timeout=30, **kwargs)
    response.raise_for_status()
    return response.json()


def list_all(path, **filters):
    """Return all matching records, following pages until we have them all."""
    records = []
    page = 1
    while True:
        result = request("GET", path, params={**filters, "page": page, "page_size": 50})
        records += result["data"]
        if not result["data"] or len(records) >= result["total"]:
            return records
        page += 1


def list_accounts(**filters):
    return list_all("/accounts", **filters)


def list_contacts(**filters):
    return list_all("/contacts", **filters)


def get_account(account_id):
    return request("GET", f"/accounts/{account_id}")


def create_account(fields):
    return request("POST", "/accounts", json=fields)


def update_account(account_id, fields):
    return request("PATCH", f"/accounts/{account_id}", json=fields)


def update_contact(contact_id, fields):
    return request("PATCH", f"/contacts/{contact_id}", json=fields)


def main():
    os.makedirs("data", exist_ok=True)
    for name, records in [("accounts", list_accounts()), ("contacts", list_contacts())]:
        with open(f"data/crm_{name}.json", "w") as f:
            json.dump(records, f, indent=2)
        print(f"Saved {len(records)} {name}")


if __name__ == "__main__":
    main()
