# Codex verification log

- Initial render with Helm 3.19 showed check-postgres, no POSTGRES_PASSWORD and an emptyDir for data. The first lint of the rewrite caught the obsolete HTTP test referencing the deleted service value. Removed it and repeated lint.
- Profiled 48,154 lines. Lines 1144, 27119 and 41356 failed to parse. The 476 repeated links had identical data. All 715 changed source numbers matched the company in links.self after normalization. Deduplication left 44,723 PSC rows, 2,935 statements and 16 exemptions. The PSC deficit is three. This does not establish which companies lost data.
- Inspected the raw records for 13985873 → 08657440 → 17221316. The middle company has two ceased individuals and a ceased edge to 14034519. The SQL lookup returned only the three active registrations across the chain. Turned this into a regression test.
- A different example, 15066975, has the same name at three levels under three registration links. Kept all three because names cannot establish identity.
- Docker Desktop image loaded into kind v0.30.0 (Kubernetes v1.34.0). Helm release check in namespace exercise provisioned its claim and the job published 29,125 rows. 2,921 documents carried warnings and 5,962 had no named individuals.
- Compared count and MD5 of ordered company numbers plus JSONB text. Inserted a stale row and ran a second Job. The extra row disappeared. Added a NOT VALID check constraint rejecting 13985873 and ran a third Job with retries disabled. COPY failed with CheckViolation. Removed the constraint. Initial, reloaded and post-failure results all had 29,125 rows and fingerprint 91eea6e0da56f475c6129794c684e874.
- Clean local clone caught an out-of-sync Chart.lock after removing the dependency condition. Regenerated the lock, rebuilt from the clean chart directory and diffed the rendered manifests against the deployed version. No changes. Local README run returned the same three-level document.

## Review with candidate — beneficial owners

Candidate prompt (excerpt)

> Ok lets go with A, include both and preserve their original type.

The initial PSC-only interpretation lost all 55 active individual beneficial owner registrations across 41 overseas entities. Added the source kind as type. Corporate beneficial owners often supply only a register name, so checked explicit UK names and tested foreign collisions. Compared with commit 43f893a by company, level, registration and name. All 32,068 previous placements remained. Added 55 direct and 11 indirect placements across 48 companies. The updated dry run has 5,914 empty results and 2,878 with warnings.

Two in-memory experiments exposed false passes in the original five tests. Shifting the level keys for 13985873 and cutting off all results beyond level 2 both passed. Added exact level assertions and a level 19 check on 02401056. Both deliberate errors are now caught. Seven tests pass on the unmodified implementation. The earlier database fingerprint predates the new response format.

## Registration identity

Candidate decision: “keep every distinct registration”. Added three tests covering identical input rows alongside a different link for the same name, the same name at three levels, and two paths to one registration. All ten tests passed. The existing pipeline already used registration links for identity.

## Multiple control levels

Candidate prompt: “Ok lets go with B with the three safeguards you mentioned. Make the changes, update the tests and then lets move on to the next decision.”

Return a registration once per level and stop a route before it repeats a company. Three tests failed under the previous shortest-path rule. All 12 passed after the change. A separate reverse traversal from individual registrations down the same graph matched all 32,595 appearances by company, level, link, name and type, with no duplicates within a level. This adds 461 appearances across 192 companies. The full-register cost of exploring all paths remains untested.

## Incomplete ownership

Candidate request: “go with A with the additional is_complete field and distinguish between no controllers and unidentified controllers.”

Checked the source spelling of the no-controller statement and its partnership variant. Four active declarations conflict with listed controllers. Preserve those relationships and flag the conflict. Verified 07694325 (declared none), 08159099 (unidentified) and 10319933 (conflict). All 15 tests passed. Compared all 29,125 responses with 4ae87bd. Every levels object matched. 1,342 companies had an uncontradicted declaration and 3,226 had warnings, including 375 with named people. Completeness covers known gaps in parsed data.

## Damaged records

Candidate selected B, keep valid results and flag damaged records. All three damaged lines had matching company numbers and self links. Compared with d0732a6, the same people remain at every level. Two previously absent companies now appear, bringing the count to 29,127. An initial check expecting three warnings found four because 13613701 inherits the warning via its ownership chain. Added that case to the sample test.

## Malformed record limits

The candidate chose both limits and raised the need to notify engineers so they can investigate with the source provider. For reconciled data, finish the report and emit a structured event before deciding whether to publish. The supplied sample produced a warning (3 out of 47,677). Overriding the count limit to 2 produced an error after all 29,127 companies were processed. Tested equality and independent breaches of both limits. All 19 tests passed. External notification delivery is outside the sample deployment.

## UK registration labels

Candidate request: “standardise the known UK variations and flag anything ambiguous for investigation.” Compared against 53fb261. The expanded allowlist added 18 corporate relationships and 24 registration appearances across 16 companies, including 11 previously empty results. No previous placements disappeared. 204 corporate records with usable numbers still had foreign or uncertain registers. All 21 tests passed, including UK variants, spelling errors, foreign number collisions and the real links for 14681724 and NI027153.

## Short corporate registration numbers

Candidate instruction: “verify the official numbering conventions first and only correct what we can confidently confirm.”

Checked [Companies House URI guidance, pages 3 and 7](https://assets.publishing.service.gov.uk/media/5d08c0f340f0b6094a379078/uniformResourceIdentifiersCustomerGuide.pdf) and the [government identifier format](https://assets.publishing.service.gov.uk/government/uploads/system/uploads/attachment_data/file/862971/cjs-data-standards-catalogue-6.pdf#page=136). Cross-checked the 10 distinct target IDs for the 12 newly resolved links against Companies House. The sample includes both the former and current John Menzies names. Name checks were manual corroboration only. The pipeline reads only the snapshot.

- [SL032751](https://find-and-update.company-information.service.gov.uk/company/SL032751), [SL024106](https://find-and-update.company-information.service.gov.uk/company/SL024106), [SL011437](https://find-and-update.company-information.service.gov.uk/company/SL011437), [SL027526](https://find-and-update.company-information.service.gov.uk/company/SL027526), [SL032673](https://find-and-update.company-information.service.gov.uk/company/SL032673), [SL032294](https://find-and-update.company-information.service.gov.uk/company/SL032294)
- [SC034970](https://find-and-update.company-information.service.gov.uk/company/SC034970), [SC002042](https://find-and-update.company-information.service.gov.uk/company/SC002042), [NI043691](https://find-and-update.company-information.service.gov.uk/company/NI043691), [ZC000202](https://find-and-update.company-information.service.gov.uk/company/ZC000202)

13 UK numbers were formatted. SC019230 was absent from the sample so its link remains unresolved. Against 085636d, 80 additional registration appearances across 37 companies, none lost. All 23 tests passed and data/ was unchanged from upstream.

## Final response and deployment

Candidate selected B, include the requested company number and the company on each registration. Checked all 32,699 appearances against the parsed source company and the number in the registration link. Removing just the new fields reproduced the output of eb32916 for all 29,127 companies. All 23 tests and Ruff passed.

Built the final image, linted with Helm 3.19 and installed into a fresh kind cluster in namespace exercise. A first shell invocation omitted the chart variable, corrected before installation. The Job published 29,127 rows. Compared every Postgres JSONB response to the Python result. Inserted a stale row and reran, then forced a COPY failure with a constraint rejecting 13985873. The ordered database exports after reload and after rollback each matched the initial export byte for byte. Deleted the disposable cluster.

## Final review and optional next-week exercise

The mixed-branch regression failed before the fix. A direct person hid an unresolved loop on another branch. We now trace backwards from known outcomes before collecting people, so the loop warning reaches the caller. The same test checks that a loop with a valid exit to a person stays complete.

24 tests passed in a fresh copy. Ruff, the local README database run, Helm dependency build and strict lint passed. Deployed image 0.2.1 to a new kind cluster and ran a Job from the CronJob template. All 29,127 database responses matched the local output and the previous sample export. A reverse walk over the graph matched all 32,699 registration appearances. 111 companies had unresolved chains. Repeated the stale-row and forced COPY failure checks and compared the exports byte for byte. Both passed.

For the optional next-week check, ran the CLI with synthetic full snapshots in a separate disposable PostgreSQL database.

- 29 October: A was controlled by B, with Ada registered on B. C and D each had a person.
- 5 November: Ada ceased and Bo replaced her. Both B's direct and A's indirect result changed to Bo. C disappeared from the source and lost its row. D had only a ceased registration and kept an empty row.
- Replaying 5 November gave identical results. A 12 November file with incorrect footer totals failed validation and left 5 November intact.

The test exercised full replacement via `--input`. The sample chart still uses the bundled file. It does not fetch weekly snapshots.

## Follow-up after submission

After comparing test coverage with the other public PRs, I asked Codex to add protection against older snapshots and lightweight run auditing. Same-date retries stay valid. The date check runs under the writer lock, including on upgrade from a database with no audit history. The run history stores counts and failure categories without copying rejected personal details.

Codex ran all 24 existing tests and five new PostgreSQL tests on PostgreSQL 16.10. All passed, including a failed COPY followed by a valid earlier date than the failed attempt. The CLI and a replay from image 0.2.2 each published 29,127 rows. The first audit row showed 476 duplicates and three malformed records. Ruff and strict Helm lint passed. The new image ran directly against PostgreSQL, with the earlier kind deployment check recorded above.
