# Prompt and decision log

Key prompts given to Claude Code, and where I stepped in to correct, reject or redirect what it produced. This is a working log, not a tidy one.

<!-- Add to this as you go. For each entry: what I asked, what the AI produced, and what I kept, changed or rejected and why. -->

## Planning (KAN-4)

**Prompt:** asked Claude Code to read `README.md` and `TASK.md` and plan the work in Jira.

**What it produced:**
- A quick profile of the sample data: malformed lines, a totals trailer record, about 11.8k ceased records, and inconsistent corporate registration numbers.
- A first-pass list of candidate chart problems.
- An 18-task plan with estimates (`planning/plan.md`, `planning/jira-import.csv`).

**Where I stepped in:**
- **Estimates:** the first plan came to about 7h 50m against the brief's 3–4h limit. I asked about the trade-offs of tightening it and chose a 13-task version of about 4h 30m. The cuts:
  - merged tickets
  - data quality thresholds are reported but don't fail the run
  - only the high-severity chart problems get fixed
- **Hand traces:** the plan said to hand-trace "3 real companies". I asked whether the brief said that. It didn't: the number was the AI's own, so I made it my call (1–2) in KAN-14.
- **Created in Jira:** the tightened plan, as KAN-4 to KAN-20.

## Setup (KAN-8)

**Prompt:** asked Claude Code to start KAN-8 on my fork.

**What it produced:**
- The branch `feat/psc-pipeline`.
- The Python skeleton: a CLI with env-var fallbacks that match the chart's config, and smoke tests.
- `CLAUDE.md`, with rules: never touch `data/`, never write `NOTES.md`, commit the review before changing the chart, run the tests before claiming done.

## Data profile and spec (KAN-9)

**Prompt:** asked Claude Code to start KAN-9.

**What it did:**
- Profiled the data with throwaway checks first, then wrote `scripts/profile_snapshot.py` so the numbers can be reproduced (`data-profile.json`).
- Put four domain decisions to me as options, each with a recommendation.

**Where I stepped in:**
- **What counts as a person.** I didn't accept the recommendation straight away: I asked what TASK.md and README.md actually say. The answer is nothing specific; the brief leaves it to the candidate ("what counts as a person… make a sensible call and say why"). The background ("the people behind a company") points to natural people. I then chose: natural people plus redacted super-secure persons, with legal persons and corporate beneficial owners shown as non-person controllers.
- **The other three decisions:** I chose to show chains that can't be followed in the response, to visit each company once with no depth cap, and to show each person once at the lowest level.

**AI errors caught along the way:**
- An ad-hoc check claimed 4,235 people appear at more than one company. The reproducible script showed **409**: the first check had grouped them incorrectly. Claude flagged the correction itself, but it's a reminder not to trust one-off numbers.
- Claude's first UK-jurisdiction check treated `Gbr`/`Gb-Eng` as foreign. Fixing it surfaced a real risk: **30 US registration numbers equal unrelated UK company numbers**, so matching on the number alone would follow chains to the wrong companies.
- Two "about" figures in the write-up (about 490 and about 400) were checked against the JSON and corrected to 485 and 341.
- **Duplicates.** I questioned whether the 476 "duplicate_identical" records were people who should be unique, and what keys could tell them apart. They turned out to be the same registration record repeated: identical `links.self`, `etag` and content. Following the question up surfaced a gap Claude had missed: **44 people registered twice at the same company with different control natures**. The spec would have silently kept one record of each pair. I approved merging them with the union of their control natures, and the label was renamed to `repeated_identical_record` so nobody else reads it as duplicate people.
