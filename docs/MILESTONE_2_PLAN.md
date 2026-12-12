# Milestone 2 — Scheme Catalogue and Configuration: Proposal and Plan

**Status: APPROVED on 2026-12-10 and IMPLEMENTED.** The values are fictional demo assumptions. Milestone 3 (eligibility evaluation) has not started.
Source of truth: `Welfare_Application_Recovery_Agent_Dashboard_Workflow_Specification.md` §4, §5, §6 and §18 (Milestone 2).
Proposed configuration: [`data/config/schemes.json`](../data/config/schemes.json) (`approval.status = "APPROVED"`, version 1.0).

> Every scheme, criterion, limit and document rule below is a **fictional demonstration assumption** for a student prototype. None of it is an official government scheme, rule, benefit or deadline. No benefit amounts are defined.

---

## 1. The three proposed schemes

| | Scheme A | Scheme B | Scheme C |
|---|---|---|---|
| ID | `DEMO-FARM` | `DEMO-BIZ` | `DEMO-LIVE` |
| Name | Demo Farmer Support Scheme | Demo Small Business Support Scheme | Demo Livelihood Assistance Scheme |
| Intended demo group | Livelihood sector is agriculture | Running a small business or street vending | Self-employed, artisan/handicraft, service workers |
| Sectors accepted (existing `LivelihoodSector` values) | `AGRICULTURE` | `SMALL_BUSINESS`, `STREET_VENDOR` | `SELF_EMPLOYED`, `ARTISAN_HANDICRAFT`, `SERVICE_WORKER` |
| Version | `0.1-proposed` | `0.1-proposed` | `0.1-proposed` |

`LIVESTOCK_DAIRY` and `HOME_BASED` are not covered by any scheme. The specification does not assign them, so I did not add them.

## 2. Eligibility questions and proposed criteria

Each question has one rule. Python returns one of three results per criterion (§5): **satisfied**, **not satisfied**, or **more information needed** (the answer is blank or "Not sure"). A criterion that is not configured is reported as "cannot be assessed".

### Scheme A — Demo Farmer Support
| # | Question | Answer type | Proposed rule (demo value) |
|---|---|---|---|
| 1 | What is your main livelihood? | choice | is `AGRICULTURE` |
| 2 | What is your annual household income (INR)? | number | **≤ 2,00,000** |
| 3 | Which district do you live in? | choice (+ "other") | one of the 5 demo districts |
| 4 | Do you cultivate farm land (owned or leased)? | yes / no / not sure | yes |
| 5 | How many acres of land do you cultivate? | number | **≤ 5 acres** |

### Scheme B — Demo Small Business Support
| # | Question | Answer type | Proposed rule (demo value) |
|---|---|---|---|
| 1 | What is your main livelihood? | choice | `SMALL_BUSINESS` or `STREET_VENDOR` |
| 2 | Annual household income (INR)? | number | **≤ 3,00,000** |
| 3 | District? | choice (+ "other") | one of the 5 demo districts |
| 4 | For how many months has the business been running? | number | **≥ 6 months** |

### Scheme C — Demo Livelihood Assistance
| # | Question | Answer type | Proposed rule (demo value) |
|---|---|---|---|
| 1 | What is your main livelihood? | choice | `SELF_EMPLOYED`, `ARTISAN_HANDICRAFT` or `SERVICE_WORKER` |
| 2 | Annual household income (INR)? | number | **≤ 2,50,000** |
| 3 | District? | choice (+ "other") | one of the 5 demo districts |

The demo districts are the five already used in the synthetic data: Demo North, Demo South, Demo East, Demo West and Demo Central. Existing synthetic incomes range from INR 60,000 to 1,57,500, so each limit leaves room for both a "satisfied" and a "not satisfied" test case.

## 3. Application form fields

**Common fields (all three schemes)** — mapped onto columns that already exist, so new applications still work with the recovery engine:

| Form section (§6) | Field | Required | Prefilled from | Stored in |
|---|---|---|---|---|
| Applicant details | Full name | yes (read-only) | profile | `applicants.name` |
| | Mobile (10 digits) | yes | profile | `applicants.mobile` |
| | District | yes | profile | `applicants.district` |
| | Locality | no | profile | `applicants.locality` |
| Household and income | Annual household income | yes | eligibility answer | `applications.annual_household_income` |
| Livelihood | Livelihood sector (only the scheme's own sectors) | yes | eligibility answer | `applications.livelihood_sector` |

**Scheme-specific fields** (stored later in Milestone 4; see section 6):

| Scheme | Field | Type | Required | Limits |
|---|---|---|---|---|
| A | Land cultivated (acres) | number | yes | 0–1000 (prefilled from eligibility) |
| A | Land owned or leased | choice: Owned / Leased / Both | yes | |
| A | Main crop | text | no | 60 characters |
| B | Type of business | choice: Retail shop / Food stall / Repair service / Tailoring / Other | yes | |
| B | Business name | text | no | 80 characters |
| B | Months in operation | number | yes | 0–1200 (prefilled) |
| B | People working in the business, including you | number | yes | 1–100 |
| C | Describe your work | text | yes | 80 characters |
| C | Years doing this work | number | yes | 0–80 |
| C | Where do you mainly work? | choice: Home / Workshop / Customer premises / Mobile | yes | |

Not collected (§6): Aadhaar number, bank account number, IFSC, passwords and any other real ID number.

## 4. Required documents

| Document type | Label shown to the citizen | A | B | C | Demo validity | Name must match the application |
|---|---|---|---|---|---|---|
| `IDENTITY_PROOF` | Identity / name proof | ✓ | ✓ | ✓ | 3650 days | yes |
| `INCOME_CERTIFICATE` | Income proof | ✓ | ✓ | ✓ | 180 days | yes |
| `LAND_RECORD` | Land or cultivation record | ✓ | | | 365 days | yes |
| `BUSINESS_PROOF` | Business activity proof (for example a shop or vending registration) | | ✓ | | 365 days | yes |
| `LIVELIHOOD_PROOF` | Livelihood proof (artisan card, work certificate or photo of work) | | | ✓ | 365 days | **no** (a photo of work has no printed name) |

Upload rules (used in Milestone 5, not now): `.pdf`, `.jpg`, `.jpeg`, `.png`; MIME types are checked as well; 5 MB at most.

The new schemes **do not include the bank stages** (`SANCTIONED`, `BANK_PROCESSING`, `SUBSIDY_RELEASE`). Those stages need bank details, and the new forms do not collect bank details. The proposed stages are `SUBMITTED` → `DOC_VERIFICATION` (7-day demo limit) → `DEPT_SCRUTINY` (10-day demo limit) → `COMPLETED` / `REJECTED`. `COMPLETED` and `REJECTED` are recorded simulated stages, never decisions made by the prototype.

## 5. JSON configuration structure

```text
data/config/schemes.json
├── config_version            "0.1-proposed"
├── approval                  { status: PROPOSED | APPROVED, approved_by, approved_on }
├── notice                    fictional-demo disclaimer
├── legacy_schemes
│   └── AP-CLSS               { rules_file: data/processed/scheme_rules.json, published: false }
├── common
│   ├── district_choices      the 5 demo districts
│   ├── upload_rules          extensions, MIME types, max size
│   ├── stages                same shape as scheme_rules.json  { max_days, bank_details_required }
│   └── applicant_fields      shared form fields with prefill_from / stored_in
└── schemes
    └── DEMO-FARM | DEMO-BIZ | DEMO-LIVE
        ├── version, published, name, short_purpose, purpose, intended_group
        ├── allowed_sectors
        ├── demo_assumptions          shown on the detail page
        ├── eligibility_criteria[]    { id, question, answer_type, rule: {type, value(s)}, summary }
        ├── form_fields[]             { key, label, section, type, required, min/max, choices, prefill_from }
        ├── required_documents{}      same shape as scheme_rules.json  { valid_for_days } + label, name_must_match
        └── stages_from               "common.stages"
```

Rule types (only four, all deterministic): `one_of`, `equals`, `at_most`, `at_least`.

**Design choice:** `stages` and `required_documents` use **exactly the same shape** as `scheme_rules.json`. The existing engine functions can therefore check a new scheme without being rewritten. This was tested: `check_documents()` and `check_delay()` were run on each proposed scheme block. They correctly reported the missing scheme documents and an overdue `DOC_VERIFICATION` stage. No code was changed for that test.

## 6. How AP-CLSS stays compatible

1. `data/processed/scheme_rules.json` is **not changed**. `AP-CLSS` is listed under `legacy_schemes` with `published: false`, so it never appears in Browse Schemes and cannot be used for new applications.
2. The 75 applications keep `scheme_id = 'AP-CLSS'`. No row is renamed, converted or re-seeded.
3. In Milestone 2, the global `RULES` is replaced by one loader function, `get_scheme_rules(scheme_id)`. For `AP-CLSS` it returns the **same dictionary** as today. The recovery engine (`detect`, `sync_issues`) then looks up the rules by each application's own `scheme_id`.
4. **Safety test:** before the change, the issues that `detect()` finds for all 75 applications are recorded as a snapshot. After the change they must be identical. The 146 existing tests must also still pass.
5. `src/generate_data.py` and `src/seed.py` keep using `AP-CLSS`, so the synthetic dataset can always be rebuilt the same way.

### Database changes

**None in Milestone 2.** The catalogue is configuration only. Two changes will be needed **later**. They are listed here so they can be reviewed early, and they will not be applied now:

| When | Change | Why |
|---|---|---|
| Milestone 3 | New table `eligibility_checks` | Store the answers, result and `version` used |
| Milestone 4 | Optional column `applications.scheme_version`, and new tables `application_drafts` and `application_field_values` | Drafts and scheme-specific fields. The existing 75 rows get an empty `scheme_version`, which means "legacy" |

`LIVELIHOOD_PROOF.name_must_match = false` needs a small extension to `check_documents()` (skip the name comparison when the configuration says so). That extension is also deferred to Milestone 5.

## 7. Milestone 2 implementation steps (after approval)

1. Record the approval in `schemes.json` (`approval.status = "APPROVED"`, plus who approved it and when) and change the version from `0.1-proposed` to `1.0`.
2. **New `src/schemes.py`:** Pydantic models that validate the file when it loads. It rejects unknown rule types, sectors that are not in `LivelihoodSector`, duplicate IDs and missing labels. It provides `list_published_schemes()`, `get_scheme(scheme_id)` and `get_scheme_rules(scheme_id)`. A proposal that has not been approved can be shown in the catalogue with a "Proposed demo values" banner, but `eligibility_rules_for()` **refuses** to return rules unless the file is APPROVED. That keeps Milestones 3 and 4 locked.
3. **Engine lookup:** `issue_service`, `citizen_service` and `dashboard_data` call `get_scheme_rules(app.scheme_id)` instead of the global `RULES`, and the snapshot test must pass (section 6).
4. **Citizen pages:** the **Browse Schemes** page replaces "Supported Scheme". It shows cards with the name, short purpose, intended group, configured criteria summaries, document labels, a "Fictional demo" badge and a **View Details** button. **Scheme Details** shows the purpose, group, criteria, documents, demo assumptions and notice. Its "Check Preliminary Eligibility" button is shown as **disabled**, with the text "Available in the next milestone", so it is not a fake control. My Applications shows the scheme **name** instead of the ID (`AP-CLSS` gets its legacy label).
5. **Tests:**
   - The configuration validates, and a broken configuration is rejected.
   - Exactly three published schemes are listed, and `AP-CLSS` is not among them.
   - The cards and details come from the configuration.
   - The eligibility rules are refused while the status is PROPOSED.
   - The AP-CLSS snapshot is unchanged.
   - Streamlit AppTest checks for both pages.
   - All existing tests still pass.
6. Open the app in the browser and check both pages visually, then report the files changed and the test results.

Not part of Milestone 2: eligibility evaluation (Milestone 3), forms and drafts (Milestone 4), uploads (Milestone 5) and any database change.

## 8. Points for your review

1. **Income limits:** A ₹2,00,000, B ₹3,00,000, C ₹2,50,000.
2. **Scheme A:** cultivates land, with at most 5 acres.
3. **Scheme B:** running for at least 6 months.
4. **Sector mapping:** `LIVESTOCK_DAIRY` and `HOME_BASED` are left out of every scheme.
5. **The new document types** `LAND_RECORD`, `BUSINESS_PROOF` and `LIVELIHOOD_PROOF`, and the decision that the name check does not apply to `LIVELIHOOD_PROOF`.
6. **Stages:** the new schemes have no bank stages.
7. **Unapproved proposals:** they can be *displayed* in the catalogue with a "proposed values" banner before approval. Alternatively, the catalogue can stay hidden until approval.
