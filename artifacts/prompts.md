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
