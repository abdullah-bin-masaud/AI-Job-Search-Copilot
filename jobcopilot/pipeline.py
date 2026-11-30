"""find: collect jobs from public sources -> filter (role, level, experience, salary) -> rank by CV match -> report."""
import hashlib
import json
import time
from pathlib import Path

from . import ats, report
from . import rules as R
from .sources import companies, pakistan, remote
from .sources.common import FeedError

KIND_PRIORITY = {"Job board": 1, "Company job board": 1, "Remote job": 2}


def _id(*parts) -> str:
    return hashlib.sha1("|".join(str(p).lower() for p in parts).encode()).hexdigest()[:14]


def make_item(kind: str, j: dict, judged: dict, gap: dict | None) -> dict:
    text = j.get("description", "")
    emails = []
    from re import findall
    for e in findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}", text):
        e = e.lower().strip(".")
        if e not in emails and not e.startswith(("noreply", "no-reply")):
            emails.append(e)
    link = j.get("apply_url") or j.get("url", "")
    match = ""
    if gap:
        match = f"CV match {gap['score']}% ({gap['verdict']})"
        if gap["missing_must"]:
            match += "; missing: " + ", ".join(gap["missing_must"][:5])
    return {
        "id": _id(kind, link, j["title"], j["company"]), "kind": kind, "priority": KIND_PRIORITY.get(kind, 3),
        "source": j.get("source", ""), "title": j["title"][:120], "company": j["company"][:100] or "Not stated",
        "location": (j.get("location") or "Not stated")[:80], "level": judged["level"],
        "experience": judged["experience"], "salary": judged["salary_label"], "emails": emails[:3],
        "apply_link": link, "post_link": "", "posted": j.get("posted", ""),
        "how": (f"Email your CV to {emails[0]}" if emails else "Apply on the job page"),
        "description": R.short(text), "extra": match, "match_score": gap["score"] if gap else None,
        "requirements": R.requirements(text), "responsibilities": R.responsibilities(text),
        "details": R.details(text), "complete": R.has_description(text),
    }


def collect(sources: list[str], log=print) -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []
    if "pakistan" in sources:
        out += [("Job board", j) for j in pakistan.collect(log=log)]
    if "companies" in sources:
        out += [("Company job board", j) for j in companies.all_jobs(log=log)]
    if "remote" in sources:
        for name, fn in remote.FEEDS.items():
            try:
                got = fn()
                log(f"[ok] {name:<12} {len(got):>3} jobs")
                out += [("Remote job", j) for j in got]
            except FeedError as e:
                log(f"[!] {name}: {e}")
    return out


def run(profile: dict | None, sources: list[str], out_dir: Path, min_salary: int, max_years: int,
        min_match: int = 0, log=print) -> dict:
    R.MIN_SALARY_PKR, R.MAX_YEARS = min_salary, max_years
    found, dropped = [], {}
    for kind, j in collect(sources, log):
        if j.get("source") in ("workable", "jazzhr", "simplicant"):
            if not R.judge(j["title"], "", min_salary=min_salary, max_years=max_years)["keep"]:
                continue
            companies.enrich(j)   # these boards list titles only: fetch the description for kept titles
        text = j.get("description", "")
        if kind == "Remote job" and not _remote_ok(j):
            dropped["not open to Pakistan"] = dropped.get("not open to Pakistan", 0) + 1
            continue
        jd = R.judge(j["title"], text, min_salary=min_salary, max_years=max_years)
        if not jd["keep"]:
            dropped[jd["reason"]] = dropped.get(jd["reason"], 0) + 1
            continue
        gap = ats.match(ats.extract(text), profile) if profile else None
        if gap and gap["score"] < min_match:
            dropped[f"CV match below {min_match}%"] = dropped.get(f"CV match below {min_match}%", 0) + 1
            continue
        found.append(make_item(kind, j, jd, gap))
    db = {"items": {}, "state": {}}
    today = time.strftime("%Y-%m-%d")
    for it in found:
        it.update(first_seen=today, last_seen=today, new=True)
        db["items"][it["id"]] = it
    stats = report.write(out_dir, db, {"dropped": dropped})
    (out_dir / "dropped.json").write_text(json.dumps(dropped, indent=1), encoding="utf-8")
    return {**stats, "dropped": dropped}


_REMOTE_OK = ("worldwide", "anywhere", "global", "pakistan", "asia", "emea", "remote")
_REMOTE_LOCKED = ("us only", "usa only", "united states", "u.s.", "uk only", "europe only", "eu only", "canada only")


def _remote_ok(j: dict) -> bool:
    loc = (j.get("location") or "").lower()
    if any(x in loc for x in _REMOTE_LOCKED):
        return False
    return not loc or any(x in loc for x in _REMOTE_OK)
