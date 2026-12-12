# Scheme Criteria Proposal (version 1.2, PROPOSED)

**Status: PROPOSED. Not approved. Nothing in this document is implemented.**

> Every scheme, limit, age, document and rule below is a **fictional demonstration assumption** for a student prototype. None of it is an official government scheme, rule, benefit or deadline. The application must show this notice on every scheme page and eligibility result.

## 0. What already exists (inspected, not changed)

`data/config/schemes.json` (version 1.1, marked APPROVED on 2026-12-10) already holds the three schemes `DEMO-FARM`, `DEMO-BIZ` and `DEMO-LIVE`, with sector, income, district and a few scheme-specific criteria, form fields and required documents. The file's own rule says any change to a criterion, field or document must raise the version and be approved again. So this proposal is version **1.2**, and it keeps every existing value unless marked **NEW** or **CHANGED**.

| Area | In version 1.1 | In this proposal |
|---|---|---|
| Scheme names | "Farmer Support Scheme", etc. | **CHANGED**: prefixed "Demo …" as you specified |
| Age | not checked | **NEW**: age band per scheme |
| Income | exact number, `at_most` | Same limits. Citizens give an income **band** in the profile (section 2) |
| Result when an answer is missing | one of three outcomes (design only, not built) | Defined precisely in section 2 |
| Extra restrictions | none | **NEW**: marked per scheme |
| Icons | emoji | **CHANGED**: Material icons |
| Bank details | not collected, bank stages not used | Unchanged |

AP-CLSS stays unpublished legacy data. It is not shown to citizens and cannot take new applications. The 75 AP-CLSS applications are untouched.

## 1. The three schemes

### Scheme A: Demo Farmer Support Scheme (`DEMO-FARM`)

| | |
|---|---|
| **Purpose** | Demonstration support for farming households with small landholdings. |
| **Intended applicants** | Adults whose main livelihood is agriculture and who cultivate a small amount of land, owned or leased. |

**Eligibility conditions**

| # | Condition | Rule | Source of the answer |
|---|---|---|---|
| A1 | Main livelihood | is Agriculture | profile |
| A2 | Age | 18 to 70 years (**NEW**) | profile date of birth, counted on the demo date |
| A3 | Annual household income | up to INR 2,00,000 | profile income band |
| A4 | District | one of the five demo districts | profile |
| A5 | Cultivates farm land (owned or leased) | Yes | asked at screening |
| A6 | Land cultivated | up to 5 acres | asked at screening |

**Other restrictions (NEW):** a citizen may have only one open (draft, submitted or in-progress) application for this scheme at a time.

**Required documents:** Identity / name proof, Income proof, Land or cultivation record.

**Scheme-specific application information:** land cultivated (acres, prefilled from screening), land owned / leased / both, main crop (optional).

**More information is required when:** livelihood, date of birth or income band is missing from the profile; "Cultivates farm land" is unanswered or "Not sure"; land cultivated is blank.

**Conditions are not satisfied when:** livelihood is not agriculture; age is under 18 or over 70; the income band is above INR 2,00,000; district is outside the five listed; "Cultivates farm land" is No; land cultivated is more than 5 acres.

### Scheme B: Demo Small Business Support Scheme (`DEMO-BIZ`)

| | |
|---|---|
| **Purpose** | Demonstration support for people running a small business or street vending activity. |
| **Intended applicants** | Adults operating a small business, shop, stall or street vending activity. |

| # | Condition | Rule | Source |
|---|---|---|---|
| B1 | Main livelihood | Small business or Street vendor | profile |
| B2 | Age | 18 to 65 years (**NEW**) | profile |
| B3 | Annual household income | up to INR 3,00,000 | profile income band |
| B4 | District | one of the five demo districts | profile |
| B5 | Months business has been running | at least 6 | asked at screening |
| B6 | People working in the business, including the applicant | at most 10 (**NEW**) | asked at screening |

**Other restrictions (NEW):** one open application for this scheme at a time.

**Required documents:** Identity / name proof, Income proof, Business activity proof (for example a shop or vending registration).

**Scheme-specific application information:** type of business (retail shop, food stall, repair service, tailoring, other), business name (optional), months in operation (prefilled), number of people working.

**More information is required when:** livelihood, date of birth or income band is missing; months in operation or number of workers is blank.

**Conditions are not satisfied when:** livelihood is not small business or street vending; age outside 18 to 65; income band above INR 3,00,000; district outside the five; business running under 6 months; more than 10 people working.

### Scheme C: Demo Livelihood Assistance Scheme (`DEMO-LIVE`)

| | |
|---|---|
| **Purpose** | Demonstration support for people who earn through their own skill or labour. |
| **Intended applicants** | Self-employed people, artisans and handicraft workers, and service workers. |

| # | Condition | Rule | Source |
|---|---|---|---|
| C1 | Main livelihood | Self-employed, Artisan / handicraft or Service worker | profile |
| C2 | Age | 18 to 60 years (**NEW**) | profile |
| C3 | Annual household income | up to INR 2,50,000 | profile income band |
| C4 | District | one of the five demo districts | profile |
| C5 | Years doing this work | at least 1 (**NEW**) | asked at screening |

**Other restrictions (NEW):** one open application for this scheme at a time.

**Required documents:** Identity / name proof, Income proof, Livelihood proof (artisan card, work certificate or photo of work).

**Scheme-specific application information:** description of the work, years doing it (prefilled), main place of work (home, workshop, customer premises, mobile).

**More information is required when:** livelihood, date of birth or income band is missing; years doing this work is blank.

**Conditions are not satisfied when:** livelihood is not one of the three; age outside 18 to 60; income band above INR 2,50,000; district outside the five; less than 1 year in the activity.

### Livelihoods no scheme covers

Livestock / dairy and Home-based work are not assigned to any of the three schemes. A citizen with one of these livelihoods sees: "None of the demonstration schemes is configured for this livelihood." No criteria are invented for them.

## 2. How Python evaluates a condition

Each condition returns exactly one of three results, using only the configured rule and the saved answer:

| Result | Meaning |
|---|---|
| **Satisfied** | The answer exists and meets the rule. |
| **Not satisfied** | The answer exists and does not meet the rule. |
| **Unknown** | The answer is missing or "Not sure". Python never guesses. |

**Overall outcome** (checked in this order):
1. Any condition **not satisfied** gives **"Some configured criteria are not satisfied"**. Unknown conditions are still listed.
2. Otherwise, any condition **unknown** gives **"More information required"**.
3. Otherwise **"Preliminary criteria appear satisfied"**.

The outcome is always **preliminary**. It is not an approval and not a decision. Staff decisions come later.

**Income bands in the profile:**

| Band | Range (INR a year) |
|---|---|
| 1 | up to 1,00,000 |
| 2 | 1,00,001 to 2,00,000 |
| 3 | 2,00,001 to 2,50,000 |
| 4 | 2,50,001 to 3,00,000 |
| 5 | 3,00,001 to 5,00,000 |
| 6 | above 5,00,000 |

Every scheme limit (2,00,000, 2,50,000 and 3,00,000) falls exactly on a band edge. So a band always decides satisfied or not satisfied, and never needs a guess. The application form later asks for the exact income, and it must fall inside the band the citizen saved or the citizen is asked to update the profile first.

**Age** is counted in whole years on the demo date (`2026-12-08`), so results never change from one day to the next.

## 3. Profile fields (collected once, reused)

Collected in "My Profile": full name, date of birth, mobile, address, city or village, district (five demo districts or "Other"), state ("Demo State"), PIN code, occupation, **livelihood category** (the existing list), household size, income band.

**Not in the profile.** Scheme-only answers (land acres, months in operation, years in activity, number of workers) are asked at screening, and only for the scheme chosen.

**Never collected:** Aadhaar number, PAN number, bank account number, IFSC.

## 4. Document types (unchanged from version 1.1)

| Type | Shown as | A | B | C | Demo validity | Name must match |
|---|---|---|---|---|---|---|
| `IDENTITY_PROOF` | Identity / name proof | yes | yes | yes | 3650 days | yes |
| `INCOME_CERTIFICATE` | Income proof | yes | yes | yes | 180 days | yes |
| `LAND_RECORD` | Land or cultivation record | yes | | | 365 days | yes |
| `BUSINESS_PROOF` | Business activity proof | | yes | | 365 days | yes |
| `LIVELIHOOD_PROOF` | Livelihood proof | | | yes | 365 days | no |

Uploads: `.pdf`, `.jpg`, `.jpeg`, `.png`, at most 5 MB. Expiry and name checks run in later stages.

## 5. Decisions I need from you

1. **Age bands.** Are 18 to 70 (Farmer), 18 to 65 (Business) and 18 to 60 (Livelihood) acceptable?
2. **New criteria.** Should I add "at most 10 people working" (Business) and "at least 1 year in the activity" (Livelihood)? Or drop both and keep only the version 1.1 conditions plus age?
3. **One open application per scheme.** Keep this restriction?
4. **When some criteria are not satisfied,** should the citizen be (a) **blocked** from starting an application for that scheme, with the reasons shown (my recommendation, so staff only see plausible applications), or (b) allowed to continue with a visible warning?
5. **Demo State name.** Is "Demo State" fine for the state field?
