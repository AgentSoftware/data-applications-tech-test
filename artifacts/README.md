# Artifacts

What I produced along the way, and how Claude Code was directed and checked. The files are kept as they were used, not tidied up.

| File | What it is | Who made it |
|---|---|---|
| [`prompts.md`](prompts.md) | **Start here.** For each ticket: the prompt, what Claude produced, and where I corrected, rejected or redirected it. | Claude drafted the entries as we went; the corrections recorded in them are mine |
| [`planning/plan.md`](planning/plan.md), [`planning/jira-import.csv`](planning/jira-import.csv) | The first 18-task plan (about 7h 50m), kept as it was. I cut it to 13 tasks (about 4h 30m); that version is in Jira as KAN-4 to KAN-20. | Claude, from `TASK.md`; I made the cuts |
| [`spec.md`](spec.md) | Domain rules: what counts as a person, what "current" means, how registration numbers are matched, what happens to chains that can't be followed. Each rule says whether I decided it or accepted Claude's default. | Claude proposed options; I chose |
| [`data-profile.md`](data-profile.md), [`data-profile.json`](data-profile.json) | Profile of the sample snapshot that the spec is based on. Reproduce it with `python scripts/profile_snapshot.py > artifacts/data-profile.json`. | Claude's script; it implements the rules separately from the pipeline, so the two can check each other |
| [`hand-trace.md`](hand-trace.md) | Two companies traced by hand from the raw file with `jq`, then compared with the pipeline. It found a real bug (one person listed twice). | Claude wrote the steps; I ran them and filled in the results |

## Elsewhere in the repo

- [`../CLAUDE.md`](../CLAUDE.md): the agent instructions Claude Code worked under (hard rules, data quality, working style). It sits at the repo root because Claude Code reads it from there.
- [`../REVIEW.md`](../REVIEW.md): the review of the Helm chart as received (Part 2), and what was changed for each finding.
- [`../NOTES.md`](../NOTES.md): my write-up, written by me. Claude suggested points and checked my facts afterwards (see `prompts.md`).
- Commit messages carry the Jira key (`KAN-N`), so `git log` maps each change to its ticket.

No secrets are stored here. Database credentials only exist in a Kubernetes Secret, created when you deploy (see the README).
