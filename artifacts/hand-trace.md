# Hand trace: checking the pipeline against the raw data (KAN-14)

**Purpose.** The pipeline was written with AI. This trace checks its answer for two real companies using only the raw snapshot and `jq`, with no pipeline code. The steps were written by Claude; **the trace is run and the results filled in by me.**

**Rule.** Work out each answer from the raw file first (steps 1–3). Only then look at the pipeline's output (step 4).

## Setup

Run these from the repo root:

```sh
F=data/persons-with-significant-control-snapshot-2026-10-29-sample.txt.gz

# Every record registered against one company. The jq does three things:
#   fromjson?  skips the 3 truncated lines, which would otherwise stop jq
#   cn         tidies company numbers the way the data needs: strip spaces, uppercase,
#              zero-pad all-digit numbers to 8
#   the output shows only the fields that matter for the trace
psc() {
  gzcat "$F" | jq -Rc --arg c "$1" '
    def cn: gsub("\\s";"") | ascii_upcase | if test("^[0-9]+$") then ("0000000" + .)[-8:] else . end;
    fromjson? | select((.company_number // "") | cn == $c) | .data
    | {kind, name, notified_on, ceased_on, ceased,
       reg: .identification.registration_number, country: .identification.country_registered}'
}
```

**Rules to apply by hand** (from `artifacts/spec.md`):
- **Current:** a record counts only if it has no `ceased_on` and isn't `ceased: true`.
- **Persons:** `individual-…`, `individual-beneficial-owner` and `super-secure-…`.
- **Corporate PSCs:** a `corporate-entity-person-with-significant-control` record is followed to the company in `reg`:
  - tidy the number by eye: strip spaces, uppercase, zero-pad digits to 8
  - follow it only if `country` is UK, or blank or N/A
- **Repeated lines:** the same record can appear twice in the file (476 repeated records). Count it once.
- **Same person:** match on name without title + birth month/year. Each person appears once, at the lowest level.

---

## Trace 1: `09848973` (a plain chain)

### Step 1: level 0
```sh
psc 09848973
```

| | Found |
|---|---|
| Current persons | |
| Ceased (excluded) | |
| Current corporate PSCs (reg → tidied number) | |

{"kind":"individual-person-with-significant-control","name":"Mr Georgia Ferdinand Pinoby","notified_on":"2016-05-01","ceased_on":"2023-10-18","ceased":null,"reg":null,"country":null}
{"kind":"corporate-entity-person-with-significant-control","name":"The 3r Holdings Limited","notified_on":"2023-10-18","ceased_on":null,"ceased":null,"reg":"10533835","country":"United Kingdom"}
{"kind":"individual-person-with-significant-control","name":"Mr Georgia Pinoby","notified_on":"2025-08-22","ceased_on":null,"ceased":null,"reg":null,"country":null}
{"kind":"individual-person-with-significant-control","name":"Mr Mihael Mace","notified_on":"2025-08-22","ceased_on":"2026-02-01","ceased":null,"reg":null,"country":null}

### Step 2: level 1
Run `psc <number>` for each corporate PSC from step 1.

| Company | Current persons | Current corporate PSCs (reg → tidied number) |
|---|---|---|
| | | |

{"kind":"corporate-entity-person-with-significant-control","name":"The 3r Group Limited","notified_on":"2023-09-29","ceased_on":null,"ceased":null,"reg":"14971596","country":"England"}
{"kind":"individual-person-with-significant-control","name":"Mr Mihael Mace","notified_on":"2016-12-20","ceased_on":"2023-09-29","ceased":null,"reg":null,"country":null}
{"kind":"individual-person-with-significant-control","name":"Mr Georgia Ferdinand Pinoby","notified_on":"2016-12-20","ceased_on":"2023-09-29","ceased":null,"reg":null,"country":null}
{"kind":"individual-person-with-significant-control","name":"Mr Nurbanu Kinnonmore Poliak","notified_on":"2016-12-20","ceased_on":"2019-10-28","ceased":null,"reg":null,"country":null}
{"kind":"individual-person-with-significant-control","name":"Mr Mihael Mace","notified_on":"2025-08-22","ceased_on":null,"ceased":null,"reg":null,"country":null}
{"kind":"individual-person-with-significant-control","name":"Mr Georgia Pinoby","notified_on":"2025-08-22","ceased_on":null,"ceased":null,"reg":null,"country":null}

### Step 3: level 2 and above
Repeat until there are no corporate PSCs left to follow.

| Level | Company | Current persons | Corporate PSCs / where the chain stops |
|---|---|---|---|
| | | | |

{"kind":"individual-person-with-significant-control","name":"Mr Georgia Ferdinand Pinoby","notified_on":"2023-06-30","ceased_on":null,"ceased":null,"reg":null,"country":null}
{"kind":"individual-person-with-significant-control","name":"Mr Mihael Mace","notified_on":"2023-06-30","ceased_on":null,"ceased":null,"reg":null,"country":null}

### Step 4: compare with the pipeline
```sh
jq -c 'select(.company_number=="09848973") | .levels[]
       | {level, persons: [.persons[].name], via: [.persons[].via[].company_number],
          unresolved: [.unresolved[] | {name, reason}]}' output/company_psc.jsonl
# or, from Postgres after a --database-url run:
psql -d psc_pipeline_dev -c "SELECT jsonb_pretty(payload) FROM company_psc WHERE company_number = '09848973'"
```

{"level":0,"persons":["Mr Georgia Pinoby"],"via":["09848973"],"unresolved":[]}
{"level":1,"persons":["Mr Mihael Mace"],"via":["10533835"],"unresolved":[]}

**Matches?** ☑ yes ☐ no

**Differences and explanation:** at first it **didn't match**: the pipeline listed "Mr Georgia Ferdinand Pinoby" at level 2, the same person as "Mr Georgia Pinoby" at level 0 (same birth month, 10/1973; one record leaves out the middle name). That was a bug: the identity rule included the middle name. It's fixed (compatible middle names count as one person), and the output above is from the fixed pipeline. Georgia Pinoby at level 1 and Mihael Mace at level 2 are also in the raw data but correctly left out: each person appears once, at the lowest level.

---

## Trace 2: `02907123` (an ownership cycle)

Same steps. Also note **where the chain loops back** to a company already visited. The pipeline should stop there, not go round again, and should set `"cycle_detected": true`.

### Steps 1–3

| Level | Company | Current persons | Current corporate PSCs (reg → tidied number) | Already visited? |
|---|---|---|---|---|
| 0 | 02907123 | none | Bancroft Group Limited 06341584; Teem Group Limited 07370176 | |
| 1 | 06341584 | Mr Tomkaford Florentino | Teem Group Limited 07370176 | yes (level 1) |
| 1 | 07370176 | none | Bancroft Sip Trustees Limited 06340948 | |
| 2 | 06340948 | Mr Arvo Durrihy | Teem Group Limited 07370176 | **yes: the cycle** (07370176 ↔ 06340948) |

{"kind":"corporate-entity-person-with-significant-control","name":"Bancroft Group Limited","notified_on":"2016-04-06","ceased_on":null,"ceased":null,"reg":"06341584","country":"England"}
{"kind":"corporate-entity-person-with-significant-control","name":"Teem Group Limited","notified_on":"2016-04-06","ceased_on":null,"ceased":null,"reg":"07370176","country":"England"}

### Step 4: compare with the pipeline
```sh
jq -c 'select(.company_number=="02907123") | {cycle_detected,
       levels: [.levels[] | {level, persons: [.persons[].name], paths: [.persons[].path]}]}' output/company_psc.jsonl
```

{"cycle_detected":true,"levels":[{"level":1,"persons":["Mr Tomkaford Florentino"],"paths":[["02907123","06341584"]]},{"level":2,"persons":["Mr Arvo Durrihy"],"paths":[["02907123","07370176","06340948"]]}]}

**Matches?** ☑ yes ☐ no

**Differences and explanation:**

---

## Conclusion

Pipeline's answer matched the trace for both companies. The trace uncovered something that the tests didn't cover - middle names were treated as different pscs when the first name, last name, birth month and year, company were the same. A new rule has been added to  merge duplicate pscs where middle names are omitted in one case and present in the other. Differing middle names are retained as separate pscs. Each hand run test took approx 1 second to resolve.
