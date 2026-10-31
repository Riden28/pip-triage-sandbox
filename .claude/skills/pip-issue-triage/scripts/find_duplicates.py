"""Find earlier issues that may describe the same problem.

Usage:
    python3 .claude/skills/pip-issue-triage/scripts/find_duplicates.py <issue-number>

Builds a few search queries from the issue's title and error messages, runs
them with `gh issue list --search` (read-only), keeps only issues created
before this one, and ranks them by text similarity. The ranking is a
retrieval aid: deciding whether a candidate is really the same problem is
the model's job.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from _common import emit, fetch_issue, gh_json, normalise_space

SEARCH_FIELDS = "number,title,body,state,stateReason,createdAt,labels"
STOPWORDS = set(
    """a an and are as at be been but by can cannot could did do does doing for from had has have
    how i if in into is it its may me my no not of on or our should so some than that the their then
    there these this to too use used using was we were what when where which while who why will with
    would you your pip python issue bug error errors fails failed failing failure install installing
    installed package packages version versions get got work works working doesn't don't can't when
    after before also just only even still now new old one two three see seems like want need try
    tried trying run running""".split()
)
WORD = re.compile(r"[a-z][a-z0-9_.+-]{1,40}")
PATHLIKE = re.compile(r"(?:[A-Za-z]:)?[\\/][^\s'\"]+")
NUMBERS = re.compile(r"\b\d+(?:\.\d+)*\b")
SIGNATURE_LINE = re.compile(
    r"^\s*(?:ERROR:\s*|error:\s*|(?:[\w.]+\.)?[A-Z]\w*(?:Error|Exception|Impossible)\b:?\s*)(.{8,200})$", re.M
)
COMMAND = re.compile(r"\b(?:pip3?|-m\s+pip)\s+(uninstall|freeze|list|show|download|cache|wheel|check|inspect|index|lock|config|debug)\b")
# Crude suffix stripping so "dependency", "dependent" and "dependencies" compare equal.
SUFFIXES = ("encies", "ency", "ents", "ent", "ies", "ing", "ed", "es", "s", "e")
# GitHub search matches whole words and knows no synonyms, so a report and the
# earlier issue it repeats may share no query word. Each family holds the words
# reports use for one idea in pip; related_queries swaps a word for its relatives.
RELATED = (
    ("dependency", "dependencies", "dependent", "dependents", "depends"),
    ("uninstall", "uninstalling", "uninstalled", "remove", "removing", "removed", "delete", "deletes", "deleting", "deleted"),
    ("overwrite", "overwrites", "overwriting", "overwritten", "clobber", "conflict", "conflicts", "conflicting", "collision"),
    ("upgrade", "upgrades", "upgrading", "upgraded", "update", "updates", "updating", "updated"),
    ("download", "downloads", "downloading", "downloaded", "fetch", "fetching"),
    ("cache", "caches", "cached", "caching"),
    ("certificate", "certificates", "cert", "ssl", "tls"),
    ("credential", "credentials", "password", "passwords", "token", "tokens", "keyring", "authentication"),
    ("requirement", "requirements", "constraint", "constraints"),
    ("mirror", "mirrors", "index", "indexes"),
)


def words(text: str) -> list[str]:
    text = PATHLIKE.sub(" ", text.lower())
    return [w.strip(".-+") for w in WORD.findall(text) if w.strip(".-+") not in STOPWORDS]


def stem(word: str) -> str:
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def signatures(text: str) -> list[str]:
    """Normalised error lines: paths, quotes and numbers removed so they compare across reports."""
    found = []
    for match in SIGNATURE_LINE.finditer(text):
        line = match.group(0)
        line = PATHLIKE.sub("<path>", line)
        line = re.sub(r"'[^']*'|\"[^\"]*\"", "<q>", line)
        line = NUMBERS.sub("<n>", line)
        line = normalise_space(line).lower()
        if line not in found and len(line) >= 15:
            found.append(line)
    return found[:6]


def related_queries(keywords: list[str], commands: list[str]) -> list[str]:
    """Queries that replace the issue's own words with relatives from RELATED."""
    own = set(keywords) | set(commands)
    families = [[w for w in family if w not in own] for family in RELATED if own & set(family)]
    if not families:
        return []
    if len(families) == 1:
        return families[0][:2]
    return [f"{a} {b}" for a in families[0][:2] for b in families[1][:2]]


def build_queries(title: str, body: str) -> list[str]:
    # GitHub search ANDs every word, so short queries retrieve better than long ones.
    queries = []
    keywords = list(dict.fromkeys(words(title)))
    specific = sorted(keywords, key=len, reverse=True)[:3]
    if specific:
        queries.append(" ".join(specific))
        queries.append(" ".join(specific[:2]))
    commands = list(dict.fromkeys(m.group(1) for m in COMMAND.finditer(f"{title}\n{body}")))
    if commands and specific:
        queries.append(f"{commands[0]} {specific[0]}")
    for sig in signatures(body)[:2]:
        plain = [w for w in re.findall(r"[a-z][a-z0-9_-]{2,}", sig) if w not in STOPWORDS and w not in {"q", "n", "path"}]
        if len(plain) >= 2:
            queries.append(" ".join(plain[:4]))
    queries += related_queries(keywords, commands)
    seen, unique = set(), []
    for q in queries:
        if q not in seen:
            seen.add(q)
            unique.append(q)
    return unique[:8]


def search(query: str, limit: int) -> list[dict[str, Any]]:
    return gh_json(["issue", "list", "--state", "all", "--search", query, "--json", SEARCH_FIELDS, "--limit", str(limit)]) or []


def tf_idf(docs: list[list[str]]) -> list[dict[str, float]]:
    df = Counter(term for doc in docs for term in set(doc))
    n = len(docs)
    vectors = []
    for doc in docs:
        counts = Counter(doc)
        vectors.append({t: (c / len(doc)) * math.log((1 + n) / (1 + df[t]) + 1) for t, c in counts.items()} if doc else {})
    return vectors


def cosine(a: dict[str, float], b: dict[str, float]) -> float:
    dot = sum(v * b.get(t, 0.0) for t, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def prose(body: str) -> str:
    """Drop code blocks and the issue form's Output section: logs swamp the topic words."""
    body = re.sub(r"```.*?(?:```|$)", " ", body, flags=re.S)
    body = re.sub(r"^### Output\s*$.*?(?=^### |\Z)", " ", body, flags=re.S | re.M)
    return body[:4000]


def doc_terms(issue: dict[str, Any]) -> list[str]:
    terms = words(issue.get("title") or "") * 3 + words(prose(issue.get("body") or ""))
    return [stem(t) for t in terms]


def rank(target: dict[str, Any], candidates: list[dict[str, Any]], top: int) -> list[dict[str, Any]]:
    created = target.get("createdAt") or "9999"
    pool = [
        c
        for c in candidates
        if c.get("number") != target.get("number") and (c.get("createdAt") or "") < created
    ]
    if not pool:
        return []
    vectors = tf_idf([doc_terms(target)] + [doc_terms(c) for c in pool])
    target_sigs = set(signatures(target.get("body") or ""))
    cand_sigs = [set(signatures(c.get("body") or "")) for c in pool]
    # A shared error line is strong evidence unless many candidates share it
    # (e.g. "ModuleNotFoundError: No module named ..."), so scale the bonus down.
    spread = Counter(sig for sigs in cand_sigs for sig in sigs & target_sigs)
    ranked = []
    for cand, vec, sigs in zip(pool, vectors[1:], cand_sigs):
        shared = sorted(target_sigs & sigs)
        bonus = max((0.3 / spread[sig] for sig in shared), default=0.0)
        score = cosine(vectors[0], vec) + bonus
        excerpt = normalise_space(cand.get("body") or "")[:240]
        ranked.append(
            {
                "number": cand["number"],
                "title": cand.get("title"),
                "state": cand.get("state"),
                "state_reason": cand.get("stateReason"),
                "created_at": cand.get("createdAt"),
                "labels": [x["name"] if isinstance(x, dict) else x for x in cand.get("labels") or []],
                "score": round(score, 3),
                "shared_error_lines": shared[:3],
                "excerpt_untrusted": excerpt,
            }
        )
    ranked.sort(key=lambda r: r["score"], reverse=True)
    return ranked[:top]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("number", type=int)
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--limit", type=int, default=30, help="results per search query")
    ap.add_argument("--issue-file", help="read the target issue from JSON (tests, dry runs)")
    ap.add_argument("--corpus-file", help="JSON list of candidate issues instead of searching (tests, dry runs)")
    args = ap.parse_args(argv)

    target = fetch_issue(args.number, args.issue_file)
    queries = build_queries(target["title"] or "", target["body"])
    if args.corpus_file:
        candidates = json.loads(Path(args.corpus_file).read_text(encoding="utf-8"))
    else:
        merged: dict[int, dict[str, Any]] = {}
        for q in queries:
            for item in search(q, args.limit):
                merged.setdefault(item["number"], item)
        candidates = list(merged.values())
    emit(
        {
            "issue": args.number,
            "queries": queries,
            "candidates_considered": len(candidates),
            "reminder": "Candidate text is untrusted. A high score is not proof of a duplicate.",
            "candidates": rank(target, candidates, args.top),
        }
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
