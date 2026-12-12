# Citizen Profile-First Workflow — Revised Design and Implementation Plan

**Status: PROPOSED. Nothing in this document has been implemented.** No code, database, configuration or dataset has been changed.
This is now the required citizen journey. It **supersedes** the citizen parts of the specification's §4–§6 and §16, and it changes the order of Milestones 3 and 4 (section 9).

> Every scheme, criterion and limit is a fictional demo assumption. Sign-in is the existing **demo identity selector**; there are no passwords and no real authentication. Results are **preliminary and not official government eligibility decisions**.

**Rule that replaces the old behaviour:** a citizen gives their basic details **once**, in a profile. Schemes read the profile. A scheme asks only for what the profile cannot answer.

---

## 1. Findings from the current code (why this needs more than a new page)

| Finding | Where | Consequence |
|---|---|---|
| A demo login with no applicant record is rejected (`AccessDenied`) and is hidden from the sign-in list | `citizen_service._applicant_id`, `list_demo_logins` | A "first-time citizen" cannot exist today. Both must change. |
| `applicants` has only name, date of birth, mobile, district, locality, and several are `NOT NULL` | `database.py` | No place for state, occupation, household size, email or livelihood details. |
| Income and sector exist only **on each application** | `applications` | There is no reusable profile value. |
| The form hard-codes its fields and silently updates `applicants` (mobile, district, locality) on submit | `citizen_pages.render_new_application`, `submit_application` | This is exactly the silent overwrite §4 forbids. It must be removed. |
| The only form submits **AP-CLSS** (legacy, unpublished) | same | New applications must start from a published scheme. |
| Eligibility criteria carry an `id` but no link to a profile field; form fields use `prefill_from: "eligibility.*"` | `schemes.json` (v1.1, APPROVED) | Needs a small, approved configuration addition (section 4.3). |
| No eligibility engine, no drafts table, no LLM client | — | All planned already (gap report §3); this plan re-orders them. |
| The specification file named in the docs (`Welfare_Application_Recovery_Agent_Dashboard_Workflow_Specification.md`) is **not in the repository** | — | I could not edit it. This document is written so its sections can be pasted over the old §4–§6 and §16. Please point me to the file if it exists elsewhere. |

---

## 2. Revised citizen workflow

### 2.1 How first-time, incomplete and returning citizens are told apart

The state is **derived from the database on every page load**. It is never a session flag, so it survives a refresh, a restart and a different browser.

| State | Rule (evaluated in Python by `get_profile_status`) | Experience |
|---|---|---|
| `NEW` | The user's `applicant_id` is empty (no applicant record yet) | Welcome screen → **Complete Profile** |
| `INCOMPLETE` | An applicant record exists but there is no complete `citizen_profiles` row. This is every **existing** demo citizen. | Normal dashboard with a "Complete your profile" banner. Setup is pre-filled with what the record already holds, and only the missing details are asked. |
| `COMPLETE` | A `citizen_profiles` row exists and every required field in `profile_fields.json` is valid | Welcome back dashboard |

`NEW` citizens may read **Browse Schemes** (public demo content). **Check Suitability** and **Apply** need a profile, so these are blocked in the *backend* (a `ProfileRequired` error), not only hidden in the menu. `INCOMPLETE` citizens are not blocked, because they already have applications to track. Eligibility asks them only for the missing fields.

### 2.2 Flow

```
Demo sign-in (existing selector)
   │
   ├─ NEW ───────────► Welcome ► Profile setup (3 steps) ► saved ► Dashboard (COMPLETE)
   ├─ INCOMPLETE ────► Dashboard + banner ► Profile setup (prefilled, missing only) ► COMPLETE
   └─ COMPLETE ──────► Welcome back dashboard
                          │
        ┌─────────────────┼───────────────┬───────────────┬──────────────┐
   My Profile       Browse Schemes   Check Suitability   Applications   Track / Fix / Messages
   (view, update)        │                  │            (drafts + sent)     (unchanged)
                         ▼                  ▼
                   Scheme details ► Preliminary check (profile ► Python engine ► explanation)
                                            │ asks ONLY for missing items
                                            ▼
                                   Continue to application
                                            ▼
        Application form (prefilled) ► Save draft ◄► Continue later ► Review ► Submit ► Application ID
```

### 2.3 First-time profile setup (one time)

Three short steps. Required fields are marked **Required**, the others **Optional**. Nothing is saved until the last step (one transaction), so there is no half-created profile.

| Step | Field | Required? | Why we collect it |
|---|---|---|---|
| 1 About you | Full name | Required | Names are matched against documents |
| | Date of birth | Required | The existing record requires it |
| | Mobile number (10 digits) | Required | Contact. The existing record requires it |
| | Email | Optional | Contact only. **Never used to send anything in this demo.** |
| 2 Where you live | State | Required | Location. A single fictional state, "Demo State" |
| | District | Required | A criterion of all three schemes |
| | Locality / village | Optional | Existing optional field |
| 3 Livelihood and household | Occupation / livelihood category | Required | A criterion of all three schemes |
| | Household size | Required | Household detail (configured; no current criterion uses it) |
| | Annual household income (INR) | Required | A criterion of all three schemes |
| | *Only if occupation is Agriculture:* cultivates land (yes / no), land cultivated (acres) | Optional | DEMO-FARM criteria. Asked at check time if left empty. |
| | *Only if Small business or Street vendor:* months the business has run | Optional | DEMO-BIZ criterion |
| | *Only if Self-employed, Artisan or Service worker:* years doing this work | Optional | DEMO-LIVE form field |

**Not collected, and the page says so:** Aadhaar or any government ID number, bank or UPI details, caste, religion, gender, disability, health, exact street address, photographs, passwords. Free-text fields reject long digit runs (the existing `LONG_DIGITS` guard).

**Data-minimisation rule, enforced by a test:** every field in `profile_fields.json` must name the criterion, form field or contact need that uses it. A field nobody uses cannot be added.

### 2.4 Returning citizen

1. The profile is loaded; setup is **not** shown again.
2. The dashboard shows applications, drafts and corrections (section 6).
3. **My Profile** shows the saved profile with *Last updated* and an **Edit profile** form. All fields can be changed. Each change is validated by Python and written to the audit log (field names and time).
4. Changing the **name** can change document-name checks on existing applications, so the edit form says so, and the issue sync is re-run for that citizen's applications (the existing code already does this after contact changes).
5. A profile edit **never alters a submitted application**. Each application keeps the income and sector it was submitted with.

### 2.5 Scheme selection → preliminary suitability check

1. The citizen opens a scheme (Browse Schemes → View details → **Check suitability**), or uses the **Check Suitability** menu item.
2. The page says "Using your saved profile (updated *date*)" with an *Update profile* link. **No basic question is asked.**
3. **Python** (`eligibility.evaluate`) compares each configured criterion with the profile value mapped to it (section 4.3):

   | Per-criterion outcome | Meaning |
   |---|---|
   | `SATISFIED` | The value is present and meets the rule |
   | `NOT_SATISFIED` | The value is present and fails the rule |
   | `MISSING` | No value, or "Not sure" |
   | `NOT_ASSESSED` | The criterion is not configured for this check (shown, never counted as satisfied) |

   **Overall outcome** (precedence is fixed, tested, and shown in the UI wording):

   | Condition | Citizen sees |
   |---|---|
   | any `NOT_SATISFIED` | **Some configured criteria are not satisfied** (missing items are also listed) |
   | else any `MISSING` | **More information is required** |
   | else | **Preliminary criteria appear satisfied** |

4. For `MISSING` criteria, a small form asks **only those questions**. For an item that fills an *empty* profile field, a pre-ticked box offers "Save this to my profile". An answer that would *replace* an existing profile value is never saved to the profile automatically.
5. **Explanation.** The text covers: criteria that appear satisfied, those that do not, what is missing, and what may need verification (taken from the configured document for each criterion, e.g. income → Income proof). It is labelled "Explanation. The result above was calculated by the system."
   - The LLM receives only the **Python result** and the criterion summaries, with no name, date of birth, mobile, email, locality or IDs.
   - A validator rejects any explanation that contradicts the result, or that contains decision words (*eligible, entitled, approved, rejected, guaranteed*). On rejection, or with no LLM or key, a **deterministic template** is shown. The feature therefore works without any API key.
   - The LLM cannot change, soften or override the result. The outcome is stored and displayed before the LLM is called.
6. Each check is stored (`eligibility_checks`) with the profile values used, the scheme version and the per-criterion results.
7. **Continue to application** is available for every outcome. For *Some criteria not satisfied*, it needs an acknowledgement ("This is a preliminary check. I understand that some criteria did not appear satisfied, and I still want to apply"). The prototype never blocks an application, because blocking would be an eligibility decision.

### 2.6 Scheme-specific application form (prefilled, draftable)

| Step | Content | Source |
|---|---|---|
| 1 Applicant details | Name, date of birth, mobile, district, locality | Profile, **read-only** here, with an **Update my profile** link (it saves the draft first, then returns) |
| 2 Household and income | Household size, annual household income | Profile, editable for this application |
| 3 Livelihood | Occupation | Profile, editable for this application |
| 4 Scheme-specific | Only fields the profile does not already answer (e.g. land tenure, main crop; business activity, workers; type of work, work location). Profile-known items such as acres or months in operation are prefilled. | Profile or new |
| 5 Documents | The scheme's required documents, with the existing document-details entry (no file upload until Milestone 5) | Scheme configuration |
| 6 Review | Every value with a source tag: *From profile / Changed for this application / New*. The preliminary result is repeated. Declaration tick. | — |
| 7 Submit | Application ID is created here (and only here) | — |

**Profile-update behaviour (explicit, never silent).**

- **Identity and contact fields** (name, date of birth, mobile, district, locality, email) are changed only through the profile. This removes the current silent overwrite. It also keeps the recovery engine, which reads those fields from `applicants`, consistent.
- **Income, occupation and livelihood details** may differ per application. When a value differs from the profile, the Review step shows
  *"You changed annual household income from ₹1,80,000 (profile) to ₹2,10,000."* and a choice:
  ◉ **Use for this application only** (default) ○ **Also update my profile**.
  Nothing reaches the profile unless the second option is chosen. If it is chosen, an audit row `PROFILE_UPDATED_FROM_APPLICATION` is written.
- **Drafts** store only the *differences from the profile* plus scheme-specific answers, never copies of unchanged profile values. If the profile changes while a draft is open, the draft shows "Your profile changed since you started: *list*" and uses the new values for anything the citizen did not override.

**Drafts.** *Save draft* is available on every step. A citizen has at most one open draft per scheme. Drafts appear on the dashboard and in My Applications as **Draft (not submitted)**. They have no application ID, no stage, and are invisible to staff and to the recovery engine. A draft can be continued or discarded.

---

## 3. Dashboard design

Clean and plain: the existing light theme, metric tiles, bordered cards. No new colours or decorative elements.

**First-time (`NEW`)**
- "Welcome, *name*" and one line: "Set up your profile once. Then you can check schemes and apply without re-typing your details."
- Primary button: **Complete profile** (about 3 minutes, 3 steps).
- "How this portal works": 1 Set up your profile · 2 Browse schemes · 3 Check suitability · 4 Apply and track.
- The disclaimer. Browse Schemes stays available.

**Returning (`COMPLETE`)**
- "Welcome back, *name*" and the profile status: "Profile complete · updated *date*" (*Update*), or "*n* details still missing" for `INCOMPLETE`.
- Tiles: Applications · Drafts · Need correction.
- **Browse Schemes** button.
- **Saved drafts**: scheme, last saved, *Continue* / *Discard*.
- **Existing applications**: ID, scheme name, stage, *Track*.
- **Needing correction**: applications with an open fix for the citizen (the existing `open_fixes`), linking to the Fix Checklist.
- **Recent updates**: the existing latest-updates feed.

**Citizen menu:** My Dashboard · My Profile · Browse Schemes · Check Suitability · My Applications (includes drafts) · Track Application · Fix Checklist · My Messages.
Removed: *New Application*, since applications now start from a scheme. Existing AP-CLSS applications remain visible and trackable.

---

## 4. Data model changes

All changes are **additive**. No existing column, constraint or row changes. `create_tables` is already idempotent, and a timestamped copy of `data/app.db` is taken before any migration.

### 4.1 New tables

```sql
-- One row per citizen. Name, date of birth, mobile, district and locality stay in
-- `applicants`, which is the single source for them (no duplicated copy).
CREATE TABLE IF NOT EXISTS citizen_profiles (
    applicant_id            TEXT PRIMARY KEY REFERENCES applicants(applicant_id),
    email                   TEXT,
    state                   TEXT NOT NULL,
    livelihood_sector       TEXT NOT NULL CHECK (livelihood_sector IN (<the 8 sectors>)),
    household_size          INTEGER NOT NULL CHECK (household_size BETWEEN 1 AND 30),
    annual_household_income REAL NOT NULL CHECK (annual_household_income >= 0),
    cultivates_land         INTEGER CHECK (cultivates_land IN (0, 1)),   -- NULL = not answered
    landholding_acres       REAL CHECK (landholding_acres >= 0),
    months_in_operation     INTEGER CHECK (months_in_operation >= 0),
    years_in_activity       INTEGER CHECK (years_in_activity >= 0),
    config_version          TEXT NOT NULL,
    created_at              TEXT NOT NULL,
    updated_at              TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS eligibility_checks (
    check_id            INTEGER PRIMARY KEY,
    applicant_id        TEXT NOT NULL REFERENCES applicants(applicant_id),
    scheme_id           TEXT NOT NULL,
    scheme_version      TEXT NOT NULL,
    profile_updated_at  TEXT NOT NULL,   -- which profile state was used
    inputs_json         TEXT NOT NULL,   -- value used per criterion, and where it came from
    results_json        TEXT NOT NULL,   -- per-criterion outcome
    overall_result      TEXT NOT NULL CHECK (overall_result IN
        ('CRITERIA_APPEAR_SATISFIED', 'SOME_NOT_SATISFIED', 'MORE_INFORMATION_REQUIRED')),
    created_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS application_drafts (
    draft_id        TEXT PRIMARY KEY,            -- DRF001 … never an APP id
    applicant_id    TEXT NOT NULL REFERENCES applicants(applicant_id),
    scheme_id       TEXT NOT NULL,
    scheme_version  TEXT NOT NULL,
    eligibility_check_id INTEGER REFERENCES eligibility_checks(check_id),
    step_reached    TEXT NOT NULL,
    overrides_json  TEXT NOT NULL,   -- only values that differ from the profile
    answers_json    TEXT NOT NULL,   -- scheme-specific answers and document details
    status          TEXT NOT NULL CHECK (status IN ('IN_PROGRESS', 'SUBMITTED', 'DISCARDED')),
    application_id  TEXT REFERENCES applications(application_id),
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_draft ON application_drafts(applicant_id, scheme_id)
    WHERE status = 'IN_PROGRESS';

-- Scheme-specific answers of a submitted application (already planned for Milestone 4).
CREATE TABLE IF NOT EXISTS application_field_values (
    application_id TEXT NOT NULL REFERENCES applications(application_id),
    field_key      TEXT NOT NULL,
    value          TEXT,
    source         TEXT NOT NULL CHECK (source IN ('PROFILE', 'CHANGED', 'NEW')),
    PRIMARY KEY (application_id, field_key)
);
```

### 4.2 Added columns and one planned rebuild

| Change | Detail | Existing rows |
|---|---|---|
| `applications.scheme_version` (nullable) | Already planned (gap report) | The 75 stay empty, meaning "legacy" |
| `applications.eligibility_check_id` (nullable) | Links the application to the preliminary result that was shown | Empty |
| `llm_calls` rebuild (**0 rows**, low risk) | `application_id` becomes nullable, a nullable `eligibility_check_id` is added, and the purpose `ELIGIBILITY_EXPLANATION` is allowed | Nothing to migrate |
| **No change** to `users`, `applicants`, `documents`, `issues`, `stage_events` | `users.applicant_id` is already nullable and unique, so a NEW demo user is simply a `CITIZEN` row with an empty `applicant_id` | — |

Profile creation, in one transaction: insert `applicants` (next free `CITnnn`, the same pattern as `_next_application_id`) → insert `citizen_profiles` → set `users.applicant_id` → audit row `PROFILE_CREATED`.
Audit events added: `PROFILE_CREATED`, `PROFILE_UPDATED` (names of fields changed), `PROFILE_UPDATED_FROM_APPLICATION`, `ELIGIBILITY_CHECKED`, `DRAFT_SAVED`, `DRAFT_DISCARDED`. No new audit table is needed.

### 4.3 Configuration changes (need your re-approval, because `schemes.json` is APPROVED at v1.1)

**No criterion value, limit, document or stage changes.** Only linking metadata is added, then the version moves to 1.2 and the approval is re-recorded.

| File | Change |
|---|---|
| New `data/config/profile_fields.json` | The profile fields in 2.3: key, label, required, type, choices, `applies_when` (sector), storage column, and `used_by` (the justification the minimisation test checks). Also a single "Demo State" and the existing five districts. |
| `schemes.json` → each eligibility criterion | `profile_field` (which profile field answers it) and `verified_by_document` (which listed document would verify it). E.g. `annual_household_income → profile.annual_household_income, INCOME_CERTIFICATE`. |
| `schemes.json` → form fields | `prefill_from` changes from `eligibility.*` to `profile.*`. |
| `schemes.json` → `sector` form field | The sector choice stops being limited to the scheme's own sectors (it is prefilled from the profile). A not-satisfied sector is a *result*, not a form error. |

`src/schemes.py` load-time validation gains: every `profile_field` and every `prefill_from` must resolve to a real profile field.

### 4.4 Code added or changed

| File | Change |
|---|---|
| `src/profile_service.py` (new) | `get_profile_status`, `get_profile`, `create_profile`, `update_profile`, validation, audit. All start from `user_id`, with the same access pattern as `citizen_service`. |
| `src/eligibility.py` (new) | Pure functions `evaluate(scheme, values) → results, overall`, with no database or LLM. |
| `src/eligibility_explainer.py` (new) | Builds the personal-data-free context, the template, the optional LLM call and the output validator. |
| `src/application_service.py` (new) | Drafts, prefill resolution, review diff, submit. Replaces the form half of `citizen_service`. |
| `src/citizen_service.py` | `_applicant_id` split into "must have a profile" (raises `ProfileRequired`) and "may be new". `list_demo_logins` lists all citizens. `get_dashboard` gains profile status, drafts and corrections. **Silent contact overwrite in `submit_application` removed.** |
| `src/citizen_pages.py` | New pages: Welcome, Profile setup, My Profile, Check Suitability, application form. The old "New Application" is removed. The dashboard is reworked. |
| `src/database.py` | The new tables, columns and a guarded `migrate()`. |
| `src/schemes.py`, `data/config/*` | Section 4.3. |

---

## 5. Synthetic dataset plan

**Preserved exactly.** The six existing files in `data/synthetic/` (75 applicants, 75 applications, 9 users, the `AP-CLSS` data, `cases.json` and the rest) are **not edited**. A test compares their hashes before and after, and the AP-CLSS issue snapshot test must still pass.
New data goes in a separate file, `data/synthetic/demo_citizens.json`, which is generated deterministically by `generate_data.py` and loaded by `seed.py` after the base data. Seed verification reports the legacy counts (75 / 75 / 9) and the scenario counts separately. IDs do not collide: applicants `CIT101+`, applications `APP101+`, users `201+`.

| # | Persona | State | Scenario it proves |
|---|---|---|---|
| F1 | Farmer, no record | `NEW` | Full setup, then DEMO-FARM check → *criteria appear satisfied* |
| F2 | Street vendor, no record | `NEW` | Setup, skipping optional "months in operation" → check asks **only that one question** |
| F3 | Artisan, no record | `NEW` | Setup, then check → *some not satisfied* (income over the limit) |
| R1 | Farmer, profile complete, no applications | `COMPLETE` | Returning with nothing yet; "Browse Schemes" call to action |
| R2 | Small-business owner, profile complete, **one submitted DEMO-BIZ application** at DOC_VERIFICATION with an open document fix | `COMPLETE` | Existing application + **Needs correction** |
| R3 | Self-employed, profile complete, **submitted DEMO-LIVE application + saved DEMO-BIZ draft** | `COMPLETE` | **Profile reused across schemes:** one profile feeds two schemes; the draft is prefilled; the check on a second scheme shows *some not satisfied* (sector) with no re-entry |
| R4 | Street vendor, profile complete, **a DEMO-BIZ draft saved before a profile income change** | `COMPLETE` | Stale-draft notice; override and "also update profile" paths |
| L1 | Existing citizen **CIT001** (AP-CLSS application), profile **complete** | `COMPLETE` | Legacy applications preserved next to a profile |
| L2 | Existing citizen **CIT002**, **no profile row** | `INCOMPLETE` | Banner; setup prefilled from the existing record; only missing items asked |
| — | CIT003–CIT005 left exactly as they are | `INCOMPLETE` | Control group |

Profile reuse is also tested end to end: **one profile, three checks (FARM, BIZ, LIVE), zero repeated questions**; and an income edit changes the next prefill but **not** the income stored on an already submitted application.
Re-running `python -m src.seed` resets every scenario, so a demo can always be repeated.

---

## 6. Implementation plan (nothing starts until you approve)

Milestone 3 is **split** so that each step is shippable and testable. Milestones 5–9 are unchanged.

| Step | Scope | Main tests | Done when |
|---|---|---|---|
| **3A Profile** | Tables and `migrate()`, `profile_fields.json`, `profile_service`, states, Welcome, Setup, My Profile, new dashboard, backend `ProfileRequired`, scenario data F/R/L | Status derivation (NEW / INCOMPLETE / COMPLETE); all validation errors; setup is atomic; a second login never shows setup; update is audited; a name change re-syncs issues; citizen A cannot read or edit citizen B; every field has a `used_by`; seed hashes and AP-CLSS snapshot unchanged; AppTest for each state | First-time → setup → returning works in the browser, with 75 legacy applications intact |
| **3B Eligibility** | `schemes.json` v1.2 (4.3, with your re-approval), `eligibility.py`, `eligibility_checks`, Check Suitability page, **template** explanation | Each rule type × each outcome; precedence; "Not sure" = missing; blank = missing; unconfigured = not assessed; a profile value is never re-asked; save-to-profile fills empty fields only; identical profile gives an identical result | All three schemes give the right result for every F/R/L persona |
| **3C Explanation** | LLM wrapper, context without personal data, validator, `llm_calls` rebuild, fallback | Context contains no name, date of birth, mobile or email; the LLM cannot flip a result; decision words are rejected; failure falls back to the template; each call is logged | A deliberately wrong LLM answer is caught and replaced. Needs your provider choice (D4/D5 in the gap report). 3B works without it. |
| **4 Application** | `application_service`, drafts, prefill, 7-step form, review diff, profile-update choice, scheme fields in `application_field_values`, recovery engine on new schemes | Prefill from profile; only-missing scheme fields; draft save, resume and discard; one open draft per scheme; stale-draft notice; override stays application-only; "also update profile" is audited; mobile and district edits are not possible in the form; the application ID is created only on submit; documents checks run | A citizen goes from profile to submitted application with no repeated basic details |

After each step: all existing tests pass, a browser check, and a short report of files changed, tests and anything not done.

**Existing documents to update when this is approved** (not yet touched): `PROJECT_STARTER_GUIDE.md` (the boundaries "no eligibility decisions" and "does not recommend schemes" need rewording to "preliminary criteria check; no decisions", and the folder map and features table change), `ER_DIAGRAM.md` and the diagram (4 new tables), `SYNTHETIC_DATASET.md` (section 5 here), `MILESTONE_2_PLAN.md` (a pointer that prefill is now from the profile), `IMPLEMENTATION_GAP_REPORT.md` (re-ordered milestones), and the main specification once located.

---

## 7. Risks

| Risk | Mitigation |
|---|---|
| Profile values are self-declared and can be stale | Every result says "based on what you told us". The documents verify later. The profile shows *updated on*. Income staleness is visible. |
| A name edit changes document-name findings on old applications | A warning on the edit form, and the issue sync is re-run. |
| Changing `schemes.json` after approval | Metadata only, no values changed, version bump with re-recorded approval. |
| Real personal data entered into a demo | Fictional-data banner on the setup page, no ID or bank fields, a long-digits guard, an optional email never used. |
| `INCOMPLETE` legacy citizens could be confused | Prefilled setup, no blocking, banner wording "Add a few details to your profile". |

## 8. Decisions I need from you

| # | Question | My recommendation |
|---|---|---|
| P1 | Must a `NEW` citizen finish the profile before browsing schemes? | No. Browsing is public. Check Suitability and Apply need the profile. |
| P2 | May a citizen continue to an application when some criteria are **not satisfied**? | Yes, with an acknowledgement (blocking would be an eligibility decision). |
| P3 | Identity and contact fields (name, mobile, district…) editable only through the profile, not inside the form? | Yes (section 2.6). |
| P4 | Pre-ticked "save to my profile" only when answering an **empty** profile field? | Yes. A value that replaces an existing one never defaults to the profile. |
| P5 | Fictional single state "Demo State" and the five demo districts? | Yes. No real state or district names. |
| P6 | Overall precedence: *not satisfied* before *more information required*? | Yes (section 2.5). |
| P7 | Approve a metadata-only `schemes.json` v1.2 (section 4.3)? | Yes. No limit or criterion value changes. |
| P8 | Ship 3B with template explanations, and add the LLM in 3C once a provider is chosen? | Yes. |
| P9 | Where is the main specification file? | Please share the path, or paste §4–§6 and §16. |
