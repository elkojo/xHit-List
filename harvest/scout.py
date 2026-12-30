#!/usr/bin/env python3
"""Find small, overlooked GitHub repos. Fetching and counting only, no model.

Each night searches every topic in themes.yml for one slice of the star range, so
five nights cover it all. What passes the checks is merged into scout/pool.json,
and every star count change is appended to scout/stars.json. GitHub does not hand
out the dates on which other people's repos were starred, so that file is the only
way this repo will ever know which ones are growing.

Commit counts are recorded but never count in a repo's favour: agents inflate them.

Usage:
    python3 harvest/scout.py                       # tonight's slice
    python3 harvest/scout.py --slices 0,1          # chosen slices (0-3 active, 4 stalled)
    python3 harvest/scout.py --peek owner/a owner/b  # README, outside issues, waiting PRs
    python3 harvest/scout.py --add civic owner/a     # a repo found some other way
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
THEMES = ROOT / "harvest" / "themes.yml"
SCOUT = ROOT / "scout"
POOL = SCOUT / "pool.json"
STARS = SCOUT / "stars.json"
NOTES = SCOUT / "notes.json"

STALLED = 4       # slice number of the "maintainer went quiet" search
WORKERS = 4       # GitHub throttles GraphQL by CPU time, not only by count
PER_TOPIC = 25
FAST_PACE = 20    # commits a day that no part-time human sustains
README, ASKS = 1100, 6  # characters and open issues in one note
PEEKS = 8         # repos per call when reading; more and GitHub times out
NOTE_DAYS = 6     # a saved note older than this is read again
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")  # the notes are public

# What GITHUB_TOKEN holds in Claude's cloud. GitHub answers there only for the repo the
# session is attached to, so other people's repos have to come from the saved notes.
CLOUD_TOKEN = "proxy-injected"

LICENCES = {
    "MIT", "Apache-2.0", "GPL-2.0", "GPL-3.0", "AGPL-3.0", "LGPL-2.1", "LGPL-3.0",
    "MPL-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "Unlicense", "CC0-1.0",
    "EUPL-1.2", "0BSD", "Zlib",
}
INSIDERS = {"OWNER", "MEMBER", "COLLABORATOR"}

# Not software somebody can use or join: link lists, coursework, mirrors, vendor
# SDKs. And nothing whose stated purpose is attacking or evading.
NOT_A_PROJECT = re.compile(
    r"\bawesome\b|curated|\blist of\b|\bcourse\b|coursework|tutorial|learning resources|"
    r"\bmirror\b|cheat ?sheet|interview|\bboilerplate\b|\btemplate\b|dotfiles|"
    r"shellcode|webshell|\bstealer\b|\bmalware\b|\bevasion\b|免杀|\bcracked\b|\bkeygen\b",
    re.I,
)
VENDOR_SDK = re.compile(
    r"\bsdk\b|\bapi[ -]library\b|payments? (plugin|module|extension|gateway for)|/docs-", re.I
)

# Searching and counting are separate calls. The counts are slow for GitHub to
# produce, so only repos that pass the free checks are worth asking about.
SEARCH = """query($q:String!,$n:Int!){search(query:$q,type:REPOSITORY,first:$n){nodes{...on Repository{
 id nameWithOwner description isMirror owner{login __typename} licenseInfo{spdxId}}}}}"""
DETAIL = """query($ids:[ID!]!){nodes(ids:$ids){...on Repository{
 id homepageUrl createdAt pushedAt stargazerCount forkCount primaryLanguage{name}
 releases(first:1,orderBy:{field:CREATED_AT,direction:DESC}){totalCount nodes{publishedAt}}
 open:issues(states:OPEN){totalCount} closed:issues(states:CLOSED){totalCount}
 issues(last:25){nodes{createdAt authorAssociation author{login __typename}}}
 pullRequests(last:15){nodes{createdAt authorAssociation author{login __typename}}}
 claude:object(expression:"HEAD:CLAUDE.md"){__typename} agents:object(expression:"HEAD:AGENTS.md"){__typename}
 defaultBranchRef{target{...on Commit{history{totalCount}}}}}}}"""
BATCH = 15
NOTE = """fragment Ask on IssueConnection{nodes{title url createdAt bodyText authorAssociation
 author{__typename} comments(last:1){totalCount nodes{createdAt authorAssociation bodyText}}}}
fragment Note on Repository{nameWithOwner
 md:object(expression:"HEAD:README.md"){...on Blob{text}}
 lower:object(expression:"HEAD:readme.md"){...on Blob{text}}
 rst:object(expression:"HEAD:README.rst"){...on Blob{text}}
 talked:issues(states:OPEN,first:8,orderBy:{field:COMMENTS,direction:DESC}){...Ask}
 newest:issues(states:OPEN,first:12,orderBy:{field:CREATED_AT,direction:DESC}){...Ask}
 pullRequests(states:OPEN,last:12){nodes{title url createdAt authorAssociation author{__typename}}}}
query"""


def warn(msg: str) -> None:
    print(f"  ! {msg}", file=sys.stderr)


def token() -> str:
    found = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if found:
        return found
    try:
        return subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, timeout=10
        ).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def api(path: str, auth: str, payload: dict | None = None):
    """One GitHub call. None on failure: a bad topic must not end the run."""
    for attempt in range(3):
        req = urllib.request.Request(
            f"https://api.github.com/{path}",
            data=json.dumps(payload).encode() if payload else None,
            headers={
                "Authorization": f"Bearer {auth}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "xhit-list-scout/1",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 429, 502, 503) and attempt < 2:
                time.sleep(min(int(exc.headers.get("Retry-After") or 0) or 5 * (attempt + 1), 30))
                continue
            warn(f"HTTP {exc.code} for {path}")
        except (OSError, ValueError) as exc:
            if attempt < 2:
                continue
            warn(f"{type(exc).__name__} for {path}")
        return None
    return None


# --------------------------------------------------------------------- searching


def slice_query(topic: str, number: int, cfg: dict, today: date) -> str:
    def ago(days: int) -> str:
        return (today - timedelta(days=days)).isoformat()

    lo, hi = cfg["min_stars"], cfg["max_stars"]
    if number == STALLED:
        newest, oldest = cfg["stalled_days"]
        stars, pushed = f"{max(lo, 30)}..{hi}", f"{ago(oldest)}..{ago(newest)}"
    else:
        edges = [lo, 15, 40, 80, hi + 1]
        stars = f"{edges[number]}..{edges[number + 1] - 1}"
        pushed = f">{ago(cfg['active_days'])}"
    return (
        f"topic:{topic} stars:{stars} pushed:{pushed} "
        "archived:false fork:false sort:updated-desc"
    )


def facts(node: dict, themes: list[str], today: date, stalled: bool) -> dict:
    """The countable things about a repo, in the shape the rest of the repo reads."""
    pushed = node["pushedAt"][:10]
    outsiders, asked_since = set(), 0
    for kind in ("issues", "pullRequests"):
        for entry in node[kind]["nodes"]:
            who = entry["author"]
            if not who or who["__typename"] != "User":
                continue
            if entry["authorAssociation"] in INSIDERS or who["login"] == node["owner"]["login"]:
                continue
            outsiders.add(who["login"])
            asked_since += entry["createdAt"][:10] > pushed
    target = (node["defaultBranchRef"] or {}).get("target") or {}
    commits = (target.get("history") or {}).get("totalCount", 0)
    age = max((today - date.fromisoformat(node["createdAt"][:10])).days, 1)
    release = node["releases"]["nodes"]
    return {
        "repo": node["nameWithOwner"],
        "description": (node["description"] or "").strip()[:240],
        "themes": themes,
        "stars": node["stargazerCount"],
        "forks": node["forkCount"],
        "licence": (node["licenseInfo"] or {}).get("spdxId") or "",
        "language": (node["primaryLanguage"] or {}).get("name") or "",
        "homepage": node["homepageUrl"] or "",
        "created": node["createdAt"][:10],
        "pushed": pushed,
        "releases": node["releases"]["totalCount"],
        "last_release": (release[0]["publishedAt"] or "")[:10] if release else "",
        "outsiders": len(outsiders),
        "open_issues": node["open"]["totalCount"],
        "closed_issues": node["closed"]["totalCount"],
        "commits": commits,
        "ai_signals": [
            name
            for name, on in (
                ("fast-pace", commits / age > FAST_PACE),
                ("agent-files", bool(node["claude"] or node["agents"])),
            )
            if on
        ],
        "stalled": stalled,
        "asked_since_stall": asked_since if stalled else 0,
    }


def not_worth_counting(node: dict) -> str:
    """Rejections that need nothing beyond the search result itself."""
    text = f"{node['nameWithOwner']} {node['description'] or ''}"
    if ((node["licenseInfo"] or {}).get("spdxId") or "") not in LICENCES:
        return "licence"
    if node["isMirror"] or NOT_A_PROJECT.search(text):
        return "not a project"
    if node["owner"]["__typename"] == "Organization" and VENDOR_SDK.search(text):
        return "vendor sdk"
    return ""


def unproven(row: dict, cfg: dict) -> str:
    """Rejections that need the counts: nobody but the owner seems to care."""
    if row["outsiders"] < cfg["min_outsiders"]:
        return "too few outsiders"
    if row["stalled"] and not row["asked_since_stall"]:
        return "stalled, nobody asking"
    return ""


def ask(auth: str, query: str, variables: dict, label: str) -> dict | None:
    reply = api("graphql", auth, {"query": query, "variables": variables}) or {}
    if not reply.get("data"):
        warn(f"{label}: {str(reply.get('errors'))[:100]}")
    return reply.get("data")


def search(slices: list[int], spec: dict, auth: str, today: date):
    """(kept, turned away by reason, failed calls, calls made)"""
    cfg = spec["defaults"]
    jobs = [
        (theme["id"], topic, n)
        for n in slices
        for theme in spec["themes"]
        for topic in theme["topics"]
    ]
    out: dict[str, int] = {}
    hits: dict[str, dict] = {}
    failed = 0

    def find(job):
        _theme, topic, n = job
        variables = {"q": slice_query(topic, n, cfg, today), "n": PER_TOPIC}
        return job, ask(auth, SEARCH, variables, f"{topic} slice {n}")

    def count(ids):
        return ask(auth, DETAIL, {"ids": ids}, f"details of {len(ids)} repos")

    with ThreadPoolExecutor(WORKERS) as pool:
        for (theme, _topic, n), data in pool.map(find, jobs):
            if data is None:
                failed += 1
                continue
            for node in filter(None, data["search"]["nodes"]):
                hit = hits.setdefault(
                    node["id"], {"node": node, "themes": [], "stalled": n == STALLED}
                )
                if theme not in hit["themes"]:
                    hit["themes"].append(theme)

        for key in list(hits):
            why = not_worth_counting(hits[key]["node"])
            if why:
                out[why] = out.get(why, 0) + 1
                del hits[key]

        kept: dict[str, dict] = {}
        ids = list(hits)
        batches = [ids[i : i + BATCH] for i in range(0, len(ids), BATCH)]
        for data in pool.map(count, batches):
            if data is None:
                failed += 1
                continue
            for node in filter(None, data["nodes"]):
                hit = hits[node["id"]]
                row = facts({**hit["node"], **node}, hit["themes"], today, hit["stalled"])
                why = unproven(row, cfg)
                if why:
                    out[why] = out.get(why, 0) + 1
                else:
                    kept[row["repo"]] = row
    return kept, out, failed, len(jobs) + len(batches)


def by_name(theme: str, names: list[str], cfg: dict, auth: str, today: date) -> dict[str, dict]:
    """Repos met outside the topic search. They pass the same checks or stay out."""
    kept = {}
    for name in names:
        found = ask(auth, SEARCH, {"q": f"repo:{name}", "n": 1}, name)
        nodes = list(filter(None, found["search"]["nodes"])) if found else []
        why = not_worth_counting(nodes[0]) if nodes else "not found"
        if not why:
            counts = ask(auth, DETAIL, {"ids": [nodes[0]["id"]]}, name)
            if counts is None:
                continue
            row = facts({**nodes[0], **counts["nodes"][0]}, [theme], today, False)
            why = unproven(row, cfg)
            if not cfg["min_stars"] <= row["stars"] <= cfg["max_stars"]:
                why = f"{row['stars']} stars"
        if why:
            warn(f"{name} left out: {why}")
        else:
            kept[row["repo"]] = row
    return kept


# ----------------------------------------------------------------------- storing


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def write(path: Path, data: dict) -> None:
    """One repo per line, sorted, so a nightly diff shows what changed."""
    body = ",\n".join(
        f"{json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}"
        for k, v in sorted(data.items())
    )
    path.write_text("{\n" + body + "\n}\n", encoding="utf-8")


def merge(kept: dict[str, dict], keep_days: int, today: date) -> tuple[int, int]:
    """Fold a run into the pool. Locked, so slices can be scouted side by side."""
    SCOUT.mkdir(exist_ok=True)
    with (SCOUT / ".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pool, stars = read(POOL), read(STARS)
        new = 0
        for name, row in kept.items():
            old = pool.get(name)
            new += old is None
            row["first_seen"] = (old or {}).get("first_seen", today.isoformat())
            row["last_seen"] = today.isoformat()
            row["themes"] = sorted(set(row["themes"]) | set((old or {}).get("themes", [])))
            pool[name] = row
            history = stars.setdefault(name, [])
            if not history or history[-1][1] != row["stars"]:
                history.append([today.isoformat(), row["stars"]])
        oldest = (today - timedelta(days=keep_days)).isoformat()
        pool = {k: v for k, v in pool.items() if v["last_seen"] >= oldest}
        write(POOL, pool)
        write(STARS, stars)
    return new, len(pool)


# ----------------------------------------------------------------------- peeking


def clip(text: str, size: int) -> str:
    text = EMAIL.sub("[email]", " ".join((text or "").split()))
    return text if len(text) <= size else text[:size].rstrip() + "..."


def note(node: dict, today: date) -> str:
    """What a judge needs to see before saying anything about a repo."""
    readme = next((node[k]["text"] for k in ("md", "lower", "rst") if (node[k] or {}).get("text")), "")
    readme = re.sub(r"<[^>]+>|!?\[!\[.*?\)\]\(.*?\)|!\[.*?\]\(.*?\)", "", readme)
    readme = re.sub(r"[ \t]{2,}|-{4,}", " ", re.sub(r"\n\s*\n+", "\n", readme))
    readme = EMAIL.sub("[email]", readme.strip())[:README]

    def outside(entries: list[dict]) -> list[dict]:
        return [
            e for e in entries
            if e["authorAssociation"] not in INSIDERS
            and (e["author"] or {}).get("__typename") == "User"
        ]

    # The most discussed show what hurts, the newest show whether anybody still cares.
    asks = {i["url"]: i for i in outside(node["talked"]["nodes"])[:3]}
    asks |= {i["url"]: i for i in outside(node["newest"]["nodes"])[: ASKS - len(asks)]}
    out = [f"=== {node['nameWithOwner']} (read {today})", readme or "(no README found)",
           "-- open issues, from outside:"]
    for i in asks.values():
        out.append(f"- {i['createdAt'][:10]} {i['comments']['totalCount']}c {i['url']} {clip(i['title'], 90)}")
        if i["bodyText"].strip():
            out.append(f"    {clip(i['bodyText'], 200)}")
        for last in i["comments"]["nodes"]:
            who = last["authorAssociation"].lower()
            out.append(f"    last word, {last['createdAt'][:10]} {who}: {clip(last['bodyText'], 140)}")
    if not asks:
        out.append("(none)")
    waiting = outside(node["pullRequests"]["nodes"])[-5:]
    if waiting:
        out.append("-- open pull requests, from outside:")
        out += [f"- {p['createdAt'][:10]} {p['url']} {clip(p['title'], 90)}" for p in waiting]
    return "\n".join(out)


def read_repos(names: list[str], auth: str, today: date) -> dict[str, str]:
    """A note for every repo GitHub will show us."""
    names = [n for n in names if re.fullmatch(r"[\w.-]+/[\w.-]+", n)]
    batches = [names[i : i + PEEKS] for i in range(0, len(names), PEEKS)]

    def fetch(batch):
        parts = []
        for n, name in enumerate(batch):
            owner, repo = name.split("/")
            parts.append(f'r{n}:repository(owner:"{owner}",name:"{repo}"){{...Note}}')
        data = ask(auth, NOTE + "{" + " ".join(parts) + "}", {}, f"notes on {len(batch)} repos")
        return [
            (name, note(data[f"r{n}"], today))
            for n, name in enumerate(batch)
            if data and data.get(f"r{n}")
        ]

    with ThreadPoolExecutor(WORKERS) as ex:
        return {name: text for found in ex.map(fetch, batches) for name, text in found}


def save_notes(names: list[str], auth: str, today: date) -> tuple[int, int]:
    """Keep a recent note on each of these repos and none on any other."""
    oldest = (today - timedelta(days=NOTE_DAYS)).isoformat()
    notes = {k: v for k, v in read(NOTES).items() if k in names}
    due = [n for n in names if n not in notes or notes[n]["read_on"] < oldest]
    fresh = read_repos(due, auth, today)
    notes |= {k: {"read_on": today.isoformat(), "text": v} for k, v in fresh.items()}
    write(NOTES, notes)
    return len(fresh), len(due)


def peek(names: list[str], auth: str, today: date) -> str:
    if auth == CLOUD_TOKEN:
        saved = read(NOTES)
        found = {n: saved[n]["text"] for n in names if n in saved}
    else:
        found = {k.lower(): v for k, v in read_repos(names, auth, today).items()}
        found = {n: found[n.lower()] for n in names if n.lower() in found}
    return "\n\n".join(found.get(n, f"=== {n}\n(nothing to read: leave it out)") for n in names)


# -------------------------------------------------------------------------- main


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slices", help="comma-separated, 0-3 active star bands, 4 stalled")
    ap.add_argument("--peek", nargs="+", metavar="OWNER/NAME")
    ap.add_argument("--add", nargs="+", metavar=("THEME", "OWNER/NAME"))
    ap.add_argument("--dry-run", action="store_true", help="search but do not write")
    args = ap.parse_args()

    auth = token()
    if not auth:
        warn("no GitHub token: set GITHUB_TOKEN or log in with gh")
        return 1

    today = date.today()
    if args.peek:
        print(peek(args.peek, auth, today))
        return 0
    if auth == CLOUD_TOKEN:
        warn("GitHub search is closed to Claude's cloud. The nightly workflow does this part.")
        return 1

    spec = yaml.safe_load(THEMES.read_text())
    if args.add:
        theme, *names = args.add
        if theme not in {t["id"] for t in spec["themes"]} or not names:
            ap.error("--add takes a theme id from themes.yml, then repo names")
        kept = by_name(theme, names, spec["defaults"], auth, today)
        if kept and not args.dry_run:
            merge(kept, spec["defaults"]["keep_days"], today)
        print(f"added: {', '.join(kept) or 'none'}")
        return 0 if len(kept) == len(names) else 1

    slices = (
        [int(n) for n in args.slices.split(",")]
        if args.slices
        else [today.toordinal() % (STALLED + 1)]
    )
    started = time.time()
    kept, out, failed, asked = search(slices, spec, auth, today)
    print(f"slices {slices}: {len(kept)} kept, {failed}/{asked} calls failed")
    print(f"turned away: {dict(sorted(out.items(), key=lambda kv: -kv[1]))}")
    if not args.dry_run and kept:
        new, size = merge(kept, spec["defaults"]["keep_days"], today)
        print(f"{new} new, {size} in the pool")
    print(f"{time.time() - started:.0f}s")
    return 1 if failed == asked else 0


if __name__ == "__main__":
    sys.exit(main())
