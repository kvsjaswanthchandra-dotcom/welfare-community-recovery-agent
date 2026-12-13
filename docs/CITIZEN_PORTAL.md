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

## Document check on upload (New Application, Step 4)

Each required document lists the kinds the scheme accepts (`accepted_documents` in
`data/config/schemes.json`). For the farmer scheme these are a land record extract, Record of
Rights, Pattadar Passbook or Adangal / Pahani, and a lease agreement only when the applicant
declared leased land. Straight after a file is uploaded, `src/document_verification.py`:

1. checks the file type, size and that it opens (a refused file is not stored);
2. reads the text (PDF text layer, or OCR for scanned PDFs and images);
3. recognises the kind of document and reads the name, survey number, land extent and date;
4. compares them with the application (Python rules), and optionally asks the AI to explain.

There are three outcomes:

| Outcome | Citizen sees | Progress |
|---|---|---|
| Checks passed | Green card with the details read | Can continue |
| Document problem (wrong document, name or acreage mismatch, missing extent, unreadable, too old, unsupported file) | Red card with the exact problem | Continue and submit are blocked until the file is replaced; the draft is kept |
| Uncertain (partial name, unknown kind, low OCR confidence, scan failure) | Amber "manual verification required" card | Can continue and submit; the document goes to the case worker's **Document Reviews** page |

The AI can only move a passed document to manual review. It can never clear a problem or approve
anything. A case worker inspects the original, the OCR text and the history, and accepts, rejects or
asks for a replacement with a reason (at least 10 characters). Every step is in `audit_log`. An
application cannot be approved while a document review is pending or a document is rejected. The
citizen sees each document's status and the case worker's explanation on Track Application.
Automated checks are preliminary. They do not prove a document is genuine and do not query any
government record.

The name and issue date read from a file fill the boxes below it. A value the citizen typed is
never overwritten; a value that came from an earlier file's scan is refreshed when the file is replaced.

### Sample documents (demonstration)

Under each requirement, **"No file at hand? Use a sample document"** offers fictional PDFs made for
that citizen's own application (`src/demo_documents.py`): a correct document, the wrong kind (an
electricity bill), someone else's name, an unreadable blank page and, for land evidence, a different
acreage and initials only. Each choice shows the outcome it should give. The sample is uploaded and
checked exactly like a real file: nothing is skipped or decided in advance. Every sample says
"SYNTHETIC SAMPLE". Turn the option off with `"sample_documents": false` in
`data/config/demo_settings.json`.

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

* Uploaded files are validated for structure. Images and scanned PDF pages are read with local
  OCR (the first 5 PDF pages), but there are no AI authenticity or forgery checks. Names and issue
  dates are still typed by the citizen.
* Case Worker investigation, Supervisor approve/reject/return and Demo Admin workflows are not part
  of this stage, so tracking shows progress only, never an official decision. A withdrawn
  application is not yet treated specially in staff views.
* Signing in persists across a page refresh through a session cookie; Sign out revokes the
  server-side session and clears the cookie.
* PDFs show their page count, not a rendered preview.
* Live Claude calls were verified with a fake client in tests, not against the real API (no key was
  available while building).
* The environment variables `WELFARE_DB_PATH` and `WELFARE_UPLOAD_DIR` point the app at another
  database or upload folder (used to test the screens on a copy).

### Fill with sample details (demonstration)

So a demonstration needs no typing, these buttons fill the empty boxes with fictional values
(`src/sample_fill.py`) and save them through the normal validation:

* **My Profile:** "Fill with sample details" completes the profile (name and mobile are kept).
* **Check Eligibility:** "Fill with sample answers and check" answers the questions and runs the check.
* **New Application, steps 1 to 3:** "Fill with sample details" fills that step's boxes.
* **New Application, step 4:** "Upload correct samples for all missing documents" uploads a correct
  sample for each missing document, and each one is checked like a real file.

Anything the citizen already entered is never overwritten. The same `"sample_documents"` switch in
`data/config/demo_settings.json` turns all of these buttons off.
