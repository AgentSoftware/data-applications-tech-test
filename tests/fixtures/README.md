# `mini-snapshot-2026-10-29.txt`

A 14-line snapshot in the Companies House format, used by `tests/test_e2e.py` to run the real CLI end to end. It's plain text rather than gzip so it can be read in review. Each line exercises one rule:

| Line | Record | Tests |
|---:|---|---|
| 1 | ZZ000001: Ada (individual) | level 0 |
| 2 | `" zz000001 "`: corporate PSC → ZZ000002 | dirty company number is normalised (fixed) |
| 3 | ZZ000002: Bo | level 1 |
| 4 | ZZ000002: corporate PSC → `zz000003` | dirty registration number is normalised before matching |
| 5 | ZZ000003: Cy | level 2 (the TASK.md Ada/Bo/Cy example) |
| 6 | ZZ000003: Lux Holdings SARL, Luxembourg | can't be followed: `foreign_registration`, shown at level 2 |
| 7 | ZZ000001: Old Owner, `ceased_on` 2019 | ceased, so excluded |
| 8 | repeat of line 3 | `repeated_identical_record`, dropped |
| 9 | truncated record | `invalid_json`, quarantined |
| 10–11 | ZZ000004 ↔ ZZ000005 | ownership cycle: ends, flagged `cycle_detected` |
| 12 | ZZ000005: Dee | level 1 for ZZ000004, despite the cycle |
| 13 | ZZ000006: statement only | record with no levels, plus the statement |
| 14 | trailer: 11 PSCs, 1 statement, 0 exemptions | reconciles: 10 accepted + 1 quarantined |
