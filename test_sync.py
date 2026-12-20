"""Tests for the matching rules and for repeated runs. No network: all data is made up."""
import os
import sqlite3
import unittest

os.environ["CRM_TOKEN"] = "test"  # crm.py needs a value; the real token is never used here

import match
import pipeline

LOCATION = {"name": "Bellhaven of Testville", "address": "10 West Main Street", "city": "Testville",
            "state": "OH", "zip": "43000", "phone": "(614) 555-0100",
            "care_offerings": ["Assisted Living"], "url": "https://example.com/communities/testville"}


def account(id="A1", **changes):
    return {"account_id": id, "name": LOCATION["name"], "parent_id": match.BELLHAVEN, "parent_name": "Bellhaven",
            "billing_street": "10 W Main St", "billing_city": "Testville", "billing_state": "OH",
            "billing_zip": "43000", "care_type": "Assisted Living", "status": "Active",
            "phone": LOCATION["phone"], "lifetime_revenue": 0, "outstanding_ar": 0,
            "chow_current_account": "", "duplicate_of_account": "", "note": "", **changes}


def propose(accounts, contacts=(), locations=(LOCATION,)):
    return match.build_proposals(list(locations), accounts, list(contacts))


def types(proposals):
    return [p["type"] for p in proposals]


class MatchingRules(unittest.TestCase):
    def test_correct_account_needs_nothing(self):
        self.assertEqual(propose([account()]), [])

    def test_same_name_in_another_city_is_not_a_match(self):
        other = account(parent_id="OTHER", billing_street="1 Elm St", billing_city="Denver",
                        billing_state="CO", billing_zip="80000")
        self.assertEqual(types(propose([other])), ["create"])

    def test_wrong_parent_is_changed_directly_without_open_ar(self):
        self.assertEqual(types(propose([account(parent_id="OTHER", lifetime_revenue=500)])), ["wrong_parent"])

    def test_revenue_and_ar_create_a_new_account_and_only_link_the_old_one(self):
        [p] = propose([account(parent_id="OTHER", lifetime_revenue=500, outstanding_ar=20)])
        self.assertEqual(p["type"], "change_of_ownership")
        self.assertEqual([a["method"] for a in p["actions"]], ["create", "update"])
        self.assertEqual(p["actions"][1]["fields"], {"chow_current_account": "NEW_ID"})

    def test_odd_amounts_need_review(self):
        for revenue, ar in [(0, 20), (-1, 0), (None, 0)]:
            changed = account(parent_id="OTHER", lifetime_revenue=revenue, outstanding_ar=ar)
            self.assertEqual(types(propose([changed])), ["needs_review"])

    def test_duplicate_with_more_contacts_is_kept(self):
        contacts = [{"contact_id": "C1", "account_id": "A1", "name": "Ann", "title": "", "email": "", "phone": ""}]
        # A2 has the website's phone, but A1 has the contact.
        [p] = [p for p in propose([account("A1", phone="x"), account("A2")], contacts) if p["type"] == "duplicate"]
        self.assertEqual(p["account_id"], "A2")

    def test_not_on_website(self):
        self.assertEqual(types(propose([account()], locations=[])), ["needs_review"])
        owner = account("A2", parent_id="OTHER", parent_name="Other")
        sold = account("A1", lifetime_revenue=500, outstanding_ar=20)
        [p] = propose([sold, owner], locations=[])
        self.assertEqual(p["proposed"], {"chow_current_account": "A2"})


class RepeatedRuns(unittest.TestCase):
    def setUp(self):
        pipeline.DB = ":memory:"
        self.db = pipeline.connect()
        self.addCleanup(self.db.close)

    def run_pipeline(self, accounts):
        pipeline.save_proposals(self.db, propose(accounts))
        return self.db.execute("SELECT * FROM proposals WHERE status = 'pending'").fetchall()

    def decide(self, status):
        self.db.execute("UPDATE proposals SET status = ?, decided_at = '2026-01-01'", (status,))

    def test_running_twice_does_not_add_proposals(self):
        wrong = [account(phone="old")]
        self.assertEqual(len(self.run_pipeline(wrong)), 1)
        self.assertEqual(len(self.run_pipeline(wrong)), 1)

    def test_rejected_never_comes_back(self):
        self.run_pipeline([account(phone="old")])
        self.decide("rejected")
        self.assertEqual(self.run_pipeline([account(phone="old")]), [])

    def test_approved_comes_back_only_if_the_problem_returns(self):
        self.run_pipeline([account(phone="old")])
        self.decide("approved")
        self.assertEqual(self.run_pipeline([account()]), [])  # fixed in the CRM
        [again] = self.run_pipeline([account(phone="old")])   # someone undid the fix
        self.assertIn("CAME BACK: already approved on 2026-01-01", again["evidence"])
        [next_day] = self.run_pipeline([account(phone="old")])  # still marked on the next run
        self.assertEqual(next_day["evidence"], again["evidence"])


if __name__ == "__main__":
    unittest.main()
