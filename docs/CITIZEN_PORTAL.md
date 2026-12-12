# Citizen portal (Stage 2)

All schemes, criteria, districts and people are **fictional demonstration data**. The portal shows
this notice on scheme pages and eligibility results:

> These schemes and eligibility criteria are fictional demonstration assumptions for an internship
> prototype. They are not official government schemes or rules.

## What a citizen can do

| Page (top navigation) | What it does |
|---|---|
| Home | Welcome, profile completion, drafts, applications in progress, things that need attention, recent updates, scheme cards. Real database data only. |
| Explore Schemes | Cards for the three demo schemes, with purpose, intended group, basic eligibility and required documents. "View details" opens a full page. |
| My Profile / Complete My Profile | One profile per account: personal, address, occupation, household and income band. Saved in `citizen_profiles`. No Aadhaar, PAN or bank numbers. |
| Check Eligibility | Python checks each configured criterion (Satisfied / Not satisfied / Unknown) and gives a preliminary outcome. Claude can explain it. |
| New Application | A five-step form: personal, household and income, scheme details, documents, review and submit. Drafts save and resume. |
| My Applications | Drafts and submitted applications. |
| Track Application | Real stage events as a timeline, pending fixes, what was submitted, withdraw. |
| My Messages | Messages a person has approved. |

## Who decides what

* **Python decides eligibility.** Rules come from `data/config/schemes.json` (approved v1.2). A missing
  or "Not sure" answer is *Unknown*; nothing is guessed. A "not satisfied" result does not block
  applying: the citizen sees a warning and a person reviews every application.
* **AI only explains.** `src/ai_service.py` is the single place that calls Claude. It receives the
  Python result and criterion text (no name, contact details or free text), must return JSON that
  passes validation and states the same outcome, and every real call is logged in `ai_calls`
  (task, model, time, status, token usage). A reply that contradicts Python is rejected.
* **No AI key = honest "AI not connected".** Nothing is generated or invented.

## Connecting Claude (optional)

Set the key in the environment **or** in `.streamlit/secrets.toml` (never in code):

```powershell
$env:ANTHROPIC_API_KEY = "sk-ant-..."        # required to enable AI
$env:ANTHROPIC_MODEL   = "claude-opus-5-5"   # optional, this is the default
```

```toml
# .streamlit/secrets.toml  (git-ignored)
ANTHROPIC_API_KEY = "sk-ant-..."
```

## Rules enforced in the backend

* A citizen reaches only their own profile, drafts, applications and files (`AccessDenied` otherwise).
* One open application **or draft** per citizen per scheme (also enforced by database triggers).
  A new one is allowed after CLOSED or WITHDRAWN_BY_APPLICANT. Legacy AP-CLSS records are exempt.
* Submitted details are frozen in `application_details` (the database refuses UPDATE and DELETE).
  Editing the profile later changes nothing that was submitted.
* Withdrawal writes a stage event (`reason_code = APPLICANT_WITHDREW`) and an audit entry.
* Uploads: `.pdf .jpg .jpeg .png`, 5 MB max, content must match the extension, images must decode
  (Pillow), PDFs must parse, be unencrypted and have a page (pypdf). Files are stored under
  `data/uploads/<citizen_id>/<random>.<ext>`; original names are only labels.

## Known limitations (planned for later stages)

* Uploaded files are validated for structure only. **No OCR, no AI document inspection, and no
  authenticity checks.** Names and issue dates are typed by the citizen.
* Case Worker investigation, Supervisor approve/reject/return and Demo Admin workflows are not part
  of this stage, so tracking shows progress only, never an official decision. A withdrawn
  application is not yet treated specially in staff views.
* Signing in lasts for the browser session; refreshing the page signs the citizen out.
* PDFs show their page count, not a rendered preview.
* Live Claude calls were verified with a fake client in tests, not against the real API (no key was
  available while building).
* The environment variables `WELFARE_DB_PATH` and `WELFARE_UPLOAD_DIR` point the app at another
  database or upload folder (used to test the screens on a copy).
