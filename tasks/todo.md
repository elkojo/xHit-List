# xHit overhaul: plan

Status: approved 2026-12-30. Phases 1 and 2 are built; phase 3 is under way.

## Decisions (interview, 2026-12-30)

| Topic | Decision |
|---|---|
| Each run | 30 new entries: up to 10 build ideas, the rest small repos |
| Rolling top 30 | Kept as its own page (`HITLIST.md`), ideas only |
| Repo use | Contribute or build on, fork or take over, use it myself |
| Repo scope | My themes; a repo does not have to threaten an incumbent |
| Themes | Privacy, self-hosted, decentralised, Bitcoin, Nostr, de-Googled Android, civic and open data, local AI, engineering and chemical engineering, payments and stablecoins |
| Repo size | Under 150 stars (floor of 5, to skip empty projects) |
| AI-built repos | Allowed, labelled, commit counts earn nothing, outside proof required |
| Running it | Weekly Claude cloud run that opens a PR, plus `/xhit` on demand |
| Backlog | Best 500 or so of the 18,943 unjudged signals, once |

## What the research measured

- 107 harvest files, 170,932 rows, 18,943 unique URLs: about 90% repeats.
- 919 new signals in the last 7 days, 46k to 96k tokens to read.
- Two triage passes gave 11 ideas. None since 2026-09-13.
- 6 of 671 harvested GitHub repos had under 200 stars.
- 684 active repos with 10 to 300 stars in 18 topics; 354 passed basic checks.
- 52 of those 684 average over 20 commits a day, so commit volume is not a quality signal.
- GitHub returned no star dates for any of the 684, so growth needs our own nightly counts.
- Chemical engineering is a thin pool (39 repos on its main topic): expect it to run low.
- Repos can answer ideas: `drumandbytes/delistd` overlaps `self-hosted-sar-engine`.

## Phase 1: collection (no model, one PR)

- [x] Fast-forward local `main` (106 commits behind), then branch
- [x] `harvest.py`: store only URLs not seen before; leave old candidate files alone
- [x] `harvest/themes.yml`: topics, search terms and per-theme limits
- [x] `harvest/scout.py`: nightly small-repo search, basic checks, star count snapshot
      Checks: open licence, active in 90 days, not archived, 3+ outside people in issues or PRs.
      Drop: link lists, course material, mirrors, company SDKs, malware tooling.
- [x] `harvest/shortlist.py`: cut each run to about 250 signals and 160 repos
- [x] Add the scout step to the nightly workflow
- [x] Four sources had stopped returning anything. Two only had bad queries and are
      repaired (`hn-price-increase`, `hn-digital-sovereignty`); two are retired
      (`hn-deprecated-api`, `discourse-obsidian`)

## Phase 2: judging and output (same PR)

- [x] `repos/<owner>--<name>.yml` plus `schema/repo.schema.json`
- [x] `rubric/REPOS.md`: potential, opening for you, usability, outside proof, against effort and risk.
      Each repo gets one verdict: use, contribute, or take over, with a concrete first step.
- [x] Match every repo to live ideas and flag "someone already started this"
- [x] `editions/2026-W53_R00.md`, generated; a second run in the same week becomes `_R01`
- [x] Limits: 4 repos per theme, 3 for local AI; a repo returns only if it changed materially
- [x] `.claude/skills/xhit/SKILL.md`: the `/xhit` command, also used by the cloud run
- [x] Extend `render.py` and `validate.py`; update `CLAUDE.md` and `AGENTS.md` to match

## Phase 3: first run and schedule

- [x] First `/xhit`: backlog 500 plus the newest repos, giving the first 30 (separate PR)
- [x] Re-score the 11 current ideas (over 30 days old); check SmartThings, whose October date has passed
- [x] Create the weekly cloud run: Sunday 18:00 Prague time, opens a PR, never pushes to `main`
- [ ] Give it its own environment with the network list in `SETUP.md` (only possible on claude.ai)
- [ ] After both PRs are merged: trigger it by hand and confirm the PR appears

## Verification

- [x] Harvest twice in a row: the second run adds close to zero rows (135, then 0)
- [x] Scout finishes in about a minute and every survivor meets the checks (39s a slice)
- [x] `render.py` is repeatable; `validate.py` passes, and fails on a broken repo file
- [x] The first edition has 30 entries, no repeats, every link opens
- [ ] Record the Pro usage of the first run and adjust the shortlist size

## Risks

- Fewer than 10 ideas will usually pass (about 6 a week). Repos fill the gap; the evidence bar stays.
- Star growth means nothing for the first 4 weeks or so. It is shown, not scored, until then.
- Cloud scheduled tasks are a research preview, and their behaviour may change.

## Review: phases 1 and 2

- A harvest stored 135 rows where it used to store about 1,540. A second run stored 0.
- The scout pool holds 888 small repos. All five slices ran with no failed calls.
- Eleven deliberate breakages (bad verdict, unknown theme, repeated entry, hand-edited
  page and so on) were each caught with a clear message.
- The shortlist first let company plugins crowd out the payments theme. The filter is
  wider and the list is twice as long (160 repos, about 12,000 tokens).
- Not tested yet: the changed nightly workflow has not run on GitHub.

## Review: phase 3, first edition

- `2026-W53_R00`: 8 ideas and 22 repos, all ten themes. Verdicts: 10 use, 8 contribute,
  4 take over. 13 more judged repos wait for the next edition.
- One old idea is buried: `offline-screen-translator` already exists as an open app on F-Droid.
  `self-hosted-sar-engine` lost a point because `drumandbytes/delistd` does most of it.
- Links: 178 cited. 162 opened directly and 11 forum threads through their API. Two EU laws
  were read in full, and two forum threads that refuse scripts are in our own harvest. One
  post no longer exists and is marked as deleted.
- Reading the claims a second time changed about 20 of them. The largest: OpenCaseLaw moves
  to ETH Zurich and the University of Basel in January 2027.
- Reading size: about 52,000 tokens of signals for the backlog, 24,000 for a normal week,
  12,000 for the repo list, and about 1,000 per repo opened.
- Claude's cloud reaches GitHub only for the attached repo, so a scheduled run could not have
  judged any repo. The nightly workflow now saves notes that it reads instead.
- The shortlist skipped everything harvested on the day of an edition. Fixed.
