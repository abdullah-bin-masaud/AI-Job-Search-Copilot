"""Pakistani job boards read over plain HTTP: Rozee.pk, Mustakbil, BrightSpyre and Bayt (Pakistan).

Polite: honest User-Agent, robots.txt checked, one request at a time with a pause, a page cap per site.
"""
import html
import re
import time
import urllib.parse
import urllib.robotparser


from .common import FeedError, get, job

UA = "JobApplierBot/1.0 (personal job search)"
_robots: dict[str, urllib.robotparser.RobotFileParser] = {}


def allowed(url: str) -> bool:
    base = "{0.scheme}://{0.netloc}".format(urllib.parse.urlparse(url))
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:  # read robots.txt with our own User-Agent (the default one is often refused, which reads as "deny all")
            rp.parse(get(base + "/robots.txt", timeout=20).splitlines())
        except Exception:
            rp = None
        _robots[base] = rp
    rp = _robots[base]
    return rp is None or rp.can_fetch(UA, url)


def fetch(url: str) -> str:
    if not allowed(url):
        raise FeedError(f"robots.txt disallows {url}")
    time.sleep(1.2)
    return get(url, timeout=30)


def text_of(page: str) -> str:
    t = re.sub(r"<script.*?</script>|<style.*?</style>|<noscript.*?</noscript>", " ", page, flags=re.S | re.I)
    t = html.unescape(re.sub(r"<br\s*/?>|</p>|</li>|</div>|</h\d>", "\n", t, flags=re.I))
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"[ \t\r\f\v]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n", t).strip()


def _title(page: str) -> str:
    m = re.search(r"<title>([^<]+)", page)
    return html.unescape(m.group(1)).strip() if m else ""


def _cut(t: str, starts: tuple, ends: tuple, limit: int = 8000) -> str:
    """Keep only the job part of a page: from the first start marker to the earliest end marker after it."""
    found = [t.find(x) for x in starts if t.find(x) >= 0]
    a = min(found) if found else 0
    stops = [t.find(x, a + 20) for x in ends if t.find(x, a + 20) > 0]
    b = min(stops) if stops else len(t)
    out = t[a:b]
    for junk in ("Apply now Save for later", "Free to apply. Only this employer sees your application.",
                 "Create a job alert for similar positions", "See match report"):
        out = out.replace(junk, "")
    return out.strip()[:limit]


MUSTAKBIL_CUT = (("Salary\n", "The essentials"), ("Similar jobs", "More jobs like", "Where to next?",
                                                   "Report this job", "Hiring for a role like this?"))
BAYT_CUT = (("Job description",), ("This job post has been translated", "Apply on company site", "Email to Friend",
                                   "Send Me Similar Jobs", "Report this job"))
BRIGHTSPYRE_CUT = (("Posted date",), ("Similar Jobs", "Similar jobs", "Related Jobs", "Share this job",
                                      "Apply for this job", "Subscribe to job alerts"))


# ---------------------------------------------------------------- sites
def mustakbil(pages: int) -> list[dict]:
    ids = []
    for n in range(1, pages + 1):
        url = "https://www.mustakbil.com/jobs/pakistan/information-technology" + (f"?page={n}" if n > 1 else "")
        try:
            ids += [i for i in re.findall(r'href="/jobs/job/(\d+)"', fetch(url)) if i not in ids]
        except FeedError:
            break
    out = []
    for jid in ids[:60]:
        url = f"https://www.mustakbil.com/jobs/job/{jid}"
        try:
            page = fetch(url)
        except FeedError:
            continue
        m = re.match(r"(.+?) job \((.*?)\) - (.+)$", _title(page))
        title, loc, company = (m.group(1), m.group(2), m.group(3)) if m else (_title(page), "Pakistan", "")
        out.append(job("mustakbil", jid, title, company or "Unknown", url, location=loc,
                       description=_cut(text_of(page), *MUSTAKBIL_CUT)))
    return out


def brightspyre(pages: int) -> list[dict]:
    ids = []
    for n in range(1, pages + 1):
        url = "https://resume.brightspyre.com/jobs" + (f"?page={n}" if n > 1 else "")
        try:
            ids += [i for i in re.findall(r'href="/jobs/(ywnb_[A-Za-z0-9_]+)"', fetch(url)) if i not in ids]
        except FeedError:
            break
    out = []
    for jid in ids[:80]:
        url = f"https://resume.brightspyre.com/jobs/{jid}"
        try:
            page = fetch(url)
        except FeedError:
            continue
        title = _title(page).replace("BrightSpyre |", "").strip()
        body = text_of(page)
        loc = re.search(r"Locations\s*\n([^\n]+)", body)
        comp = re.search(r"(?:Company|Organization|Employer)\s*\n([^\n]{2,80})", body)
        out.append(job("brightspyre", jid, title, comp.group(1).strip() if comp else "Unknown (BrightSpyre)", url,
                       location=(loc.group(1).strip() + ", Pakistan") if loc else "Pakistan",
                       description=_cut(body, *BRIGHTSPYRE_CUT)))
    return out


BAYT_KEYWORDS = ["software-engineer", "python-developer", "web-developer", "data-analyst", "qa-engineer",
                 "network-engineer", "it-support"]


def bayt(pages: int) -> list[dict]:
    links = []
    for kw in BAYT_KEYWORDS:
        for n in range(1, pages + 1):
            url = f"https://www.bayt.com/en/pakistan/jobs/{kw}-jobs/" + (f"?page={n}" if n > 1 else "")
            try:
                found = re.findall(r'href="(/en/pakistan/jobs/[a-z0-9-]+-\d+/)"', fetch(url))
            except FeedError:
                break
            links += [h for h in found if h not in links]
    out = []
    for path in links[:70]:
        url = "https://www.bayt.com" + path
        try:
            page = fetch(url)
        except FeedError:
            continue
        m = re.match(r"(.+?) at (.+?) - (.+?) - Bayt\.com", _title(page))
        title, company, loc = (m.group(1), m.group(2), m.group(3)) if m else (_title(page), "Unknown", "Pakistan")
        out.append(job("bayt", re.search(r"-(\d+)/$", path).group(1), title, company, url, location=loc,
                       description=_cut(text_of(page), *BAYT_CUT)))
    return out


ROZEE_QUERIES = ["software engineer", "python developer", "fresh graduate", "associate software engineer",
                 "web developer", "qa engineer", "network engineer", "data analyst", "ai engineer", "trainee engineer"]
_ROZEE_SKIP = re.compile(r"senior|\bsr\b|lead|manager|head|director|principal|architect|sales|marketing|"
                         r"accountant|hr-|recruit", re.I)
_ROZEE_KEYS = ("Total Positions", "Job Shift", "Job Type", "Job Location", "Minimum Education", "Career Level",
               "Minimum Experience", "Maximum Experience", "Salary Range", "Salary", "Apply Before", "Posting Date")


def rozee_detail(url: str) -> dict | None:
    """One Rozee job page (public, robots.txt allows /<title>-jobs-<id>): title, company, full description."""
    page = fetch(url)
    m = re.match(r"(.+?) Job, (.+), (.+?) - ROZEE\.PK", _title(page))
    if not m:
        return None
    title, loc, company = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
    t = text_of(page)
    a = t.find("Email to friend")
    a = a + len("Email to friend") if a > 0 else t.find("Job Description")
    sk = re.compile(r"\n\s*Skills\s*\n").search(t, a)
    s = sk.start() if sk else -1
    d = t.find("Job Details", a)
    end = min([i for i in (s, d) if i > 0] or [a + 6000])
    desc = t[a:end].strip()
    skills = ""
    if 0 < s < d:
        skills = ", ".join(x.strip() for x in t[sk.end():d].split("\n") if x.strip())[:600]
    info = {}
    if d > 0:
        block = t[d: d + 1500]
        for k in _ROZEE_KEYS:
            mm = re.search(re.escape(k) + r":\s*\n?\s*([^\n]+)(\n\s*[^\n:]{2,30}(?=\n))?", block)
            if mm:
                v = mm.group(1).strip()
                if v.endswith(",") and mm.group(2):  # "Lahore ,\n Pakistan"
                    v += " " + mm.group(2).strip()
                info[k] = re.sub(r"\s+", " ", v).replace(" ,", ",").strip(" ,")
    facts = "\n".join(f"{k}: {v}" for k, v in info.items())
    text = desc + (f"\n\nSkills: {skills}" if skills else "") + (f"\n\nJob details:\n{facts}" if facts else "")
    return {"title": title, "company": company, "location": info.get("Job Location") or loc,
            "description": text, "posted": info.get("Posting Date", ""), "deadline": info.get("Apply Before", "")}


def rozee(pages: int = 1, queries: list[str] | None = None, max_jobs: int = 60, log=print) -> list[dict]:
    links = []
    for q in queries or ROZEE_QUERIES:
        try:
            page = fetch(f"https://www.rozee.pk/job/jsearch/q/{urllib.parse.quote(q.replace(' ', '-'))}")
        except FeedError as e:
            log(f"[!] Rozee search '{q}': {e}")
            continue
        found = re.findall(r'href="//www\.rozee\.pk/([a-z0-9-]+)-jobs-(\d+)', page)
        found += re.findall(r'"permaLink":"([a-z0-9-]+)-jobs-(\d+)"', page)  # list embedded as JSON
        for slug, jid in found:
            url = f"https://www.rozee.pk/{slug}-jobs-{jid}"
            if url not in links and not _ROZEE_SKIP.search(slug):
                links.append(url)
    out = []
    for url in links[:max_jobs]:
        try:
            d = rozee_detail(url)
        except FeedError:
            continue
        if d:
            out.append(job("rozee", url.rsplit("-", 1)[1], d["title"], d["company"], url, location=d["location"],
                           description=d["description"], posted=d["posted"]))
    return out


SITES = {"mustakbil": mustakbil, "brightspyre": brightspyre, "bayt": bayt}


def collect(sites: list[str] | None = None, pages: int = 2, log=print) -> list[dict]:
    """Jobs from the selected boards (default: all). One broken site never stops the others."""
    out = []
    for name in sites or ["rozee", *SITES]:
        try:
            got = rozee(log=log) if name == "rozee" else SITES[name](pages)
            log(f"[ok] {name:<12} {len(got):>3} jobs")
            out += got
        except Exception as e:  # noqa: BLE001
            log(f"[!] {name}: {type(e).__name__}: {e}")
    return out
