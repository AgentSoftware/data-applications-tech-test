# Working plan with Codex

Initial prompt (excerpt, verbatim)

> I want us to begin investigation, then see what the ask is then implement solution and finally submit after testing and ensuring everything is done using best practices of data engineer and swenginering practices in general.

Codex read TASK.md and profiled the gzip before choosing a design. No custom skills or agent instructions.

1. Render the untouched chart with a non-default namespace. Record review before editing.
2. Reconcile the sample against its footer. The first JSON loop crashed on line 1144. A tolerant scan found three parse failures and 476 repeated self links. Compare deduplicated counts by category and check company IDs against links.
3. Build an in-memory graph and precompute responses. Use tiny graphs to test ambiguous paths and independently cross-check the sample. Publish in one Postgres transaction.
4. Run the image and chart locally if possible. Verify an actual lookup and a reload. Record what fails.
5. Leave NOTES.md and final review to the candidate. No optional API.
