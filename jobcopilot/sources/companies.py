"""Open jobs straight from Pakistani employers' own job boards (sources/companies_pk.json).

Public, documented job-board endpoints only, honest User-Agent, one request at a time:
  workable   apply.workable.com/api/v1/widget/accounts/<slug>      (Devsinc, Codeninja ...)
  pinpoint   <slug>.pinpointhq.com/postings.json                    (Emumba)
  jazzhr     <slug>.applytojob.com/apply  (job links on the page)   (VentureDive)
  simplicant <slug>.simplicant.com        (job links on the page)   (Confiz)
  greenhouse via feeds.sources.greenhouse                           (Motive, Careem)
  page       careers page only: scanned for a published careers/HR email (feeds.company_emails)
Nothing is applied to here.
"""
import json
import re
import time

from pathlib import Path

from . import remote as sources
from .common import FeedError, get, get_json, html_to_text, job

CONFIG = Path(__file__).with_name("companies_pk.json")


def companies() -> list[dict]:
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8")).get("companies", [])
    except (OSError, ValueError):
        return []


def workable(c: dict) -> list[dict]:
    d = get_json(f"https://apply.workable.com/api/v1/widget/accounts/{c['slug']}")
    out = []
    for j in d.get("jobs", []):
        loc = ", ".join(x for x in (j.get("city"), j.get("country")) if x) or c.get("city", "")
        desc = " · ".join(x for x in (j.get("department"), j.get("function"), j.get("experience"),
                                      j.get("education"), j.get("employment_type")) if x)
        out.append(job("workable", j.get("shortcode"), j.get("title"), c["name"], j.get("url"), location=loc,
                       description=desc, apply_url=j.get("application_url"), remote=bool(j.get("telecommuting")),
                       posted=j.get("published_on", ""), tags=[c["slug"]]))
    return out


def enrich(j: dict) -> dict:
    """Fetch the full description + requirements for boards whose list has titles only. Returns j (updated)."""
    try:
        if j["source"] == "workable" and j.get("tags"):
            d = get_json(f"https://apply.workable.com/api/v2/accounts/{j['tags'][0]}/jobs/{j['external_id']}")
            j["description"] = (html_to_text(d.get("description") or "") + "\n\nRequirements:\n"
                                + html_to_text(d.get("requirements") or "") + "\n" + j["description"])
        elif j["source"] in ("jazzhr", "simplicant"):
            page = get(j["url"], timeout=30)
            i = page.find("job-description") if j["source"] == "jazzhr" else -1
            j["description"] = html_to_text(page[i:] if i > 0 else page, limit=8000)
        time.sleep(1.0)
    except (FeedError, ValueError):
        pass
    return j


def pinpoint(c: dict) -> list[dict]:
    d = get_json(f"https://{c['slug']}.pinpointhq.com/postings.json")
    out = []
    for j in d.get("data", []):
        loc = (j.get("location") or {}).get("name", "") or c.get("city", "")
        text = html_to_text(" ".join(str(j.get(k) or "") for k in
                                     ("description", "key_responsibilities", "skills_knowledge_expertise")))
        sal = ""
        if j.get("compensation_visible") and j.get("compensation_minimum"):
            sal = (f"\nSalary: {j.get('compensation_currency') or ''} {j['compensation_minimum']} - "
                   f"{j.get('compensation_maximum') or ''} {j.get('compensation_frequency') or ''}")
        out.append(job("pinpoint", j.get("id"), j.get("title"), c["name"], j.get("url"), location=loc,
                       description=text + sal, remote=j.get("workplace_type") == "remote"))
    return out


def _links(c: dict, rx: str, base: str) -> list[tuple[str, str]]:
    page = get(c["careers"], timeout=30)
    seen, out = set(), []
    for href in re.findall(rx, page):
        url = ("https:" + href) if href.startswith("//") else href if href.startswith("http") else base + href
        if url in seen:
            continue
        seen.add(url)
        slug = url.rstrip("/").replace("/detail", "").rsplit("/", 1)[-1]
        title = re.sub(r"^\d+-", "", slug).replace("-", " ").strip().title()
        out.append((url, title))
    return out


def jazzhr(c: dict) -> list[dict]:
    links = _links(c, rf'href="(https://{re.escape(c["slug"])}\.applytojob\.com/apply/[A-Za-z0-9]+/[^"#]+)"', "")
    return [job("jazzhr", u.split("/apply/")[1].split("/")[0], t, c["name"], u, location=c.get("city", ""))
            for u, t in links]


def simplicant(c: dict) -> list[dict]:
    links = _links(c, r'href="((?:https:)?//[a-z0-9-]+\.simplicant\.com/jobs/\d+-[^"]+)"', "")
    return [job("simplicant", re.search(r"/jobs/(\d+)", u).group(1), t, c["name"], u, location=c.get("city", ""))
            for u, t in links]


def greenhouse(c: dict) -> list[dict]:
    jobs = sources.greenhouse(c["slug"], c["name"])
    # Motive/Careem post worldwide: keep only roles in Pakistan or remote
    return [j for j in jobs if re.search(r"pakistan|lahore|islamabad|karachi|remote", j["location"], re.I)]


READERS = {"workable": workable, "pinpoint": pinpoint, "jazzhr": jazzhr, "simplicant": simplicant,
           "greenhouse": greenhouse}


def all_jobs(log=print) -> list[dict]:
    out = []
    for c in companies():
        fn = READERS.get(c.get("ats"))
        if not fn:
            continue
        try:
            got = fn(c)
            log(f"[ok] {c['name']:<30} {len(got):>3} open jobs ({c['ats']})")
            out += got
        except (FeedError, KeyError, ValueError, AttributeError) as e:
            log(f"[!] {c['name']}: {e}")
        time.sleep(1.0)
    return out
