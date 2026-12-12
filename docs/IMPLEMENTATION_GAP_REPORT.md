# Implementation Gap Report

**Compared against:** `Welfare_Application_Recovery_Agent_Dashboard_Workflow_Specification.md` (sections 1–20)
**Repository state:** branch `project-foundation`, last commit `a23b8f8`, plus uncommitted work (dashboards, seed, synthetic data)
**Date of inspection:** 2026-12-10
**Nothing was changed during this inspection.** The database was opened read-only. No files were deleted, and neither the database nor the synthetic dataset was modified.

Status key: ✅ implemented · 🟡 partly implemented · ❌ not implemented · ⚠️ conflicts with the specification

---

## 1. What exists today

| Area | Files | Evidence |
|---|---|---|
| Database (9 tables, append-only triggers) | `src/database.py` | `applicants`, `users`, `applications`, `documents`, `stage_events`, `issues`, `recovery_actions`, `llm_calls`, `audit_log` |
| Recovery engine | `src/validation.py`, `src/document_checks.py`, `src/monitor.py`, `src/issue_service.py` | Field checks, document checks (missing / wrong type / expired / name mismatch), overdue and unexplained-delay detection, issue sync, auto-created recovery actions |
| Configuration | `data/processed/scheme_rules.json`, `data/config/issue_catalog.json`, `delay_reasons.json`, `demo_settings.json` | **One** scheme (`AP-CLSS`), 8 stages, 3 document types, 13 issue codes, demo date 2026-12-08 |
| Synthetic data | `data/synthetic/*.json`, `src/generate_data.py`, `src/seed.py` | Seed is additive by default; `--reset` makes a backup first |
| Streamlit app (one app, four roles) | `app.py`, `src/ui.py`, `src/citizen_pages.py`, `src/dashboard_pages.py`, `src/staff_pages.py` | Demo role and user selector. The role is re-checked against the `users` table |
| Backend services | `src/citizen_service.py`, `src/dashboard_data.py`, `src/staff_service.py` | Citizen access scoped to the user's own applicant record; supervisor/admin functions call `require_role` |
| Tests | `tests/` (6 files, 78 test functions) | **146 passed** in 16 s, including Streamlit AppTest UI tests |

**Live database (`data/app.db`, read-only count):**

| Table | Rows | Table | Rows |
|---|---|---|---|
| applicants | 75 | issues | 115 (98 open, 17 resolved) |
| users | 9 (5 citizens, 2 case workers, 1 supervisor, 1 admin) | recovery_actions | 97 (83 pending, 14 approved, 0 with an approved message) |
| applications | 75 (all `AP-CLSS`) | llm_calls | 0 |
| documents | 230 (186 verified, 36 received, 8 replaced) | audit_log | 0 |
| stage_events | 303 | | |

A backup already exists at `data/app.backup.db` (Dec 8).

---

## 2. Section-by-section comparison

### §2 Scope and preservation
| Requirement | Status | Notes |
|---|---|---|
| Preserve the 75 synthetic applications | ✅ | 75 present; seed never resets on startup |
| No reset without approval | ✅ | Only `python -m src.seed --reset` resets, and it backs up first. It is not exposed in the UI |
| No duplicate services/models | ✅ so far | The new work must extend `citizen_service`, `issue_service` and so on, not add parallel copies |

### §3 Roles and navigation
| Requirement | Status | Notes |
|---|---|---|
| One Streamlit app, four roles | ✅ | `app.py` |
| Role enforced in backend | 🟡 | Citizen ✅ and Supervisor/Admin ✅ in services. **Case worker functions in `dashboard_data.py` take no `user_id` and do no role check.** Only `app.py` checks |
| Demo selector labelled "not real authentication" | 🟡 | Sidebar says "Signed in as (demo)"; the no-password note appears only on the Demo Users page and in the code. It needs a visible label in the sidebar |
| **Citizen** nav (8 items) | 🟡 | Has My Dashboard, My Applications, New Application, Track, Fix Checklist, My Messages. "Supported Scheme" (one scheme) stands in for **Browse Schemes**. No **Continue Draft**. No Profile (optional) |
| **Case Worker** nav (8 items) | 🟡 | Has Overview, Application Queue, Case Details, Recovery Actions. Missing **Document Review**, **Issues and Investigations**, **Citizen Corrections / Reverification** and Messages / Drafts (optional) |
| Case worker sees **assigned** applications only | ❌ | No application-level assignment exists. Only `recovery_actions.assigned_to_user_id` (35 of 97 set). Case workers currently see all 75 |
| **Supervisor** nav (7 items) | 🟡 | Has Overview, All Applications, Overdue / Escalated, Workload, Audit Logs. Missing **Pending Reviews** and **Recovery Recommendations** |
| **Demo Admin** nav (7 items) | 🟡 | Has System Overview, Demo Clock, Dataset, Demo Users, System Health. Missing **Audit Logs** and Scheme Configuration (optional, "if implemented") |

### §4 Scheme catalogue — Milestone 2
| Requirement | Status | Notes |
|---|---|---|
| Three fictional schemes (A Farmer, B Small Business, C Livelihood) | ❌ | Only `AP-CLSS` exists, with stages and documents but **no** purpose, audience, eligibility criteria, form fields or name |
| Scheme cards (name, purpose, group, criteria, documents, demo label, View Details) | ❌ | "Supported Scheme" page shows stages and document validity for one scheme |
| Scheme detail page with "Check Preliminary Eligibility" | ❌ | |
| Criteria/documents read from configuration, not page code | 🟡 | Documents and stage limits already come from JSON ✅. Criteria do not exist yet |
| Scheme-specific document lists | ❌ | One global `required_documents` list |
| ⚠️ **Single global `RULES`** | ⚠️ | `issue_service.py`, `citizen_service.py` and `generate_data.py` load one scheme at import time. `detect()` must look up the rules by the application's `scheme_id`; otherwise apps from schemes A/B/C would be checked against `AP-CLSS` rules |

### §5 Preliminary eligibility — Milestone 3
| Requirement | Status |
|---|---|
| Configured questions per scheme, Python evaluation, 3 result states (satisfied / not satisfied / more information needed) | ❌ |
| "Cannot be assessed" when a criterion is not configured | ❌ |
| Record the configuration version used | ❌ (no versions in the configuration) |
| LLM explains but does not change the result | ❌ (no LLM yet) |

### §6 Application form — Milestone 4
| Requirement | Status | Notes |
|---|---|---|
| Structured multi-stage form (8 stages) | 🟡 | One `st.form` with 3 sections. No separate household, scheme-specific or review stages |
| Fields generated from scheme configuration | ❌ | Fields are hard-coded in `citizen_pages.py` |
| Required fields marked; Python validation | 🟡 | `validate_submission()` validates types and ranges ✅. Required fields are not visually marked |
| Values preserved on validation failure | ✅ | `st.form` keeps them |
| **Save draft / continue later** | ❌ | `applications.application_status` CHECK has no `DRAFT`, and `livelihood_sector` / `annual_household_income` are NOT NULL |
| Review before submit | 🟡 | There is a `preview_checks()` helper, but no review page |
| Confirmation with application ID | ✅ | |
| Submission time and stage event recorded | ✅ | `STAGE_ENTERED SUBMITTED` and an audit row are written in one transaction |
| No silent overwrite of a submitted application | ✅ | Each submit creates a new ID. Note: contact details typed in the form overwrite the applicant record. They are audited only as "application submitted" |
| No Aadhaar / bank / password fields | ✅ | `LONG_DIGITS` rejects long numbers |

### §7 Document upload and Document Intelligence — Milestone 5
| Requirement | Status | Notes |
|---|---|---|
| Real file upload and controlled storage | ❌ | Citizens type document **details** (type, name, issue date). No file is stored. There is no `st.file_uploader` |
| Python file checks (extension, MIME, size, empty/corrupt, parser opens, duplicate) | ❌ | |
| PDF/image preprocessing, OCR/text extraction | ❌ | Only Pillow is installed (as a Streamlit dependency). No PDF or OCR library |
| Vision LLM inspection with validated structured output | ❌ | No provider SDK installed. `llm_calls.purpose` CHECK allows only CASE_SUMMARY, FOLLOW_UP_DRAFT and CITIZEN_WORDING |
| Deterministic name/date comparison | ✅ (reusable) | `document_checks.py` already compares names and expiry. It needs the *extracted* values as input |
| "Unable to verify — human review required" | ❌ | |
| 9 document states | ❌ | `documents.status` CHECK allows RECEIVED, VERIFIED, REJECTED, REPLACED |
| Version history of replacements | 🟡 | Replacement is a new row and the old one becomes `REPLACED` ✅. There is no link to which document it replaced |
| ⚠️ Earlier project boundary said "no OCR" | ⚠️ | §7.2 and §14 now include OCR "where needed". **Needs your confirmation** of whether OCR is in scope, or vision-LLM extraction only |

### §8 Tracking and citizen correction — Milestone 6
| Requirement | Status | Notes |
|---|---|---|
| My Applications (own only) | 🟡 | ✅ own-only, ID, date, stage, status, to-fix count. Shows `scheme_id` instead of scheme **name**. There are no drafts to tell apart yet |
| Track Application from recorded events | ✅ | Stage history comes from `stage_events`; nothing is invented |
| Fix Checklist (item, issue, correction, status) | 🟡 | ✅ shown. ❌ **no edit-field or upload-replacement action** |
| ⚠️ Citizen sees internal evidence text | ⚠️ | `_issue_view()` shows the engine's `evidence` string (for example "...is 412 days old. The demo validity is 180 days") for fixable codes. §7.3 asks for plain-language citizen text |
| Correction / resubmission loop | ❌ | |
| ⚠️ **Issue resolves only after verification** | ⚠️ | `sync_issues()` sets an issue to `RESOLVED` automatically as soon as the check stops finding it. §8 step 8 and §12 step 27 require `AWAITING_VERIFICATION` until a case worker verifies. **This is a change to the existing engine** |
| Citizens cannot resolve their own issues | ✅ | No citizen write path touches `issues` |
| My Messages — approved only, useful empty state | ✅ | 0 approved messages, so it currently shows the empty state |

### §9 Case Worker — Milestone 7
| Requirement | Status | Notes |
|---|---|---|
| Overview with real metrics | 🟡 | Real counts ✅. Not scoped to *assigned*. "Awaiting citizen correction" and "document issues" are not counted separately |
| Queue filters | 🟡 | Stage, priority, issue status, search ✅. Its "use case" filter reads the dataset **answer key** (`cases.json`), not a database field. No assigned-worker or waiting-for-citizen filter |
| Application Details | 🟡 | Application, documents, events, issues, actions ✅. Missing: scheme version, submitted form values, file preview, AI findings, similar cases |
| Historical case assistance | ❌ | Data exists (17 resolved issues) but no retrieval |
| Record investigation findings | ❌ | No table or UI |
| Recovery recommendations (issue, evidence, action, owner, citizen text, reason, approval status) | 🟡 | The engine auto-creates `PENDING` actions with type and description. The page is **read-only** ("Approving and rejecting will be added in the next milestone"). No case worker review, edit or submit |
| Verify corrections | ❌ | |
| AI drafts | ❌ | |

### §10 Supervisor — Milestone 8
| Requirement | Status | Notes |
|---|---|---|
| Overview with real values | 🟡 | Mostly ✅. "Pending supervisor reviews" cannot be counted, because no review workflow exists |
| Review queue, approve / reject with reason / return | ❌ | |
| Escalation records | ❌ | No table. The page correctly says "no escalation record yet, so P1 is shown as the closest signal" ✅, but the page title is still "Overdue / **Escalated** Cases" |
| Workload by case worker | ✅ | Based on action assignment |
| Audit logs | ✅ page / ⚠️ empty | `audit_log` has 0 rows (seed does not write audit rows) |

### §11 Demo Admin — Milestone 9
| Requirement | Status |
|---|---|
| System Overview, Demo Clock (read-only), dataset checks (non-destructive), demo users (read-only), health | ✅ |
| Audit Logs page | ❌ |
| Scheme Configuration | ❌ (optional) |
| No controls that do not work | ✅ |

### §13 AI/LLM
| Requirement | Status |
|---|---|
| One vision-capable LLM, structured output, validation, fallback, call logging | ❌. The `llm_calls` table exists, `.env.example` has the variable names, but there is no client code |

### §14 Architecture
✅ Streamlit, Python, SQLite, JSON configuration, Pytest + AppTest, Git. ❌ controlled file storage, document-processing libraries, LLM service.

### §15 UI
🟡 Shared sidebar, `ui.py` helpers, badges and consistent theme ✅. Citizen pages lack steps, required markers and a visual stage timeline.

---

## 3. Schema gaps (§16) — nothing applied yet

SQLite can **add** tables and columns safely (`ALTER TABLE ... ADD COLUMN`). **Changing a CHECK or NOT NULL constraint means rebuilding the table**, which is riskier with the foreign keys and the append-only triggers. The proposals below prefer additive changes.

| Conceptual area (§16) | Exists? | Proposed change | Kind | Needed in milestone |
|---|---|---|---|---|
| Schemes and versions | JSON, 1 scheme, no version | New `data/config/schemes.json` with 3 schemes + `version` (keep `scheme_rules.json` for `AP-CLSS`, see decision D1) | Config | 2 |
| Eligibility checks/answers/results | ❌ | New table `eligibility_checks` (user, scheme, scheme_version, answers JSON, result, per-criterion outcome, time) | Add table | 3 |
| Drafts | ❌ | New table `application_drafts` (user, scheme, version, form JSON, stage reached, timestamps). On submit, create the normal `applications` row. **Avoids rebuilding `applications`** | Add table | 4 |
| Application field values | ❌ | New table `application_field_values` (application, field key, value) for scheme-specific fields | Add table | 4 |
| Scheme version on application | ❌ | `applications.scheme_version` column (empty for the existing 75) | Add column | 4 |
| Uploaded files | ❌ | Columns on `documents`: `stored_path`, `original_filename` (display only), `mime_type`, `size_bytes`, `sha256`, `replaces_document_id` | Add columns | 5 |
| ⚠️ `documents.name_on_document` and `actual_type` are NOT NULL | ⚠️ | An uploaded file has no name until extraction. This needs **either** a table rebuild (with backup) **or** a separate `document_files` table | **Decision D3** | 5 |
| Document inspection results / 9 states | ❌ | New table `document_inspections` (document, method, status, findings JSON, uncertainty, llm_call_id). Pipeline states live here, so the `documents.status` CHECK does not change | Add table | 5 |
| LLM purposes | ⚠️ CHECK limits to 3 purposes; `application_id` NOT NULL | Document inspection and eligibility explanation need new purposes; an eligibility explanation happens before an application exists. Needs a rebuild of `llm_calls` (0 rows, so it is low risk) | Rebuild (empty table) | 3 / 5 |
| Case assignment | ❌ | `applications.assigned_user_id` column, or an `assignments` table | Add column/table | 7 |
| Recommendations | 🟡 `recovery_actions` | Add columns: `recommended_by_user_id`, `evidence`, `reason`, `citizen_draft`, `requires_supervisor`, `review_state` (DRAFT / SUBMITTED / RETURNED…). `approval_status` CHECK has no RETURNED, so keep it and add `review_state` | Add columns | 7 |
| Investigation notes | ❌ | New table `investigation_notes` | Add table | 7 |
| Supervisor decisions | ❌ | New table `review_decisions` (action, actor, decision, reason, time) + audit row | Add table | 8 |
| Escalations | ❌ | New table `escalations` (application/issue, rule or actor, reason, time, status) | Add table | 8 |
| Citizen messages | 🟡 | Keep `recovery_actions.approved_message` (already the only source of My Messages) | None | 7 |
| Audit events | ✅ table, 0 rows | Write audit rows from every new consequential action | None | all |

The **existing 75 applications stay valid**: every proposed column is optional, and new tables start empty. A backup of `data/app.db` is taken before every migration.

---

## 4. How the existing recovery services will be reused

| Existing piece | Reused for | Change needed |
|---|---|---|
| `document_checks.check_documents()` | Missing / wrong type / expiry / name mismatch after extraction | Take the scheme's own document list (not the global one) |
| `validation.validate_application()` | Field checks on submission | Same — per-scheme rules |
| `monitor.check_delay()` | Overdue detection for all schemes | Per-scheme stage limits |
| `issue_service.detect()` / `sync_issues()` | Issue creation for new applications | ① load rules by `scheme_id`; ② **⚠️ do not auto-resolve citizen-fixable issues; set `AWAITING_VERIFICATION` until a case worker verifies** (§8) |
| `issue_catalog.json` | Priority, owner, next action | Possibly new codes for AI document flags (e.g. `DOC_UNREADABLE`, `DOC_UNVERIFIED`) — to be proposed in Milestone 5 |
| `citizen_service` access pattern (`_applicant_id` → `_own_application`) | All new citizen operations (eligibility, drafts, uploads, corrections) | Extend the same file |
| `staff_service.require_role()` | Case worker functions too | Add `user_id` + role check to the case worker data functions |
| `submit_application()` transaction | Draft → submit | Read fields from the scheme configuration |

---

## 5. Decisions needed before Milestone 2

| # | Question | Why it matters | Suggested answer |
|---|---|---|---|
| **D1** | What happens to the existing `AP-CLSS` scheme and its 75 applications? | The specification says the catalogue has three schemes, but all existing data uses `AP-CLSS`. Re-labelling the 75 applications would modify the synthetic dataset, which is not allowed | Keep `AP-CLSS` as an existing, **unpublished** scheme configuration, so the 75 applications keep working with their current rules, and add Schemes A, B and C as the published catalogue |
| **D2** | Who supplies the demo criteria values (income ceilings, land condition, districts, documents per scheme)? | §4 says "do not invent fixed income limits… in page code". The values must exist in configuration, and they are fictional | I propose clearly labelled **demo assumptions** in JSON for you to approve before they are used |
| D3 | For uploaded files: rebuild `documents` (with backup) or add a separate `document_files` table? | NOT NULL `name_on_document` / `actual_type` | Decide at Milestone 5 |
| D4 | Is OCR in scope, or vision-LLM extraction only? | Earlier boundary said "no OCR"; the spec allows it | Decide at Milestone 5 |
| D5 | Which vision LLM provider? | §13: one vision-capable model | Decide at Milestone 5 |

---

## 6. Milestone 2 plan (for approval — not started)

Scope: scheme catalogue and configuration only (§4, §18 Milestone 2).

1. Add `data/config/schemes.json`: three fictional schemes, each with `scheme_id`, `version`, `name`, `purpose`, `intended_group`, `demo_notice`, `published: true`, `eligibility_criteria` (definitions only; evaluation comes in Milestone 3), `required_documents` and `stages`. Values marked as demo assumptions (D2).
2. Add a small scheme-loading module (one place that reads and validates scheme configuration with Pydantic). `AP-CLSS` stays readable from `scheme_rules.json` (D1).
3. Replace the citizen "Supported Scheme" page with **Browse Schemes** (cards) and a **Scheme Details** view showing purpose, group, configured criteria, documents, demo notice and a "Check Preliminary Eligibility" button. The button will lead to a clearly labelled "available in the next milestone" state, **not** a fake form.
4. Tests: configuration validation (missing fields are rejected), three published schemes are listed, `AP-CLSS` is not shown in the catalogue, cards and details read from configuration, and an AppTest that the page renders. All 146 existing tests must still pass.
5. No database changes in Milestone 2.

Afterwards I will report what was implemented, the files changed, the test results and how to open the feature.
