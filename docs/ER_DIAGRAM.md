# ER Diagram

Welfare and Community Support Recovery Agent (TechBharat AI CoE Cohort 2, Problem C2-14)

**Status: the tables are created by `src/database.py`. `src/seed.py` fills them with
synthetic data (see [SYNTHETIC_DATASET.md](SYNTHETIC_DATASET.md)).**

## 1. Introduction

The system finds why a submitted welfare application is stuck, who must act next, and
what should be done. This diagram shows the information it must store to do that.

Four terms are used throughout:

| Term | Meaning |
|---|---|
| Entity | A thing we store information about. Each one becomes a table. |
| Attribute | One detail about that thing. Each one becomes a column. |
| Primary key (PK) | The unique ID of each row |
| Foreign key (FK) | An ID that points to a row in another table |

AP-CLSS is a fictional scheme and all data is synthetic.

## 2. Diagram

![ER diagram](er_diagram.png)

Blue is people, green is the case itself, red is AI output and purple is the audit
history. "Optional" means the value can be empty. `UK` means the value cannot repeat.

The same diagram as editable Mermaid code (also in [er_diagram.mmd](er_diagram.mmd)):

```mermaid
erDiagram
    direction LR
    APPLICANT ||--o{ APPLICATION : submits
    APPLICANT |o--o| USER : "logs in as"
    APPLICATION ||--o{ DOCUMENT : has
    APPLICATION ||--|{ STAGE_EVENT : "moves through"
    APPLICATION ||--o{ ISSUE : "may have"
    DOCUMENT |o--o{ ISSUE : "may cause"
    STAGE_EVENT |o--o{ ISSUE : "may cause"
    ISSUE ||--o{ RECOVERY_ACTION : "is handled by"
    APPLICATION ||--o{ LLM_CALL : "is explained by"
    RECOVERY_ACTION |o--o{ LLM_CALL : "is drafted by"
    USER |o--o{ STAGE_EVENT : records
    USER |o--o{ RECOVERY_ACTION : "is assigned"
    USER |o--o{ RECOVERY_ACTION : reviews
    USER ||--o{ LLM_CALL : requests
    USER |o--o{ AUDIT_LOG : performs
    APPLICATION |o--o{ AUDIT_LOG : "is tracked in"

    APPLICANT {
        text applicant_id PK
        text name
        date date_of_birth
        text mobile
        text district
        text locality "optional"
    }
    USER {
        integer user_id PK
        text applicant_id FK, UK "optional"
        text display_name
        text role
    }
    APPLICATION {
        text application_id PK
        text applicant_id FK
        text scheme_id
        text livelihood_sector
        real annual_household_income
        date application_date
        text application_status
        text bank_reference "optional"
        text ifsc_reference "optional"
        text bank_account_status "optional"
    }
    DOCUMENT {
        integer document_id PK
        text application_id FK
        text required_type
        text actual_type
        text name_on_document
        date issue_date "optional"
        text status
        datetime recorded_at
    }
    STAGE_EVENT {
        integer event_id PK
        text application_id FK
        integer recorded_by_user_id FK "optional"
        text event_type
        text stage
        text owner "optional"
        text reason_code "optional"
        datetime occurred_at
    }
    ISSUE {
        integer issue_id PK
        text application_id FK
        integer document_id FK "optional"
        integer event_id FK "optional"
        text issue_code
        text field "optional"
        text evidence
        text priority
        text owner
        text status
        datetime detected_at
        datetime resolved_at "optional"
    }
    RECOVERY_ACTION {
        integer action_id PK
        integer issue_id FK
        integer assigned_to_user_id FK "optional"
        integer reviewed_by_user_id FK "optional"
        text action_type
        text description
        text approval_status
        text approved_message "optional"
        datetime created_at
        datetime reviewed_at "optional"
        datetime completed_at "optional"
    }
    LLM_CALL {
        integer llm_call_id PK
        text application_id FK
        integer action_id FK "optional"
        integer requested_by_user_id FK
        text purpose
        text model_name
        text context_json
        text response_text "optional"
        text validation_status
        datetime created_at
    }
    AUDIT_LOG {
        integer audit_id PK
        integer user_id FK "optional"
        text application_id FK "optional"
        text event_type
        text details
        datetime created_at
    }

    classDef people fill:#EAF2FD,stroke:#6F9CDB,color:#111827
    classDef case fill:#EAF7EE,stroke:#5FAF78,color:#111827
    classDef ai fill:#FDEEEE,stroke:#D46A6A,color:#111827
    classDef log fill:#F2EDFB,stroke:#9B7FD1,color:#111827
    class APPLICANT,USER people
    class APPLICATION,DOCUMENT,STAGE_EVENT,ISSUE,RECOVERY_ACTION case
    class LLM_CALL ai
    class AUDIT_LOG log
```

### Reading the lines

| Symbol at the end of a line | Meaning |
|---|---|
| Two short bars | Exactly one |
| Circle and one bar | Zero or one |
| Circle and crow's foot | Zero or many |
| Bar and crow's foot | One or many |

## 3. Why each entity is needed

| Entity | Why it is needed |
|---|---|
| APPLICANT | Keeps a person's details once, even if they apply several times |
| USER | Shows who is using the system and what role they have |
| APPLICATION | The case being tracked. Most other entities connect to it. |
| DOCUMENT | Holds the details needed to find expired, wrong or mismatched documents |
| STAGE_EVENT | Keeps the full history, so delays can be calculated |
| ISSUE | Records one problem, its evidence and who must act |
| RECOVERY_ACTION | Records the next step and the human decision about it |
| LLM_CALL | Keeps AI text apart from verified facts |
| AUDIT_LOG | Shows who did what and when |

LLM_CALL is the only addition to the eight entities first proposed. Without it, AI text
would have to be saved inside an issue or action, where it could be mistaken for a fact.

## 4. Attributes

"Empty?" says whether the value may be left out.

### APPLICANT

| Attribute | Type | Key | Empty? | Meaning |
|---|---|---|---|---|
| applicant_id | text | PK | No | Unique ID of the person |
| name | text | | No | Name given on the application |
| date_of_birth | date | | No | Date of birth |
| mobile | text | | No | Mobile number. Text, because it is never used in sums. |
| district | text | | No | District |
| locality | text | | Yes | Village or area |

### USER

| Attribute | Type | Key | Empty? | Meaning |
|---|---|---|---|---|
| user_id | integer | PK | No | Unique ID of the login |
| applicant_id | text | FK, UK | Yes | The citizen this login belongs to. Empty for staff. |
| display_name | text | | No | Name shown on screen |
| role | text | | No | CITIZEN, CASE_WORKER, SUPERVISOR or DEMO_ADMIN |

### APPLICATION

| Attribute | Type | Key | Empty? | Meaning |
|---|---|---|---|---|
| application_id | text | PK | No | Unique ID of the application |
| applicant_id | text | FK | No | Who applied |
| scheme_id | text | | No | Scheme, such as AP-CLSS. Refers to `scheme_rules.json`. |
| livelihood_sector | text | | No | Type of work |
| annual_household_income | real | | No | Income declared for this application |
| application_date | date | | No | Date submitted |
| application_status | text | | No | SUBMITTED, ACTIVE, WITHDRAWN_BY_APPLICANT or CLOSED |
| bank_reference | text | | Yes | Synthetic bank reference |
| ifsc_reference | text | | Yes | Synthetic branch reference |
| bank_account_status | text | | Yes | Recorded state of the account |

### DOCUMENT

| Attribute | Type | Key | Empty? | Meaning |
|---|---|---|---|---|
| document_id | integer | PK | No | Unique ID of the document record |
| application_id | text | FK | No | The application it belongs to |
| required_type | text | | No | What was asked for, such as INCOME_CERTIFICATE |
| actual_type | text | | No | What was really provided |
| name_on_document | text | | No | Name to compare with the applicant's name |
| issue_date | date | | Yes | Used to check expiry. Some documents have none. |
| status | text | | No | RECEIVED, VERIFIED, REJECTED or REPLACED |
| recorded_at | datetime | | No | When it was recorded |

Only details are stored, never the file. A re-upload adds a new row and the old row
becomes REPLACED.

### STAGE_EVENT

| Attribute | Type | Key | Empty? | Meaning |
|---|---|---|---|---|
| event_id | integer | PK | No | Unique ID of the event |
| application_id | text | FK | No | The application that moved |
| recorded_by_user_id | integer | FK | Yes | Who recorded it. Empty if the system did. |
| event_type | text | | No | STAGE_ENTERED (moved to a stage) or STAGE_UPDATED (new owner or reason in the same stage) |
| stage | text | | No | Stage name from `scheme_rules.json` |
| owner | text | | Yes | Who is responsible at this stage. Empty if not recorded. |
| reason_code | text | | Yes | Recorded reason for a delay. Empty if not recorded. |
| occurred_at | datetime | | No | When it happened |

Rows are only added. The database refuses to change or delete them. Days in a stage are counted from the latest
STAGE_ENTERED event, so adding a reason later does not restart the count.

### ISSUE

| Attribute | Type | Key | Empty? | Meaning |
|---|---|---|---|---|
| issue_id | integer | PK | No | Unique ID of the issue |
| application_id | text | FK | No | The application with the problem |
| document_id | integer | FK | Yes | The document that caused it, if any |
| event_id | integer | FK | Yes | The stage event that caused it, if any |
| issue_code | text | | No | Problem type from `issue_catalog.json` |
| field | text | | Yes | The field with the problem, if any |
| evidence | text | | No | The recorded fact that proves it |
| priority | text | | No | P1 (most urgent) to P4 |
| owner | text | | No | Who must fix it: APPLICANT, CASE_WORKER, DEPARTMENT, BANK or UNKNOWN |
| status | text | | No | OPEN, AWAITING_VERIFICATION, RESOLVED or WAIVED |
| detected_at | datetime | | No | When the rules found it |
| resolved_at | datetime | | Yes | When it was closed |

### RECOVERY_ACTION

| Attribute | Type | Key | Empty? | Meaning |
|---|---|---|---|---|
| action_id | integer | PK | No | Unique ID of the action |
| issue_id | integer | FK | No | The issue it should solve |
| assigned_to_user_id | integer | FK | Yes | Who should do it. Empty until assigned. |
| reviewed_by_user_id | integer | FK | Yes | Who approved or rejected it |
| action_type | text | | No | Such as SEND_FOLLOW_UP, REQUEST_DOCUMENT or INVESTIGATE |
| description | text | | No | What should be done, chosen by the rules |
| approval_status | text | | No | PENDING, APPROVED or REJECTED |
| approved_message | text | | Yes | Final wording approved by a person |
| created_at | datetime | | No | When it was suggested |
| reviewed_at | datetime | | Yes | When it was approved or rejected |
| completed_at | datetime | | Yes | When it was done. For messages, when the simulated send happened. |

### LLM_CALL

| Attribute | Type | Key | Empty? | Meaning |
|---|---|---|---|---|
| llm_call_id | integer | PK | No | Unique ID of the AI request |
| application_id | text | FK | No | The case it was about |
| action_id | integer | FK | Yes | The action it drafted a message for. Empty for a case summary. |
| requested_by_user_id | integer | FK | No | Who asked for it |
| purpose | text | | No | CASE_SUMMARY, FOLLOW_UP_DRAFT or CITIZEN_WORDING |
| model_name | text | | No | The model used |
| context_json | text | | No | The facts sent, without phone, ID or bank numbers |
| response_text | text | | Yes | What the AI wrote. Empty if the call failed. Never used as evidence. |
| validation_status | text | | No | PASSED, FAILED or ERROR. A template is used unless it is PASSED. |
| created_at | datetime | | No | When it was requested |

### AUDIT_LOG

| Attribute | Type | Key | Empty? | Meaning |
|---|---|---|---|---|
| audit_id | integer | PK | No | Unique ID of the log entry |
| user_id | integer | FK | Yes | Who did it. Empty if the system did. |
| application_id | text | FK | Yes | The case affected. Empty for general events, such as a login. |
| event_type | text | | No | Such as DRAFT_APPROVED or ISSUE_RESOLVED |
| details | text | | No | What changed |
| created_at | datetime | | No | When it happened |

## 5. Relationships

There are 16 relationships: 15 are one-to-many and one is one-to-one. Each uses one
foreign key. No many-to-many relationship is needed.

| # | Relationship | Type | Rule |
|---|---|---|---|
| 1 | APPLICANT submits APPLICATION | 1:N | An applicant has zero or many. Each application has exactly one applicant. |
| 2 | APPLICANT logs in as USER | 1:1 | Optional on both sides. Staff are not applicants, and an applicant may have no login. |
| 3 | APPLICATION has DOCUMENT | 1:N | Zero or many, because a document can be missing |
| 4 | APPLICATION moves through STAGE_EVENT | 1:N | **At least one.** Submitting creates the first event. |
| 5 | APPLICATION may have ISSUE | 1:N | Zero or many. A healthy application has none. |
| 6 | DOCUMENT may cause ISSUE | 1:N | Zero or many. An issue may have no document. |
| 7 | STAGE_EVENT may cause ISSUE | 1:N | Zero or many. An issue may have no stage event. |
| 8 | ISSUE is handled by RECOVERY_ACTION | 1:N | Zero or many. Each action belongs to exactly one issue. |
| 9 | APPLICATION is explained by LLM_CALL | 1:N | Zero or many. The system works without AI. |
| 10 | RECOVERY_ACTION is drafted by LLM_CALL | 1:N | Zero or many. A summary has no action. |
| 11 | USER records STAGE_EVENT | 1:N | Zero or many. The user is empty for system events. |
| 12 | USER is assigned RECOVERY_ACTION | 1:N | Zero or many. The user is empty until assigned. |
| 13 | USER reviews RECOVERY_ACTION | 1:N | Zero or many. The user is empty until reviewed. |
| 14 | USER requests LLM_CALL | 1:N | Zero or many. Each call has exactly one requester. |
| 15 | USER performs AUDIT_LOG | 1:N | Zero or many. The user is empty for system events. |
| 16 | APPLICATION is tracked in AUDIT_LOG | 1:N | Zero or many. Some entries are not about a case. |

USER connects to RECOVERY_ACTION twice because the person doing the work and the person
approving it can be different.

## 6. Design decisions

1. **Owner is stored on STAGE_EVENT and ISSUE, not on APPLICATION.** They answer
   different questions. The stage owner is who holds the case. The issue owner is who
   must fix that problem. A case can be with the department while the applicant must
   replace a document.
2. **Current stage is not stored on APPLICATION.** It is read from the latest
   STAGE_ENTERED event. Storing it twice could give two different answers.
3. **Unknown stays unknown.** An empty `owner` or `reason_code` means nothing was
   recorded. An overdue stage with no reason gets a second issue (unknown reason, owner
   UNKNOWN) and one INVESTIGATE action for the delay.
4. **AI text is kept apart.** It stays in LLM_CALL. Only wording a person has approved
   goes into `approved_message`.
5. **Rules stay in JSON.** `scheme_id`, `stage`, `issue_code` and `reason_code` refer to
   JSON entries, so they are not foreign keys.
6. **Priority and owner are copied from the catalogue into ISSUE.** If the catalogue
   changes later, old issues still show what was decided at the time.
7. **Income belongs to APPLICATION.** It can be different each time a person applies.

### Assumptions

- One application is for one scheme and one applicant.
- A possible duplicate is an ISSUE whose evidence names the other application.
- The demo clock is a setting, not part of the case data, so it is not in the diagram.
- Foreign keys cannot check everything. The code must also check that an issue's
  document and event, and an AI call's action, belong to the same application.
- Saving an application and its first stage event must happen together.

## 7. One application from start to end

Ravi is synthetic.

| Step | What happens | Where it is saved |
|---|---|---|
| 1 | Ravi applies | APPLICANT, APPLICATION, DOCUMENT, first STAGE_EVENT |
| 2 | His case moves to the bank on 25 November, and a reason for waiting is recorded | STAGE_EVENT, owner BANK, with reason |
| 3 | On 4 December it has been there 9 days, over the 8-day demo limit | ISSUE, code WF_STAGE_OVERDUE, owner BANK |
| 4 | The rules suggest a follow-up | RECOVERY_ACTION, PENDING |
| 5 | The AI drafts a letter and the output check passes | LLM_CALL, PASSED |
| 6 | A case worker edits and approves it | RECOVERY_ACTION, APPROVED, with the final wording |
| 7 | The bank replies and the case moves on | New STAGE_EVENT, and the ISSUE becomes RESOLVED |

Important steps, such as the approval in step 6, also add a row to AUDIT_LOG.

If no reason had been recorded, the system would also report the delay as unexplained
and suggest one investigation instead of a follow-up.

## 8. From diagram to SQLite

| Entity | SQLite table |
|---|---|
| APPLICANT | `applicants` |
| USER | `users` |
| APPLICATION | `applications` |
| DOCUMENT | `documents` |
| STAGE_EVENT | `stage_events` |
| ISSUE | `issues` |
| RECOVERY_ACTION | `recovery_actions` |
| LLM_CALL | `llm_calls` |
| AUDIT_LOG | `audit_log` |

- Attributes become columns. Attributes that cannot be empty become `NOT NULL`.
- SQLite has no date type, so dates are saved as text like `2026-12-04`, and datetimes
  like `2026-12-04T10:30:00`. These sort correctly.
- SQLite checks foreign keys only after `PRAGMA foreign_keys = ON`, which must be run
  each time the program connects.

One table as an example. All nine are in `src/database.py`:

```sql
CREATE TABLE stage_events (
    event_id            INTEGER PRIMARY KEY,
    application_id      TEXT NOT NULL REFERENCES applications(application_id),
    recorded_by_user_id INTEGER REFERENCES users(user_id),
    event_type          TEXT NOT NULL CHECK (event_type IN ('STAGE_ENTERED', 'STAGE_UPDATED')),
    stage               TEXT NOT NULL,
    owner               TEXT,
    reason_code         TEXT,
    occurred_at         TEXT NOT NULL
);
```

## 9. Differences from the current code

`src/models.py` and `src/validation.py` have not been changed. `src/issue_service.py`
now joins the tables and adds the issue details described below.

| Current code | This design | What to do later |
|---|---|---|
| `Application` in `src/models.py` holds the person's details | They are in APPLICANT | Done in `issue_service.py` |
| `Application` has `current_stage` and `last_stage_update_date` | Both come from STAGE_EVENT | Done: stage from the latest STAGE_ENTERED event, date from the latest event |
| `Finding` in `src/validation.py` has code, field and evidence | ISSUE also has an ID, owner, priority, status and dates | Done in `issue_service.py` |
| No models for the other entities | Seven more entities | Add them as each feature is built |
| Delay reasons are listed in `data/config/delay_reasons.json` | `reason_code` refers to it | The code does not yet reject an unlisted reason |

Every field of the current `Application` model can be rebuilt from this design, so
`validation.py` can keep working as it is.
