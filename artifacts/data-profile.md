# Data profile: PSC snapshot sample, 2026-10-29

Produced by `scripts/profile_snapshot.py`. The full numbers are in `data-profile.json`, so everything here can be reproduced:

```
python scripts/profile_snapshot.py > artifacts/data-profile.json
```

## The file

| | |
|---|---|
| Lines | 48,154 (gzip, JSON lines) |
| Invalid JSON | **3**: lines 1144, 27119, 41356. All three are **truncated** mid-record, at 840, 1142 and 1172 characters. Parsing leniently (`json.loads(strict=False)`) doesn't recover them, so they can't be fixed. |
| Trailer | 1 `totals#persons-of-significant-control-snapshot` record with no `company_number`. It isn't a PSC: it carries the publisher's own totals. |
| Repeated identical records | **476** registration records appear twice. Each pair has the same `links.self` (company + PSC registration ID), the same `etag` and identical content, so these are **the same record repeated, not duplicate people**. The copies are never adjacent (a median of about 9,000 lines apart). None conflict. |
| Companies | 29,581 raw company numbers; **29,125** after normalising. |

### Reconciling with the trailer

The trailer's totals can be checked exactly, which proves nothing else was lost:

| | Trailer | Found |
|---|---|---|
| PSCs | 44,726 | 44,723 unique + 3 truncated = **44,726** ✅ |
| Statements | 2,935 | 2,935 unique (after removing 41 duplicates) ✅ |
| Exemptions | 16 | 16 ✅ |

## Record kinds (unique records)

| Kind | Unique | Current | Ceased |
|---|---:|---:|---:|
| individual-person-with-significant-control | 32,791 | 25,568 | 7,223 |
| corporate-entity-person-with-significant-control | 11,680 | 8,637 | 3,043 |
| persons-with-significant-control-statement | 2,935 | 1,539 | 1,396 |
| legal-person-person-with-significant-control | 105 | 64 | 41 |
| individual-beneficial-owner | 63 | 55 | 8 |
| corporate-entity-beneficial-owner | 47 | 36 | 11 |
| super-secure-person-with-significant-control | 37 | 33 | 4 |
| exemptions | 16 | 16 | 0 |

"Current" means no `ceased_on` value and `ceased` not set to true. Super-secure records carry a `ceased` boolean as well as `ceased_on`.

## Company numbers are dirty

715 records have a company number that changes when normalised:
- **Whitespace:** 485 have leading or trailing spaces (`" 01234567"`, `"01234567  "`).
- **Lowercase prefixes:** 49 (`sc123456`, `oc123456`, `ni123456`).
- **Lost leading zeros:** 181 (`1234567`, `123456`).

The normalisation rule: trim, uppercase, zero-pad an all-digit number to 8, and zero-pad a 2-letter prefix plus digits to prefix + 6 digits. It applies both to `company_number` and to corporate PSCs' `identification.registration_number`.

## Corporate PSCs: can the chain be followed?

8,637 corporate PSCs are current. Classifying each one by registration number and jurisdiction (from `country_registered`, `place_registered` and `legal_authority`):

| Outcome | Count | Meaning |
|---|---:|---|
| followable | 7,890 | UK registration, and the normalised number is a company in the snapshot |
| followable_on_number_only | 1 | Jurisdiction blank or N/A, but the number matches a company in the snapshot |
| foreign_registration | 300 | Registered outside the UK, e.g. Luxembourg, Jersey, Delaware |
| no_registration_number | 236 | No registration number to follow |
| not_in_snapshot | 180 | Looks UK, but the company isn't in the sample (e.g. a listed PLC with no PSCs of its own) |
| **foreign_number_collision** | **30** | A Delaware, Nevada or New York number that **happens to equal an unrelated UK company number**. Matching on the number alone would follow these to the wrong company. |

The jurisdiction fields are free text, with more than 30 spellings of the UK: "England", "UK", "Gbr", "Gb-Eng", "Companies House", "Registrar of Companies for England and Wales" and so on. The classifier matches UK words, and treats blank or N/A as unknown rather than foreign.

## Ownership graph

| | |
|---|---|
| Companies with at least one followable corporate PSC | 7,208 |
| Deepest chain above a company | **22 levels** |
| Chains deeper than 10 levels | 341 companies |
| Companies in an ownership cycle | **137** |
| Companies that list themselves as their own PSC | 19 |

## People: identity across companies

There's no reliable person ID in the snapshot. The data README says each person keeps the same fake name and birth date wherever they appear. On name (without title) + birth month/year, **470** individuals appear at more than one company. The key leaves out the title, because 61 people appear both with and without one ("Mr X" and "X"). A missing middle name matches a present one ("Georgia Pinoby" = "Georgia Ferdinand Pinoby"), a rule added after the KAN-14 hand trace; no name in the sample has a blank middle name alongside two different named ones, so the rule is never ambiguous here.

Keys available on a record, and what each one actually identifies:

| Key | Identifies | Verdict |
|---|---|---|
| `links.self` | One registration (company + PSC ID) | The **record**, not the person. Used to find repeated records |
| `etag` | One version of a record's content | Confirms identical repeats only |
| `links.persons_with_significant_control.notifications` | Looks like a person ID | **Unreliable:** missing on about 15% of individuals, shared across companies for only 196 people, and inconsistent within a company (below) |
| `identity_verification_details.preferred_name` | Verified name | On only about 2,900 records, and it's a name, not an ID |
| Name + birth month/year | The person, in practice | **Best available**, and used as the identity key |

### The same person registered more than once at one company

**50** cases where the same name + birth month/year has two **separate** current registrations, with different `links.self` values, at the same company:
- **Control natures:** in 38 cases the `natures_of_control` differ. For example, one record holds the shareholding and the other the right to appoint directors, or one is an "as firm" or "as trust" capacity. They look like separate notifications for one person that were never combined.
- **Notifications IDs:** 15 pairs share the ID and 13 have *different* IDs. In 22, one side is missing it. This is why the ID can't be used to identify people.

The spec merges these into one person and keeps every control nature (spec section 5).

## Smaller issues (warnings, not blockers)

| Issue | Count | Handling |
|---|---:|---|
| `ceased_on` before `notified_on` | 107 | All are ceased, so excluded anyway; counted |
| `ceased_on` as a datetime (`2026-09-22T00:00:00Z`) | 4 | Super-secure records only; normalised to a date |
| Current individual with no date of birth | 15 | Kept; can't be matched across companies, see spec |
| Current individual with no `natures_of_control` | 10 | Kept; counted |
| `notified_on` after the snapshot date (2026-12-31) | 1 | Kept and flagged, see spec |
| Same person, more than one current registration at one company | 50 | Merged into one person, keeping every control nature, see spec |

## Statements

1,539 current statements. The most common are `no-individual-or-entity-with-signficant-control` (the misspelling is Companies House's own), `steps-to-find-psc-not-yet-completed` and `psc-exists-but-not-identified`. They explain why a company might have no persons, so they belong in the response as context, not as persons.
