# Spec: PSC pipeline domain rules

What the pipeline does with the data, and why. The evidence for each rule is in `data-profile.md`. Decisions marked **(candidate)** were made by the candidate when given options. Decisions marked **(default)** were proposed by Claude and accepted without separate discussion, so they're open to change.

## Goal

For every company in the snapshot, produce one record that answers `GET /companies/{company_number}/persons-with-significant-control` with a single lookup. The record holds the current persons, grouped by control level. The API does no other work.

## 1. Ingest

| Situation | Rule | Reason code |
|---|---|---|
| Line isn't valid JSON | Quarantine the raw line with its line number | `invalid_json` |
| Trailer (`totals#…`, no `company_number`) | Not a PSC. Use its totals to **reconcile** counts in the data-quality report | — |
| Missing or unparseable `company_number`, or unknown `data.kind` | Quarantine | `missing_company_number`, `unknown_kind` |
| Same `links.self` as an earlier record, identical content: the same **record** repeated, not a repeated person | Drop the repeat and count it | `repeated_identical_record` |
| Same `links.self`, **different** content | Quarantine both; it can't be decided which is right. None exist in the sample | `repeated_conflicting_record` |
| Company number in a non-standard form | Normalise and count as **fixed** (rule below) | `company_number_normalised` |
| `ceased_on` given as a datetime | Truncate to the date and count as fixed | `ceased_on_datetime` |

**Company number normalisation:** trim and uppercase. An all-digit number is zero-padded to 8 digits. A 2-letter prefix followed by up to 6 digits is padded to prefix + 6 digits. Anything else is left as it is.

## 2. "Now"

A record is **current** if it has no `ceased_on` and `ceased` isn't set to true. Ceased records are excluded from the output and counted.

A current record whose `notified_on` is after the snapshot date (1 in the sample) is **kept and flagged** as `notified_after_snapshot`. **(default)** The record is otherwise valid and current: a wrong date is less harmful than hiding a real controller.

## 3. What counts as a person **(candidate)**

| Kind | Treated as |
|---|---|
| individual-person-with-significant-control | **person** |
| individual-beneficial-owner | **person** |
| super-secure-person-with-significant-control | **person**, shown as redacted (`"redacted": true`, no name) |
| legal-person-person-with-significant-control | **non-person controller**: listed at its level, chain ends there |
| corporate-entity-beneficial-owner | **non-person controller**: an overseas entity with no UK company to follow |
| corporate-entity-person-with-significant-control | **corporate edge**: followed to the next level if possible (section 4) |
| persons-with-significant-control-statement | **statement**: context, not a person |
| exemptions | **exemption**: context, not a person |

Why: the brief's purpose is "the people behind a company", which points to natural people. Super-secure PSCs are real people whose details are protected, so leaving them out would understate control. Legal persons (e.g. government bodies) and overseas corporate beneficial owners aren't people, but hiding them would misrepresent who controls the company. So they appear, labelled as non-person controllers.

## 4. Following corporate PSCs

A current corporate PSC is followed to company *P* when:
1. its `identification.registration_number`, normalised, equals a company number in the snapshot, **and**
2. its jurisdiction isn't **foreign**.

Jurisdiction comes from the free-text `country_registered`, `place_registered` and `legal_authority` fields:
- **uk** if any of them contains a UK term: England, Wales, Scotland, Northern Ireland, United Kingdom, UK, GB, GBR, Companies House, Companies Act, Registrar of Companies.
- **unknown** if country and place are both blank or N/A.
- **foreign** otherwise.

Rule 2 exists because 30 US registration numbers are equal to unrelated UK company numbers.

### Chains that can't be followed **(candidate)**

Corporate PSCs that can't be followed are **shown in the response** at their level as `unresolved` entries, with the PSC's name and a reason. They're also counted in the data-quality report. That way the API consumer can see where the chain stops, instead of assuming it's complete.

| Reason | Meaning |
|---|---|
| `no_registration_number` | Nothing to follow |
| `foreign_registration` | Registered outside the UK; not in this register |
| `not_in_snapshot` | Looks UK (or unknown), but there's no such company in the snapshot |
| `foreign_number_collision` | Foreign registration whose number matches an unrelated UK company. Deliberately not followed |

### Cycles and depth **(candidate)**

A breadth-first walk from the requested company **visits each company at most once**. A cycle ends naturally when it reaches a company already visited. Such a response carries `"cycle_detected": true`, and the companies involved are counted in the data-quality report. There's **no depth cap**; real chains reach 22 levels. A safety cap of 50 levels exists only to stop a runaway walk: if it's ever hit, the response is flagged `"truncated": true` and the data-quality report records it.

## 5. Levels and duplicate persons **(candidate)**

- **Level 0:** current persons registered against the requested company.
- **Level *n*:** current persons registered against companies first reached after *n* hops up the corporate chain.
- **Each person appears once**, at the **lowest** level where they're found. `path` gives one shortest chain of company numbers from the requested company to the first company they were found at.
- **One person, several companies at the same level (candidate).** In the sample, 48 times a person is found through a second company at the same level (counted in the data-quality report as `person_found_via_several_companies_same_level`), e.g. one person owns two intermediate holding companies. `via` holds **one entry per company**, each with that company's own `natures_of_control` and `notified_on`, so control details are neither dropped nor mixed between companies. Every entry in a level (person, non-person controller or unresolved) uses this `via` shape, so the API consumer reads them all one way.
- **Person identity** for this deduplication is forename + surname from `name_elements` **without title**, lowercased and whitespace-collapsed, plus birth year and month. Titles are left out because 61 people appear both with and without one ("Mr X" and "X") **(candidate)**. The snapshot has no reliable cross-company person ID (see the profile).
- **Middle names must be compatible (decision, after the KAN-14 hand trace).** Two records match only if their middle names are equal or one of them has none. "Georgia Pinoby" and "Georgia Ferdinand Pinoby" with the same birth month are one person; "John Paul Smith" and "John Peter Smith" are not. The hand trace of `09848973` found the first case listed twice (levels 0 and 2); 20 responses in the sample were affected. Once a record without a middle name has matched a named one, it can't also match a different middle name. Records with no `name_elements` fall back to the full display name.
- **Super-secure persons and individuals with no birth date are never merged.** Their identity is their own `links.self`.
- **Same person, several registrations at one company (candidate).** 50 in the sample: separate records with the same identity key, often holding different control natures. They're **merged into one person**:
  - `natures_of_control` is the **union** of both records, so no control information is lost.
  - `notified_on` is the earliest of the two.
  - `source_records` lists every `links.self` that was merged.

  Each case is counted in the data-quality report as `same_person_multiple_registrations`. The `notifications` link isn't used to confirm or reject a merge: it disagrees with itself in 13 of the 50 cases (see the profile).
- **Known limitation:** two different people with the same name and birth month controlling the same company tree would be merged into one. The middle-name rule makes this a little more likely (one record without a middle name can join a named one).

## 6. Output record (one per company) **(default, except `via`)**

TASK.md leaves the shape open ("The exact shape of your output is up to you"). It only requires one lookup by company number, current PSCs, grouped by control level. Everything else here was proposed by Claude and is open to change, apart from the per-company `via`, which was the candidate's decision (section 5).

Keyed by normalised `company_number`. Stored as one Postgres row per company (`company_psc`: `company_number` primary key, `snapshot_date`, `payload` jsonb), and also as `output/company_psc.jsonl`. The API should apply the same normalisation to the requested number (trim, uppercase, zero-pad, as in section 1) before its single primary-key lookup. Otherwise `6020071` won't find `06020071`. Every company in the snapshot gets a record, including companies that only have statements. A company not in the snapshot has no record, so the API returns 404.

```json
{
  "company_number": "ZZ000001",
  "snapshot_date": "2026-10-29",
  "levels": [
    {
      "level": 0,
      "persons": [
        {
          "kind": "individual-person-with-significant-control",
          "name": "Ada …",
          "name_elements": {"forename": "Ada", "surname": "…"},
          "date_of_birth": {"month": 1, "year": 1980},
          "nationality": "British",
          "country_of_residence": "England",
          "redacted": false,
          "via": [
            {
              "company_number": "ZZ000001",
              "natures_of_control": ["ownership-of-shares-75-to-100-percent"],
              "notified_on": "2016-04-06"
            }
          ],
          "path": ["ZZ000001"],
          "source_records": ["/company/ZZ000001/persons-with-significant-control/individual/…"],
          "flags": []
        }
      ],
      "non_person_controllers": [],
      "unresolved": []
    },
    {
      "level": 1,
      "persons": [{"name": "Bo …", "via": [{"company_number": "ZZ000002", "natures_of_control": ["…"], "notified_on": "…"}], "path": ["ZZ000001", "ZZ000002"]}],
      "non_person_controllers": [],
      "unresolved": [
        {"name": "Lux Holdings SARL", "registration_number": "B123456", "country_registered": "Luxembourg", "reason": "foreign_registration",
         "via": [{"company_number": "ZZ000002", "natures_of_control": ["…"], "notified_on": "…"}], "path": ["ZZ000001", "ZZ000002"], "source_records": ["…"]}
      ]
    },
    {"level": 2, "persons": [{"name": "Cy …", "via": [{"company_number": "ZZ000003", "natures_of_control": ["…"], "notified_on": "…"}], "path": ["ZZ000001", "ZZ000002", "ZZ000003"]}], "non_person_controllers": [], "unresolved": []}
  ],
  "statements": [{"company_number": "ZZ000001", "level": 0, "statement": "…", "notified_on": "…"}],
  "exemptions": [],
  "cycle_detected": false,
  "truncated": false
}
```

- **Levels list:** a level appears only if it has persons, non-person controllers or unresolved entries. Levels can be skipped. Example from the sample: `04555610` sits under a 22-company chain of holding companies with no persons. Its `levels` list is empty, and the top company's "no individual or entity with significant control" statement explains why (tagged `level: 22`).
- **`truncated`** is true only if the safety cap of 50 levels is hit (never, in the sample).
- **Statements and exemptions:** these are included for **every company in the tree**, tagged with company and level, because a statement on a parent explains a gap higher up.
- **Addresses are left out (default).** The endpoint answers *who*; leaving out addresses limits how much personal data is copied into the serving store. They're easy to add if the API needs them.

## 7. Data-quality report (one per run)

A JSON report with:
- records read
- quarantined, by reason
- fixed, by reason
- repeated identical records dropped
- same-person registrations merged
- ceased records excluded
- persons and controllers, by kind
- corporate edges by outcome (section 4)
- cycles detected
- maximum depth reached
- truncations
- warnings (e.g. `ceased_before_notified`, missing birth date, `notified_after_snapshot`)
- **reconciliation against the trailer totals**

Thresholds (e.g. the invalid-JSON rate, or the trailer not reconciling) are **recorded but don't fail the run** in this version (agreed scope cut, see KAN-13).
