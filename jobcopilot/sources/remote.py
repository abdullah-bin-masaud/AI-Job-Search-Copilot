"""Free job sources with official public APIs / RSS (no keys, no scraping, no bot checks).

Each function returns a list of normalized jobs (feeds.common.job). Verified working 2026-11-29.
Terms we follow: RemoteOK and Jobicy ask to be credited as the source; we keep `source` on every job and show it.
"""
import re
import xml.etree.ElementTree as ET
from urllib.parse import quote

from .common import FeedError, get, get_json, html_to_text, iso_from_epoch, job


def remotive() -> list[dict]:
    d = get_json("https://remotive.com/api/remote-jobs")
    return [job("remotive", j.get("id"), j.get("title"), j.get("company_name"), j.get("url"),
                location=j.get("candidate_required_location", ""), description=html_to_text(j.get("description", "")),
                remote=True, posted=(j.get("publication_date") or "")[:10], tags=j.get("tags"))
            for j in d.get("jobs", [])]


def remoteok() -> list[dict]:
    d = get_json("https://remoteok.com/api")
    out = []
    for j in d[1:] if isinstance(d, list) else []:  # item 0 is the legal notice
        out.append(job("remoteok", j.get("id"), j.get("position"), j.get("company"), j.get("url"),
                       location=j.get("location", ""), description=html_to_text(j.get("description", "")),
                       apply_url=j.get("apply_url", ""), remote=True, posted=(j.get("date") or "")[:10],
                       tags=j.get("tags")))
    return out


def jobicy() -> list[dict]:
    out, cursor = [], ""
    for _ in range(3):  # up to 3 pages
        d = get_json("https://jobicy.com/api/jobs?count=100" + (f"&cursor={quote(cursor)}" if cursor else ""))
        for j in d.get("jobs", []):
            out.append(job("jobicy", j.get("id"), j.get("jobTitle"), j.get("companyName"), j.get("url"),
                           location=j.get("jobGeo", ""), description=html_to_text(j.get("jobDescription", "")),
                           remote=True, posted=(j.get("pubDate") or "")[:10],
                           tags=(j.get("jobIndustry") or []) + [j.get("jobLevel", "")]))
        cursor = d.get("nextCursor") or ""
        if not d.get("hasMore") or not cursor:
            break
    return out


def himalayas() -> list[dict]:
    out, cursor = [], ""
    for _ in range(5):  # 5 pages x 20
        d = get_json("https://himalayas.app/jobs/api?limit=20" + (f"&cursor={quote(cursor)}" if cursor else ""))
        for j in d.get("jobs", []):
            locs = j.get("locationRestrictions") or []
            out.append(job("himalayas", j.get("guid"), j.get("title"), j.get("companyName"), j.get("guid"),
                           location=", ".join(locs) if locs else "Worldwide",
                           description=html_to_text(j.get("description", "")), apply_url=j.get("applicationLink", ""),
                           remote=True, posted=iso_from_epoch(j.get("pubDate")),
                           tags=(j.get("seniority") or []) + (j.get("categories") or [])[:5]))
        cursor = d.get("nextCursor") or ""
        if not cursor:
            break
    return out


def arbeitnow() -> list[dict]:
    d = get_json("https://www.arbeitnow.com/api/job-board-api")
    return [job("arbeitnow", j.get("slug"), j.get("title"), j.get("company_name"), j.get("url"),
                location=j.get("location", ""), description=html_to_text(j.get("description", "")),
                remote=bool(j.get("remote")), posted=iso_from_epoch(j.get("created_at")), tags=j.get("tags"))
            for j in d.get("data", [])]


def weworkremotely() -> list[dict]:
    out = []
    for cat in ("remote-programming-jobs", "remote-devops-sysadmin-jobs", "remote-full-stack-programming-jobs",
                "remote-back-end-programming-jobs", "remote-front-end-programming-jobs"):
        try:
            root = ET.fromstring(get(f"https://weworkremotely.com/categories/{cat}.rss"))
        except (FeedError, ET.ParseError):
            continue
        for it in root.iter("item"):
            raw = (it.findtext("title") or "")
            company, _, title = raw.partition(": ")
            if not title:
                company, title = "", raw
            link = it.findtext("link") or it.findtext("guid") or ""
            out.append(job("weworkremotely", link, title, company, link, location=it.findtext("region") or "",
                           description=html_to_text(it.findtext("description") or ""), remote=True,
                           posted=(it.findtext("pubDate") or "")[5:16]))
    return out


# ---------------------------------------------------------------- company career boards
def greenhouse(slug: str, name: str = "") -> list[dict]:
    d = get_json(f"https://boards-api.greenhouse.io/v1/boards/{quote(slug)}/jobs?content=true")
    return [job("greenhouse", j.get("id"), j.get("title"), name or j.get("company_name") or slug, j.get("absolute_url"),
                location=(j.get("location") or {}).get("name", ""), description=html_to_text(j.get("content", "")),
                posted=(j.get("first_published") or j.get("updated_at") or "")[:10])
            for j in d.get("jobs", [])]


def lever(slug: str, name: str = "") -> list[dict]:
    d = get_json(f"https://api.lever.co/v0/postings/{quote(slug)}?mode=json")
    out = []
    for j in d if isinstance(d, list) else []:
        cats = j.get("categories") or {}
        desc = "\n".join([j.get("descriptionPlain", "")] +
                         [f"{x.get('text', '')}:\n{html_to_text(x.get('content', ''))}" for x in j.get("lists", [])] +
                         [j.get("additionalPlain", "")])
        out.append(job("lever", j.get("id"), j.get("text"), name or slug, j.get("hostedUrl"),
                       location=", ".join(cats.get("allLocations") or [cats.get("location", "")]),
                       description=desc[:8000], apply_url=j.get("applyUrl", ""),
                       remote=(j.get("workplaceType") == "remote") or None, posted=iso_from_epoch(j.get("createdAt"))))
    return out


def ashby(slug: str, name: str = "") -> list[dict]:
    d = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{quote(slug)}")
    out = []
    for j in d.get("jobs", []):
        if j.get("isListed") is False:
            continue
        locs = [j.get("location", "")] + [x.get("location", "") for x in j.get("secondaryLocations") or []]
        out.append(job("ashby", j.get("id"), j.get("title"), name or slug, j.get("jobUrl"),
                       location=", ".join(l for l in locs if l), description=(j.get("descriptionPlain") or "")[:8000],
                       apply_url=j.get("applyUrl", ""), remote=bool(j.get("isRemote")),
                       posted=(j.get("publishedAt") or "")[:10]))
    return out


BOARDS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby}
FEEDS = {"remotive": remotive, "remoteok": remoteok, "jobicy": jobicy, "himalayas": himalayas,
         "arbeitnow": arbeitnow, "weworkremotely": weworkremotely}
SOURCE_LABELS = {"remotive": "Remotive", "remoteok": "RemoteOK", "jobicy": "Jobicy", "himalayas": "Himalayas",
                 "arbeitnow": "Arbeitnow", "weworkremotely": "We Work Remotely", "greenhouse": "Company board (Greenhouse)",
                 "lever": "Company board (Lever)", "ashby": "Company board (Ashby)"}


def slug_ok(s: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9._-]{1,60}", s or ""))
