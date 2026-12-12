# Synthetic Dataset

75 made-up applications for testing and demonstrating the Welfare Recovery Agent.
No real person, number, bank or district is used. AP-CLSS is a fictional scheme, and
every time limit and validity period is a demo value, not a government rule.

## The five use cases

| # | Applications | Use case | What is in it | Open | Resolved |
|---|---|---|---|---|---|
| 1 | APP001-APP015 | Expired documents | 5 each of income certificate, identity proof and bank passbook | 12 | 3 |
| 2 | APP016-APP030 | Wrong type or name mismatch | 7 wrong type, 8 name mismatch | 12 | 3 |
| 3 | APP031-APP045 | Bank processing delays | Reason recorded; 3 have no recorded owner | 12 | 3 |
| 4 | APP046-APP060 | Unexplained delays | Five stages; no reason; most have no owner | 24 | 6 |
| 5 | APP061-APP075 | Multiple issues | Five combinations, 3 applications each | 38 | 2 |

"Open" and "Resolved" count issues, not applications. The total is 115 issues: 98 open
and 17 resolved. Open priorities are P1: 15, P2: 79, P3: 4. The catalogue has no P4 issue.

## How delays are reported

| Meaning | Issue code | When |
|---|---|---|
| Application overdue | `WF_STAGE_OVERDUE` | More days in the stage than its demo limit |
| Unknown delay reason | `WF_STALL_UNEXPLAINED` | Overdue and no reason is recorded |

An unexplained delay has both issues on the same application, but **one** recovery
action: `INVESTIGATE`, on the unknown-reason issue. A recorded stage owner is named in
that action. If a reason is recorded later, the unknown-reason issue is resolved and the
overdue issue gets its own follow-up action.

So there are 115 issues but 97 recovery actions: 18 delays are unexplained.

## How documents are checked

Every check that has the information it needs is run, so one document can have several
issues:

- **Wrong type:** the document provided is not the type asked for.
- **Expired:** uses the validity of the type really provided. A type with no validity
  in the rules, such as a ration card, is not checked for expiry.
- **Name mismatch:** checked even when the type is wrong.
- **Missing:** no document of a required type. No other check is possible.

Only the latest document of each required type is checked.

Use case 5 combinations:

| Applications | Problems |
|---|---|
| APP061-APP063 | Expired document and name mismatch. In APP061 and APP062 both are on one document. APP063 also has an invalid mobile, and its expired document was replaced. |
| APP064-APP066 | Wrong document type, still awaiting verification, and invalid mobile |
| APP067-APP069 | Bank delay and missing document |
| APP070-APP072 | Wrong type, expired and name mismatch. In APP070 and APP071 the wrong document also has the wrong name. APP072 has one part fixed. |
| APP073-APP075 | Unexplained delay and missing bank details |

## Good applications to demonstrate

| Application | Shows |
|---|---|
| APP001 | An open expired document |
| APP013 | An expired document that was replaced, so the issue is resolved |
| APP031 | Bank delay with the bank recorded as owner |
| APP034 | Bank delay with a reason but no owner |
| APP047 | Delay with no reason and no owner |
| APP070 | Three document problems at once |

## Files

All are in `data/synthetic/`.

| File | Rows | Fields |
|---|---|---|
| `applicants.json` | 75 | applicant_id, name, date_of_birth, mobile, district, locality |
| `applications.json` | 75 | application_id, applicant_id, scheme_id, livelihood_sector, annual_household_income, application_date, application_status, bank_reference, ifsc_reference, bank_account_status |
| `documents.json` | 230 | document_id, application_id, required_type, actual_type, name_on_document, issue_date, status, recorded_at |
| `stage_events.json` | 303 | event_id, application_id, recorded_by_user_id, event_type, stage, owner, reason_code, occurred_at |
| `users.json` | 9 | user_id, applicant_id, display_name, role (4 staff, 5 citizens) |
| `cases.json` | 75 | use case, scenario and expected issues of each application |

The first five match the database tables. `cases.json` is not loaded into the
database; it is the answer key used to test the checks.

Issues and recovery actions are **not** stored in these files. The seed script creates
them by running the Python checks, so they always agree with the rules. AI calls and
audit entries are left empty.

## How to use it

Run these from the project folder.

```powershell
.\venv\Scripts\python.exe -m src.seed
```

Adds any of the 75 applications that are missing. It is safe to run again. It does not
update applications that are already there.

```powershell
.\venv\Scripts\python.exe -m src.seed --reset
```

Moves `data/app.db` to `data/app.backup.db`, then builds a new one. Only one backup is
kept. Use this after the dataset or the rules change. Close anything using the database
first.

```powershell
.\venv\Scripts\python.exe -m src.generate_data
```

Rewrites the JSON files. Edit `src/generate_data.py` to change the cases, not the JSON.

## Demo clock and rules

**The stage limits and validity periods below are prototype assumptions. They are not
official government rules or deadlines.** They can be changed in
`data/processed/scheme_rules.json` without changing code. The 75 cases were designed
around these values, so after a large change some seed checks may fail until the cases
in `src/generate_data.py` are adjusted.

- The demo date is in `data/config/demo_settings.json` (2026-12-08). All dates are
  counted back from it, so results do not depend on today's date. After changing it,
  run `generate_data`, then `seed --reset`.
- Stage limits and document validity are in `data/processed/scheme_rules.json`.

| Stage | Demo limit (days) | | Document | Demo validity (days) |
|---|---|---|---|---|
| DOC_VERIFICATION | 7 | | INCOME_CERTIFICATE | 180 |
| DEPT_SCRUTINY | 10 | | IDENTITY_PROOF | 3650 |
| SANCTIONED | 5 | | BANK_PASSBOOK | 365 |
| BANK_PROCESSING | 8 | | | |
| SUBSIDY_RELEASE | 10 | | | |

- Delay reasons are listed in `data/config/delay_reasons.json`.
- A stage is overdue only when the days are **more than** the limit.

## Limits

- There are no duplicate applications, so `DUP_POSSIBLE` is not tested.
- Each applicant has exactly one application.
- Combined case summaries will come with the AI phase.
