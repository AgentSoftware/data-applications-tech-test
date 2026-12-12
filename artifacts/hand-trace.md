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

### Step 2: level 1
Run `psc <number>` for each corporate PSC from step 1.

| Company | Current persons | Current corporate PSCs (reg → tidied number) |
|---|---|---|
| | | |

### Step 3: level 2 and above
Repeat until there are no corporate PSCs left to follow.

| Level | Company | Current persons | Corporate PSCs / where the chain stops |
|---|---|---|---|
| | | | |

### Step 4: compare with the pipeline
```sh
jq -c 'select(.company_number=="09848973") | .levels[]
       | {level, persons: [.persons[].name], via: [.persons[].via[].company_number],
          unresolved: [.unresolved[] | {name, reason}]}' output/company_psc.jsonl
# or, from Postgres after a --database-url run:
psql -d psc_pipeline_dev -c "SELECT jsonb_pretty(payload) FROM company_psc WHERE company_number = '09848973'"
```

**Matches?** ☐ yes ☐ no

**Differences and explanation:**

---

## Trace 2: `02907123` (an ownership cycle)

Same steps. Also note **where the chain loops back** to a company already visited. The pipeline should stop there, not go round again, and should set `"cycle_detected": true`.

### Steps 1–3

| Level | Company | Current persons | Current corporate PSCs (reg → tidied number) | Already visited? |
|---|---|---|---|---|
| 0 | 02907123 | | | |
| | | | | |

### Step 4: compare with the pipeline
```sh
jq -c 'select(.company_number=="02907123") | {cycle_detected,
       levels: [.levels[] | {level, persons: [.persons[].name], paths: [.persons[].path]}]}' output/company_psc.jsonl
```

**Matches?** ☐ yes ☐ no

**Differences and explanation:**

---

## Conclusion

*To fill in. Did the pipeline's answer match your trace for both companies? Did the trace show anything the tests don't cover? How long did it take?*
