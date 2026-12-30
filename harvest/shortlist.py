#!/usr/bin/env python3
"""Cut everything collected since the last edition down to what one sitting can judge.

Writes .brief/signals.md and .brief/repos.md (local, not committed). Arithmetic and
word matching only: it decides what gets read, never what is good.

Usage:
    python3 harvest/shortlist.py              # since the last edition
    python3 harvest/shortlist.py --backlog    # everything ever collected, once
    python3 harvest/shortlist.py --notes      # save reading notes on the shortlisted repos
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harvest  # noqa: E402
import render  # noqa: E402
import scout  # noqa: E402

ROOT = render.ROOT
BRIEF = ROOT / ".brief"
SIGNALS, BACKLOG_SIGNALS, REPOS = 250, 500, 160
BODY = 90              # characters of each post shown; enough to know whether to open it
CHARS_PER_TOKEN = 2.4  # measured: links are expensive
STALLED_SEATS = 4      # per theme, or active repos would crowd out every take-over
RETURN_GROWTH = 2      # a listed repo is shown again once its stars multiply by this

# An incumbent closing a door, a rule forcing one open, or somebody asking for a tool.
DOOR = re.compile(
    r"shut(s|ting)? ?down|discontinu|sunset|end of (life|support)|deprecat|no longer|"
    r"price (increase|hike|rise)|rais(e|es|ing) prices|paywall|now (costs|charges)|"
    r"subscription|\bfees\b|licen[cs]e change|relicens|"
    r"\bban(s|ned)?\b|\bblock(s|ed|ing)?\b|restrict|lock(s|ed)? (out|in|down)|remov(es|ed|ing)|"
    r"mandat|directive|regulation|antitrust|\bDMA\b|\beIDAS\b|interoperab|monopol|"
    r"lawsuit|\bfined?\b|archived|unmaintained|abandon|forced|require(s|d)? (an? )?(account|app)",
    re.I,
)
ASK = re.compile(
    r"alternative to|is there (a|an|any)|looking for|replacement for|how do (you|i)|"
    r"recommend|\bwish\b|self-?hosted .*\?|open.source .*\?",
    re.I,
)
# Shopping, reviews and release notes use the same words and are never a signal.
CHATTER = re.compile(
    r"\breview\b|\bdeals?\b|lowest price|\bon sale\b|discount|% off|black friday|"
    r"cyber monday|gift guide|hands-on|\btrailer\b|\bseason \d|earnings|"
    r"who (is|wants to be) h(iring|ired)|models?\b.*\bdeprecated|\bAWS (Glue|Quick|Partner)|"
    r"now (supports|available)|general(ly)? availab|\d+\.\d+(\.\d+)? (released|is out)",
    re.I,
)
MAX_AGE_DAYS = 730     # a question nobody answered in 2014 is not this week's gap
GROUP_WEIGHT = {"mandate": 0.3, "enshittification": 0.2, "vacancy": 0.1, "pain": 0.1}


def last_edition_date() -> str:
    return max((e["date"] for e in render.load_editions()), default="")


# --------------------------------------------------------------------- signals


def load_signals(since: str) -> list[dict]:
    """Latest row per url, for urls new since that day or grown a lot since.

    The day itself counts as new. An edition is often made before that day's harvest
    lands, and those signals would otherwise never be read."""
    before: dict[str, int] = {}
    rows: dict[str, dict] = {}
    for path in sorted((ROOT / "candidates").glob("*.jsonl")):
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                url = row["url"]
                if path.stem < since:
                    before[url] = max(before.get(url, 0), harvest.engagement(row))
                elif harvest.worth_storing(row, before):
                    rows[url] = row
    return list(rows.values())


def pick_signals(rows: list[dict], limit: int) -> list[dict]:
    oldest = (date.today() - timedelta(days=MAX_AGE_DAYS)).isoformat()
    cited = {e["url"] for i in render.load_ideas() for e in i.get("evidence") or []}
    by_source: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        if row["url"] not in cited and (row["posted"] or oldest) >= oldest:
            by_source[row["source_id"]].append(row)

    ranked, silent_sources = [], set()
    for source, bucket in by_source.items():
        # Engagement only compares within a source: 31 likes on a small forum can
        # mean more than 300 points on Hacker News.
        bucket.sort(key=lambda r: r["score"] + 2 * r["comments"])
        silent = all(r["score"] + r["comments"] == 0 for r in bucket)
        if silent:
            silent_sources.add(source)
        for place, row in enumerate(bucket, 1):
            text = f"{row['title']} {row['body'][:300]}"
            weight = 0.3 if silent else place / len(bucket)
            weight += 0.6 * bool(DOOR.search(row["title"])) + 0.2 * bool(DOOR.search(text))
            weight += 0.4 * bool(ASK.search(text))
            weight += 0.3 * source.startswith("se-softwarerecs")
            weight -= 1.0 * bool(CHATTER.search(row["title"]))
            row["_weight"] = weight + GROUP_WEIGHT.get(row["group"], 0)
            ranked.append(row)

    per_source = max(6, limit // 25)
    taken: dict[str, int] = defaultdict(int)
    out = []
    for row in sorted(ranked, key=lambda r: (-r["_weight"], r["url"])):
        if len(out) == limit:
            break
        # News feeds publish the most and ask for the least: half the room.
        room = per_source // 2 if row["source_id"] in silent_sources else per_source
        if taken[row["source_id"]] < room:
            taken[row["source_id"]] += 1
            out.append(row)
    return out


def signal_line(row: dict) -> str:
    body = re.sub(r"\s+", " ", row["body"])[:BODY]
    if body.startswith("http"):  # a link post: the title already says it
        body = ""
    return (
        f"- {row['posted']} {row['source_id']} {row['score']}p/{row['comments']}c "
        f"**{row['title'][:110]}** {row['url']}" + (f"\n  {body}" if body else "")
    )


# ------------------------------------------------------------------------ repos


def strength(row: dict) -> float:
    """Reading order, not a verdict. Commit volume is left out on purpose."""
    fresh = (date.today() - timedelta(days=180)).isoformat()
    return (
        2 * math.log1p(row["outsiders"])
        + 0.7 * math.log1p(row["closed_issues"])
        + (row["releases"] > 0)
        + (row["last_release"] >= fresh)
        + 1.5 * math.log1p(row["asked_since_stall"])
    )


def pick_repos(limit: int) -> list[tuple[str, dict, str]]:
    """(theme, facts, note) for each repo worth a look, spread across the themes."""
    pool = scout.read(scout.POOL)
    listed = {r["repo"]: r for r in render.load_repos()}
    themes = yaml.safe_load(scout.THEMES.read_text())["themes"]

    supply = {t["id"]: sum(t["id"] in r["themes"] for r in pool.values()) for t in themes}
    by_theme: dict[str, list[tuple[dict, str]]] = defaultdict(list)
    for name, row in pool.items():
        note = ""
        if name in listed:
            before = listed[name]["facts"]["stars"]
            if row["stars"] < RETURN_GROWTH * max(before, 10):
                continue
            note = f"RETURNING, was {before} stars"
        known = [t for t in row["themes"] if t in supply]
        if known:
            # A repo in two themes counts for the scarcer one.
            by_theme[min(known, key=lambda t: supply[t])].append((row, note))

    seats = math.ceil(limit / len(themes))
    out = []
    for theme in themes:
        rows = sorted(by_theme[theme["id"]], key=lambda rn: -strength(rn[0]))
        stalled = [rn for rn in rows if rn[0]["stalled"]][:STALLED_SEATS]
        active = [rn for rn in rows if not rn[0]["stalled"]][: seats - len(stalled)]
        out += [(theme["id"], row, note) for row, note in active + stalled]
    return out


def repo_line(row: dict, note: str) -> str:
    flags = ["AI " + "+".join(row["ai_signals"])] if row["ai_signals"] else []
    if row["stalled"]:
        flags.append(f"STALLED {row['pushed']}, {row['asked_since_stall']} asked since")
    if note:
        flags.append(note)
    return (
        f"- {row['repo']} | {row['stars']} stars, {row['outsiders']} outsiders, "
        f"{row['open_issues']}/{row['closed_issues']} issues, {row['releases']} releases"
        f"{' | ' + '; '.join(flags) if flags else ''} | {row['description'][:120]}"
    )


# -------------------------------------------------------------------------- main


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backlog", action="store_true", help="read everything ever collected")
    ap.add_argument("--notes", action="store_true", help="read the repos, for runs that cannot")
    args = ap.parse_args()

    if args.notes:
        names = [row["repo"] for _, row, _ in pick_repos(REPOS)]
        done, due = scout.save_notes(names, scout.token(), date.today())
        print(f"{len(names)} shortlisted, {due} due, {done} read")
        return 0 if done or not due else 1

    since = "" if args.backlog else last_edition_date()
    if not since and not args.backlog:
        since = (date.today() - timedelta(days=8)).isoformat()
    rows = load_signals(since)
    signals = pick_signals(rows, BACKLOG_SIGNALS if args.backlog else SIGNALS)
    repos = pick_repos(REPOS)

    BRIEF.mkdir(exist_ok=True)
    text = [f"# Signals: {len(signals)} of {len(rows)} collected since {since or 'the start'}"]
    for group in ("enshittification", "mandate", "pain", "vacancy"):
        text += ["", f"## {group}"] + [signal_line(r) for r in signals if r["group"] == group]
    (BRIEF / "signals.md").write_text("\n".join(text) + "\n", encoding="utf-8")

    text = [f"# Small repos: {len(repos)}"]
    for theme in dict.fromkeys(t for t, _, _ in repos):
        text += ["", f"## {theme}"] + [repo_line(r, n) for t, r, n in repos if t == theme]
    (BRIEF / "repos.md").write_text("\n".join(text) + "\n", encoding="utf-8")

    for name in ("signals.md", "repos.md"):
        size = len((BRIEF / name).read_text(encoding="utf-8"))
        print(f".brief/{name}: about {size / CHARS_PER_TOKEN:,.0f} tokens")
    print(f"{len(signals)} signals from {len(rows)}, {len(repos)} repos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
