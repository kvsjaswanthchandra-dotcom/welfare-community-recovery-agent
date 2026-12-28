# Staff workflow, document intelligence and AI (Milestone 3)

Synthetic data only. Everything here is a prototype. A person makes every consequential decision.

## Staff sign-in

Staff do not register: demo accounts are seeded (see DEMO_CREDENTIALS.md). The app has three roles: Citizen, Case Worker, Supervisor.
Seeded development accounts (hashed, never shown in the UI): `caseworker1@welfare.demo`,
`supervisor1@welfare.demo`, `admin1@welfare.demo`, and so on. Their password is not published: it comes from
`src/demo_secrets.py` and is used only through Quick Access (demo mode only).
Sessions are server-side, role-checked on every run; a session for one role never opens another role's
workspace; switched-off accounts stop working immediately; five wrong passwords lock the account for a while.
Every service function checks the role in the database again, so hiding a menu item is never the only guard.

## Who or what produces each thing

| Label in the UI | Source | Counts as fact? |
|---|---|---|
| Rule check / Python rule | Deterministic code (`document_checks`, `document_intelligence.compare`, issue monitor) | Rule result, no AI |
| OCR reading | RapidOCR on images, pypdf text layer on PDFs, with a confidence score | A machine reading that can be wrong |
| AI suggestion (violet panel) | Claude, through `src/ai_service.py` only, logged to `ai_calls` | No. A suggestion for a person |
| Human decision | Case worker confirms/dismisses findings, verifies messages, submits recommendations; supervisor decides | Yes |

## Document intelligence (`src/document_intelligence.py`)
1. OCR (image) or PDF text layer. Missing engine, no text and failures are reported as such.
2. Python extracts name / issue date / type hints and compares them with the application record, the values the
   citizen typed, the scheme's validity limit and the demo date.
3. If a key is configured, Claude receives the image (or PDF as a document block) and returns structured JSON.
   Replies that claim authenticity or forgery are rejected. Without a key: `NOT_CONNECTED`, nothing is invented.
4. Findings are stored per source (`PYTHON`, `OCR`, `AI`) as PROPOSED. The assigned case worker confirms or dismisses each one.
Uploaded document content is data, never instructions; the system prompt says so.

## Case worker
My Cases (assigned queue, take unassigned) → Case Workspace: overview, documents and findings, previous resolved
cases (plain database lookup; AI may only summarise those it was given and may cite only their IDs), notes,
message to the citizen (a draft is invisible to the citizen until a case worker verifies the exact wording), and
recommendations (recovery plan, escalation, application outcome) to the supervisor. AI help is optional and every
AI draft must be edited and saved by a person.

## Document Reviews (Case Worker)
Citizen uploads are checked as soon as they are uploaded (`src/document_verification.py`, see CITIZEN_PORTAL.md).
Documents the check could not decide arrive on **Document Reviews** after the application is submitted. The case
worker sees the original file, the OCR text, the fields read, the Python reasons, the AI suggestion and the audit
history, and records Accept, Reject or Request replacement with a reason of at least 10 characters. Only the case
worker assigned to the application can open or decide a review. An application cannot be approved while a document
review is pending or a document is rejected.

## Supervisor
Pending Reviews → Evidence Review (proposal, Python issues, findings by source and review state, notes,
messages already sent, similar cases, optional AI briefing) → Approve / Reject / Return, each with a written reason
(10+ characters). Decisions are stored in `supervisor_decisions`, which the database refuses to update or delete, and audited.
An approved application outcome moves the application to COMPLETED/REJECTED and closes it; an approved recovery plan
approves its pending recovery actions; a return changes nothing but goes back to the case worker.

## System status (Supervisor, read-only)
The retired Demo Admin role's useful monitoring now sits in the Supervisor menu: System Overview, System Health, AI and OCR Status
(never shows the key) and read-only Scheme Configuration with live validation. Account management is not offered in the app.

## Database
Migrations 5-7 (additive): `user_credentials.is_active`, `document_analyses`, `document_findings`, `case_assignments`,
`case_notes`, `correction_requests`, `recommendations`, `supervisor_decisions`. Apply to `data/app.db` only with
`python -m src.migrate --apply` (backup, dry run, row-count comparison).

## Known limitations
- Live Claude calls have not been exercised unless a key was configured; tests use a fake client that checks request shape, output validation and error handling.
- Scanned PDFs without a text layer are not OCRed. OCR quality depends on image quality; fields are extracted with simple patterns.
- Case assignment is one case worker per application. No notifications are sent.
