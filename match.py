"""Compare website locations with CRM accounts and return a list of proposals.

Pure logic: nothing here calls the network or the database.
"""
from rapidfuzz import fuzz

BELLHAVEN = "0015QAPLGS3FVYEEEM"

SAME_NAME = 90        # name score needed to match when the street does not
FORMATTING_ONLY = 80  # name changes scoring at least this are only spelling/format

ABBREVIATIONS = {
    "street": "st", "road": "rd", "avenue": "ave", "boulevard": "blvd",
    "drive": "dr", "lane": "ln", "pike": "pk", "court": "ct", "place": "pl",
    "north": "n", "south": "s", "east": "e", "west": "w",
    "northwest": "nw", "northeast": "ne", "southwest": "sw", "southeast": "se",
}

# Website wording -> CRM wording. Only used when creating an account.
CARE_TYPES = {
    "Assisted Living": "Assisted Living",
    "Memory Support": "Memory Care",
    "Short-Term Rehabilitation & Nursing": "Skilled Nursing",
}

# CRM field -> website field
FIELDS = {
    "billing_street": "address",
    "billing_city": "city",
    "billing_state": "state",
    "billing_zip": "zip",
    "phone": "phone",
}


# ---------- comparing ----------

def normalize_street(street):
    words = street.lower().replace(".", "").replace(",", "").split()
    return " ".join(ABBREVIATIONS.get(word, word) for word in words)


def name_score(a, b):
    return fuzz.token_sort_ratio(a.lower(), b.lower())


def same_city(location, account):
    return (location["city"].lower(), location["state"]) == (
        account["billing_city"].lower(), account["billing_state"])


def is_match(location, account):
    """Street + zip (or city) is the main evidence. Name only helps within the same city."""
    if normalize_street(location["address"]) == normalize_street(account["billing_street"]):
        return location["zip"] == account["billing_zip"] or same_city(location, account)
    return same_city(location, account) and name_score(location["name"], account["name"]) >= SAME_NAME


def follow_chow(account, by_id):
    """After a change of ownership the old account points to the current one."""
    seen = set()
    while account["chow_current_account"] in by_id and account["account_id"] not in seen:
        seen.add(account["account_id"])
        account = by_id[account["chow_current_account"]]
    return account


def find_other_operator(account, accounts):
    """Return an active account at the same address under a different, known parent."""
    for other in accounts:
        if (other["parent_id"] not in ("", BELLHAVEN) and other["status"] == "Active"
                and other["billing_zip"] == account["billing_zip"]
                and normalize_street(other["billing_street"]) == normalize_street(account["billing_street"])):
            return other
    return None


def find_matches(location, accounts, contacts, by_id):
    """Return matching accounts, best one first."""
    matches = {}
    for account in accounts:
        if is_match(location, account) and not account["duplicate_of_account"]:
            current = follow_chow(account, by_id)
            matches[current["account_id"]] = current

    # Keep the account with the most history: a wrong field is a cheap fix,
    # but contacts and other related records are hard to move completely.
    def quality(account):
        return (
            account["parent_id"] == BELLHAVEN,
            bool(account["lifetime_revenue"] or account["outstanding_ar"]),
            sum(1 for c in contacts if c["account_id"] == account["account_id"]),
            name_score(location["name"], account["name"]),
            account["phone"] == location["phone"],
            sum(1 for value in account.values() if value),  # more complete data
            account["account_id"],  # keeps the result the same on every run
        )
    return sorted(matches.values(), key=quality, reverse=True)


# ---------- building proposals ----------

def proposal(type, account, proposed, evidence, actions=None, also_check=()):
    """Describe one change. By default, approving it patches `proposed` onto the account."""
    account_id = account["account_id"]
    current = {field: account.get(field, "") for field in [*proposed, *also_check]}
    return {
        "key": "|".join([type, account_id] + [f"{k}={v}" for k, v in proposed.items()]),
        "type": type,
        "account_id": account_id,
        "account_name": account["name"],
        "current": current,
        "proposed": proposed,
        "evidence": evidence,
        "actions": actions or [{"method": "update", "account_id": account_id, "fields": proposed}],
    }


def add_note(account, text):
    return f"{account['note']}\n{text}".strip()


def money(account):
    return f"lifetime revenue {account['lifetime_revenue']}, outstanding AR {account['outstanding_ar']}"


def must_preserve(account):
    """SOP: with revenue history AND open AR, billing needs the old account left as it is."""
    return account["lifetime_revenue"] > 0 and account["outstanding_ar"] > 0


def has_bad_money(account):
    revenue, ar = account["lifetime_revenue"], account["outstanding_ar"]
    return revenue is None or ar is None or revenue < 0 or ar < 0 or (revenue == 0 and ar > 0)


def new_account_fields(location, care_type, note):
    fields = {crm: location[web] for crm, web in FIELDS.items()}
    return {"name": location["name"], "parent_id": BELLHAVEN, **fields,
            "care_type": care_type, "status": "Active", "note": note}


def propose_review(account, reason):
    proposed = {"status": "Needs Review", "note": add_note(account, reason)}
    return proposal("needs_review", account, proposed, reason)


def propose_create(location, accounts):
    care_type = CARE_TYPES.get(location["care_offerings"][0], "")
    fields = new_account_fields(location, care_type, f"Created from website: {location['url']}")
    evidence = f"On the website ({location['url']}) but no CRM account has this address."

    # Show look-alikes, so the reviewer can see they were considered and rejected.
    core_name = location["name"].lower().replace("bellhaven at ", "").replace("bellhaven of ", "")
    for account in accounts:
        if core_name in account["name"].lower():
            evidence += (f" Not the same place: {account['name']}, {account['billing_street']},"
                         f" {account['billing_city']} {account['billing_state']}.")

    new = {"account_id": f"new:{location['url'].split('/')[-1]}", "name": location["name"]}
    return proposal("create", new, fields, evidence, [{"method": "create", "fields": fields}])


def propose_chow(location, account):
    """Open revenue and AR must stay on the old account, so create a new one and link to it."""
    note = f"Change of ownership from {account['parent_name'] or 'no parent'}. Old account: {account['account_id']}"
    fields = new_account_fields(location, account["care_type"], note)
    evidence = (f"Same address as {location['url']}, but parent is {account['parent_name'] or 'empty'}. "
                f"Has {money(account)}, so the old account stays as is and only gets a link to the new one.")
    actions = [
        {"method": "create", "fields": fields},
        {"method": "update", "account_id": account["account_id"],
         "fields": {"chow_current_account": "NEW_ID"}},  # replaced with the id from the create step
    ]
    return proposal("change_of_ownership", account, fields, evidence, actions,
                    also_check=["chow_current_account", "lifetime_revenue", "outstanding_ar"])


def contacts_to_move(loser, survivor, contacts):
    """Contacts on the losing account, except people the survivor already has."""
    def person(contact):
        return (contact["name"].lower(), contact["email"].lower(), contact["phone"])

    existing = {person(c) for c in contacts if c["account_id"] == survivor["account_id"]}
    return [c for c in contacts if c["account_id"] == loser["account_id"] and person(c) not in existing]


def propose_duplicate(loser, survivor, contacts):
    text = (f"Duplicate of {survivor['name']} ({survivor['account_id']}): "
            f"same location, {loser['billing_street']}, {loser['billing_city']}.")
    if must_preserve(loser):
        text += f" BILLING: this account still has {money(loser)}."
    proposed = {"duplicate_of_account": survivor["account_id"], "status": "Inactive",
                "note": add_note(loser, text)}
    evidence = f"{text} Parent here: {loser['parent_name'] or 'empty'}; parent of kept account: {survivor['parent_name'] or 'empty'}."

    actions = []
    for contact in contacts_to_move(loser, survivor, contacts):
        evidence += f" Moves contact {contact['name']} ({contact['title']}) to the kept account."
        actions.append({"method": "update_contact", "contact_id": contact["contact_id"],
                        "fields": {"account_id": survivor["account_id"]}})
    actions.append({"method": "update", "account_id": loser["account_id"], "fields": proposed})
    return proposal("duplicate", loser, proposed, evidence, actions)


def propose_moved_away(account, other, contacts):
    """A Bellhaven account left the website and another operator has an account at its address."""
    reason = (f"Not on the Bellhaven website, and {other['name']} ({other['account_id']}, parent "
              f"{other['parent_name']}) has the same address, so this location likely changed owner.")
    if must_preserve(account):
        return proposal("moved_away", account, {"chow_current_account": other["account_id"]},
                        f"{reason} Has {money(account)}, so this account stays as is and only gets a link. "
                        "The account under the new parent already exists, so nothing is created.",
                        also_check=["parent_id", "lifetime_revenue", "outstanding_ar"])
    duplicate = propose_duplicate(account, other, contacts)
    duplicate["evidence"] = f"{reason} {money(account)}. {duplicate['evidence']}"
    return duplicate


def propose_fixes(location, account):
    """Parent, name and field corrections on an account we keep."""
    proposals = []
    if account["parent_id"] != BELLHAVEN:
        proposals.append(proposal(
            "wrong_parent", account, {"parent_id": BELLHAVEN},
            f"On the Bellhaven website ({location['url']}), but parent is "
            f"{account['parent_name'] or 'empty'}. {money(account)}, so the parent can be changed directly.",
            also_check=["lifetime_revenue", "outstanding_ar"]))

    if account["name"] != location["name"]:
        score = name_score(account["name"], location["name"])
        type = "rename_formatting" if score >= FORMATTING_ONLY else "rename_rebrand"
        proposed = {"name": location["name"], "note": add_note(account, f"Formerly: {account['name']}")}
        proposals.append(proposal(type, account, proposed,
                                  f"Same location as {location['url']}. Name similarity {score:.0f}/100."))

    for crm_field, web_field in FIELDS.items():
        old, new = account[crm_field], location[web_field]
        if crm_field == "billing_street":
            same = normalize_street(old) == normalize_street(new)  # "St" vs "Street" is not an error
        else:
            same = old.lower() == new.lower()
        if not same:
            proposals.append(proposal("field_fix", account, {crm_field: new},
                                      f"Website {location['url']} shows {new}."))
    return proposals


def build_proposals(locations, accounts, contacts):
    by_id = {account["account_id"]: account for account in accounts}
    proposals = []
    matched_ids = set()

    # 1. Website -> CRM
    for location in locations:
        matches = find_matches(location, accounts, contacts, by_id)
        matched_ids.update(account["account_id"] for account in matches)
        if not matches:
            proposals.append(propose_create(location, accounts))
            continue

        survivor, losers = matches[0], matches[1:]
        for account in matches:
            if has_bad_money(account):
                if account["status"] != "Needs Review":
                    proposals.append(propose_review(account, f"Unexpected amounts: {money(account)}. Check with billing."))
            elif account in losers:
                proposals.append(propose_duplicate(account, survivor, contacts))
            elif account["parent_id"] != BELLHAVEN and must_preserve(account):
                proposals.append(propose_chow(location, account))
            else:
                proposals += propose_fixes(location, account)

    # 2. CRM -> website: active Bellhaven accounts the website does not list
    for account in accounts:
        if (account["parent_id"] != BELLHAVEN or account["account_id"] in matched_ids
                or account["status"] != "Active"
                or account["chow_current_account"] or account["duplicate_of_account"]):
            continue
        other = find_other_operator(account, accounts)
        if other and not has_bad_money(account):
            proposals.append(propose_moved_away(account, other, contacts))
        else:
            proposals.append(propose_review(
                account, f"Under Bellhaven in CRM but not on the Bellhaven website. {money(account)}."))
    return proposals
