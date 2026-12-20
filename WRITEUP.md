# Bellhaven CRM sync: write-up

## Result

| | |
| --- | --- |
| Website communities matched to one active Bellhaven account | 35 of 35 |
| Proposals approved and written | 46 |
| CRM accounts | 121 before, 127 after (6 created) |
| Proposals when the pipeline runs again | 0 |

## How it works

`scrape.py` reads the website and `crm.py` reads the CRM. `match.py` compares them and returns
proposals, and `pipeline.py` saves those to SQLite. `app.py` is the review page, and the only place
that writes to the CRM. The README has the run command.

**Scraping.** The directory lists 34 communities, but the home page says 35. Bellhaven Meadows of
Findlay is linked only from the home page, so the scraper reads both.

## Matching

The street address, normalized (`Street`/`St`, `West`/`W`), plus zip or city decides a match.
Names are supporting evidence. A near-identical name counts only within the same city; that is
how Ashtabula matched, because its CRM address was a PO Box.

Matching on names alone would have produced false matches:

- Amberly Manor in Hudson, OH and Amberly Manor in Colorado Springs, CO
- Bellhaven at Union Square (118 Union Square Dr) and Union Square Senior Living (240 Market St), both in New Albany, OH
- Bellhaven of Carlisle, PA and Bellhaven of New Carlisle, OH

## What I found

| Type | Count | Action |
| --- | --- | --- |
| Change of ownership into Bellhaven | 2 | New account, old one linked |
| Wrong parent | 4 | Change the parent |
| Moved to another operator | 1 | Link to that operator's account |
| Duplicate | 7 | Inactive, pointing to the kept account |
| Missing in CRM | 4 | Create |
| Not on the website | 2 | Needs Review |
| Name change: rebrand | 5 | Use the website name |
| Name change: formatting only | 4 | Use the website name |
| Field fix | 17 | 15 phones, 1 street, 1 zip |

## Decisions

**Parent changes.** The SOP protects accounts with both revenue history and open AR.

- Marietta and Tiffin have both, so each got a new Bellhaven account. On the old account only
  `chow_current_account` changed.
- Lima, Findlay, Zanesville and Kettering have no open AR, so their parent was changed directly.
- AR without revenue, negative amounts or empty amounts go to Needs Review. None exist today.

**Sandusky.** It is under Bellhaven in the CRM but not on the website, and Millstone Health Partners
has an active account at the same address. I treated it as a move to Millstone. It has revenue and open
AR, so I left the account as it was and linked it to the existing Millstone account. The CRM has no
creation dates, so I cannot prove which account came first. In practice I would confirm with billing.
The old account still shows as active under Bellhaven, which is what the SOP asks for.

**Which duplicate to keep.** In order: already under Bellhaven, has revenue or AR, more contacts,
closer name, matching phone, more filled fields, then account id so the result is always the same.
History comes before name and phone because a wrong field is easy to fix and history is hard to move.
Contacts move to the kept account. This applied to one contact, at Owosso.

**Not on the website.** Alliance and Coldwater are marked Needs Review, not Inactive. A missing page
does not prove that a community closed. Findlay is missing from the directory too.

**Names.** Accounts use the website name, and the note keeps the old one (`Formerly: ...`). I tested the
CRM search and it does not cover notes, so a rep who searches for "Riverbend" will not find Bellhaven of
Chagrin Falls. City and state still work at this size. Putting old names in the account name would make it longer with
every change.

**Fields.** The website wins for phone and address. Ashtabula's PO Box was replaced by the street address,
although it could have been a billing address on purpose. Care type is not compared, because the two
systems use different words for the same thing (Memory Support and Memory Care).

## Safe to run every day

- Nothing is written without approval.
- Before writing, the app checks that the account has not changed since the proposal was made.
- If a two-step change fails halfway, a retry does not create a second account.
- Buttons lock while a request runs, and the page shows the result or the error.
- Fixed accounts produce no new proposals, and rejected proposals stay rejected.
- If an approved fix is undone later, it comes back marked `CAME BACK`. My first version hid these;
  I found that by testing what happens when someone changes a phone number back.
- I saved a snapshot of the CRM before the first approval and compared every field after the changes.

## About the demo recording

All changes were already approved, so I put two accounts back to their original state to record the demo.
I approved the Chagrin Falls rename again. I rejected the Sandusky link on camera to show the reject path,
then restored it afterwards, because a move to Millstone is still the best explanation.

## Limits

- GitHub Actions only reports counts. Decisions are in a local SQLite file, so Actions cannot see
  rejected proposals.
- A duplicate that has both revenue and open AR would be made Inactive with a billing note. None exist
  today. I would ask billing whether it should be left untouched instead.
- Address matching covers common abbreviations, not typos or suite numbers.
- Contacts are only moved between duplicates. I did not compare the website's administrators with CRM contacts.

## What I would build next

1. **A second source for ownership changes.** The website only shows the current state. CMS publishes ownership
   and change-of-ownership data for nursing facilities, with dates. That could settle cases like Sandusky, where
   I inferred the direction of the move but couldn't prove it.
2. **Former names on our side.** I can't change the CRM's search, but the pipeline can keep every name it has seen
   for an account. That would help matching when an address is also wrong or missing, and the review app could
   offer a search by old name.
3. **Shared decisions and alerts.** Decisions live in a local SQLite file, so the GitHub Action can't see what was
   rejected. In production they'd go in a shared database with a login that records who approved what, and the
   daily job would send a Slack message or email for new proposals and for failed or missed runs. The first
   scheduled run started about five hours late, so a missed run shouldn't go unnoticed.
4. **Fail loudly when the scrape looks wrong.** If the website layout changes and the scraper finds 5 communities
   instead of 35, the pipeline would propose changes to about 30 real accounts. It should compare against the count
   on the home page and stop if they differ.
5. **Risk-based review.** Low-risk fixes like phone numbers could be approved in bulk, while parent changes,
   changes of ownership and new accounts always get one-by-one review.
6. **Contacts.** Compare the administrator listed on each website page with the CRM contacts and propose updates.
7. **An undo button.** The app already stores the old values, so it could reverse a field change. New accounts can
   only be made Inactive, because the API has no delete.

## Time spent

About 2.5 hours of active work, spread over two days: roughly 2h15m building the pipeline, reviewing and
approving proposals, and the rest on GitHub setup, testing the scheduled Action, and recording and uploading the demo.

## How I used AI

I used Claude for requirement analysis, coding and testing. It wrote most of the code; I directed the business logic and approved every CRM change myself. My questions shaped several decisions: what to do if an account has open AR but no revenue, whether renaming would stop reps from finding an account, how much contact history should count when choosing between duplicates, and whether Sandusky could have moved the other way. I approved changes in small steps and had each type of write verified against a backup before continuing.
