"""Rules for the job hunt list: salary, experience, level, links and the keep/reject decision.

Target (set by the user, 30 Nov 2026):
  * IT / software / engineering roles in Pakistan or remote-open-to-Pakistan
  * fresh graduate, graduate engineer, trainee, intern, entry level, or 1-2 years experience
  * salary at least PKR 50,000 a month (no maximum). A post that does not state a salary is KEPT and marked
    "not stated", because most Pakistani posts never show one.
"""
import re

# Only years tied to "experience" count, so "25+ years in business" (company age) is ignored.
_RANGE = r"(?:(?:to|-|–)\s*\d{1,2}\s*)?"
_EXP_PATTERNS = [
    re.compile(r"(\d{1,2})\s*\+?\s*" + _RANGE + r"(?:years?|yrs?)[^.\n]{0,25}?(?:experience|exp\b)", re.I),
    re.compile(r"experience[^.\n]{0,30}?(\d{1,2})\s*\+?\s*" + _RANGE + r"(?:years?|yrs?)", re.I),
]
_SENIOR_RE = re.compile(
    r"\b(senior|sr\.?|lead|principal|staff|head|manager|director|architect|"
    r"team lead|tech lead|vp)\b", re.I)
_IT_TITLE_RE = re.compile(
    r"software|developer|programmer|engineer|devops|data|analyst|\bit\b|\bqa\b|tester|\bweb\b|\bapp\b|"
    r"network|cloud|\bai\b|machine learning|full.?stack|support|system|technical|embedded|firmware|"
    r"security|database|python|java|react|node", re.I)
_NON_IT_RE = re.compile(
    r"civil|mechanical|chemical|construction|quantity surveyor|accountant|sales|marketing|nurse|driver|"
    r"teacher|hr executive|recruiter|call center|electrician|plumber|surveyor|merchandiser|"
    r"business develop|business development|bdm?|seo|social media|content (?:writer|creator)|"
    r"graphic|video edit|copywriter|telesales|customer service|data entry|sales|marketing|"
    r"office engineer|site engineer|structural|architect(?!ure)|draftsman|hvac|procurement|logistics|"
    r"avionics|petroleum|textile|biomedical|admin officer", re.I)

MIN_SALARY_PKR = 50_000
MAX_YEARS = 2
USD_TO_PKR = 280

# ---------------------------------------------------------------- salary
_NUM = r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k\b|lacs?\b|lakhs?\b|lac\b|m\b|million\b)?"
_CUR = r"(pkr|rs\.?|rupees|usd|us\$|\$)"
_SAL_KEY = re.compile(r"salary|package|compensation|stipend|remuneration|pay\s*(?:range|scale)?\b|ctc|"
                      r"per\s+month|/\s*month|monthly", re.I)
_CUR_NUM = re.compile(_CUR + r"\s*" + _NUM + r"(?:\s*(?:-|–|to)\s*" + _CUR + r"?\s*" + _NUM + r")?", re.I)
_NUM_CUR = re.compile(_NUM + r"(?:\s*(?:-|–|to)\s*" + _NUM + r")?\s*" + r"(pkr|rs\.?|rupees|usd|\$)", re.I)
_YEARLY = re.compile(r"per\s+(?:annum|year)|annual|yearly|/\s*(?:yr|year)|a\s+year|p\.?a\.?\b", re.I)
_HOURLY = re.compile(r"per\s+hour|/\s*(?:hr|hour)|hourly|an\s+hour", re.I)
_UNPAID = re.compile(r"\bunpaid\b|no stipend|without stipend", re.I)


def _to_num(raw: str, unit: str | None) -> float:
    v = float(raw.replace(",", ""))
    u = (unit or "").lower()
    if u == "k":
        v *= 1_000
    elif u.startswith("lac") or u.startswith("lakh"):
        v *= 100_000
    elif u in ("m", "million"):
        v *= 1_000_000
    return v


def _monthly(value: float, usd: bool, window: str) -> float:
    if usd:
        value *= USD_TO_PKR
    if _HOURLY.search(window):
        value *= 160
    elif _YEARLY.search(window) or value >= 1_500_000:  # PKR 1.5M+ "a month" is not an entry-level salary
        value /= 12
    return value


def parse_salary(text: str) -> dict | None:
    """Monthly PKR range stated in a post: {low, high, text} or None when no salary is stated."""
    if _UNPAID.search(text or ""):
        return {"low": 0, "high": 0, "text": "unpaid"}
    best = None
    for rx in (_CUR_NUM, _NUM_CUR):
        for m in rx.finditer(text or ""):
            g = m.groups()
            if rx is _CUR_NUM:
                cur, a, ua, _cur2, b, ub = g
            else:
                a, ua, b, ub, cur = g
            usd = "$" in cur or "usd" in cur.lower()
            window = text[max(0, m.start() - 80): m.end() + 40]
            lo = _to_num(a, ua or ub)
            hi = _to_num(b, ub) if b else lo
            if not usd and lo < 1000 and not (ua or ub):
                continue  # "Rs 5" or a list number, not a salary
            if usd and not _SAL_KEY.search(window) and not _HOURLY.search(window) and not _YEARLY.search(window):
                continue  # "$2B company", funding round...
            lo, hi = _monthly(lo, usd, window), _monthly(hi, usd, window)
            if not (5_000 <= hi <= 3_000_000):
                continue
            cand = {"low": int(min(lo, hi)), "high": int(max(lo, hi)), "text": m.group(0).strip()}
            if not best or cand["high"] > best["high"]:
                best = cand
    if best:
        return best
    # "Salary: 60,000 - 80,000" (no currency mark, but next to the word salary)
    for m in _SAL_KEY.finditer(text or ""):
        seg = text[m.end(): m.end() + 45]
        n = re.search(_NUM + r"(?:\s*(?:-|–|to)\s*" + _NUM + r")?", seg)
        if not n:
            continue
        a, ua, b, ub = n.groups()
        lo = _to_num(a, ua or ub)
        hi = _to_num(b, ub) if b else lo
        if 10_000 <= hi <= 3_000_000 or (ua or ub):
            window = text[m.start(): m.end() + 80]
            lo, hi = _monthly(lo, False, window), _monthly(hi, False, window)
            if 5_000 <= hi <= 3_000_000:
                return {"low": int(min(lo, hi)), "high": int(max(lo, hi)), "text": (m.group(0) + seg[:n.end()]).strip()}
    return None


def salary_label(sal: dict | None) -> str:
    if not sal:
        return "Not stated"
    if sal["text"] == "unpaid":
        return "Unpaid"
    if sal["low"] == sal["high"]:
        return f"PKR {sal['high']:,}/month"
    return f"PKR {sal['low']:,} - {sal['high']:,}/month"


# ---------------------------------------------------------------- experience and level
_FRESH = re.compile(r"fresh(?:er)?s?\b|fresh graduates?|recent graduates?|new grads?|graduate engineer|"
                    r"graduate trainee|no (?:prior )?experience (?:is )?required|0\s*(?:-|–|to)\s*1\s*(?:years?|yrs?)|"
                    r"entry[- ]level|internship|trainee", re.I)
_LEVEL = [
    ("Internship", re.compile(r"\bintern(ship)?s?\b", re.I)),
    ("Graduate engineer", re.compile(r"graduate (?:engineer|trainee)|\bget\b|management trainee|\bmto\b|"
                                     r"trainee engineer|fresh graduate", re.I)),
    ("Trainee", re.compile(r"\btrainee\b|apprentice", re.I)),
    ("Junior", re.compile(r"\bjunior\b|\bjr\.?\b", re.I)),
    ("Associate", re.compile(r"\bassociate\b", re.I)),
    ("Entry level", re.compile(r"entry[- ]level|fresher|\bgrad\b|graduate", re.I)),
]


def min_years(text: str) -> int | None:
    years = [int(m.group(1)) for pat in _EXP_PATTERNS for m in pat.finditer(text or "")]
    years = [y for y in years if y <= 15]
    # the highest stated need decides: "3+ years of QA, including 2+ years in healthcare" needs 3
    return max(years) if years else None


_MAX_EXP = re.compile(r"maximum experience\s*:?\s*(\d{1,2})\s*(?:years?|yrs?)", re.I)


def experience_label(title: str, text: str) -> tuple[str, int | None]:
    mx = _MAX_EXP.search(text or "")
    text = _MAX_EXP.sub(" ", text or "")  # "Maximum Experience: 2 Years" is a ceiling, not a requirement
    y = min_years(f"{title}\n{text}")
    if y is None and mx:
        return f"Up to {mx.group(1)} years", 0
    if y is None:
        return ("Fresh / entry" if _FRESH.search(f"{title} {text[:3000]}") else "Not stated"), None
    if y == 0:
        return "Fresh / entry", 0
    return f"{y}+ years", y


def level_of(title: str, text: str = "") -> str:
    cl = re.search(r"career level\s*:\s*([^\n]{3,40})", text or "", re.I)
    for name, rx in _LEVEL:
        if rx.search(title):
            return name
    if cl:
        return cl.group(1).strip()
    for name, rx in _LEVEL:
        if rx.search(title):
            return name
    for name, rx in _LEVEL:
        if rx.search(text[:1500]):
            return name
    return "Not stated"


# ---------------------------------------------------------------- links and text
_URL = re.compile(r"https?://[^\s<>\"')\]]+", re.I)
_APPLY_HOST = re.compile(r"forms\.gle|docs\.google\.com/forms|lnkd\.in|bit\.ly|tinyurl|forms\.office|"
                         r"workable|greenhouse|lever\.co|ashbyhq|pinpointhq|applytojob|simplicant|bamboohr|"
                         r"zohorecruit|recruitee|breezy|smartrecruiters|career|jobs?\b|hiring|apply|rozee\.pk|"
                         r"mustakbil|bayt\.com", re.I)


def links_in(text: str) -> list[str]:
    out = []
    for u in _URL.findall(text or ""):
        u = u.rstrip(".,;:!?")
        if "linkedin.com" in u.lower() and "/jobs/" not in u.lower():
            continue  # profile / hashtag links, not apply links
        if u not in out:
            out.append(u)
    out.sort(key=lambda u: not _APPLY_HOST.search(u))
    return out[:5]


_BULLETS = re.compile(r"\s*(?:[•●▪◦■►✓✔✅☑🔹🔸🔷🔶➡👉📌⭐✨💡🎯]|️|(?<=\s)[-*]\s)\s*")
_HEAD = re.compile(
    r"^\W*((?:required|preferred|minimum|basic|essential|desired|key|job)\s+(?:qualifications?|requirements?|skills?)"
    r"(?:\s+(?:and|&)\s+\w+)?|requirements?|qualifications?|skills(?:\s*(?:required|&|and)\s*\w*)?|"
    r"technical skills|must[- ]haves?|eligibility(?: criteria)?|criteria|who you are|what you bring|"
    r"what (?:we(?:'|’)re|we are) looking for|what you(?:'|’)ll need|you (?:should )?have|you will need|"
    r"nice to have|preferred(?: qualifications)?|education|experience required)\b\s*[:\-–]?\s*(.*)$", re.I)
_STOP = re.compile(
    r"^\W*(responsibilit\w*|key responsibilit\w*|what you(?:'|’)ll do|duties|job duties|role overview|benefits|perks|"
    r"we offer|what we offer|about (?:us|the company|the role)|how to apply|why join|compensation|salary|"
    r"location|job type|working hours|timing)\b", re.I)
_REQ_LINE = re.compile(r"experience|degree|bachelor|\bbs\b|bsc|\bbe\b|graduate|knowledge|proficien|familiar|"
                       r"understanding|skill|ability to|hands-on|expertise|must|required|strong|good command|"
                       r"\byears?\b|certif", re.I)


def _lines(text: str) -> list[str]:
    t = _BULLETS.sub("\n", text or "")
    return [re.sub(r"\s+", " ", ln).strip(" -–—:|>") for ln in t.split("\n")]


_RESP_HEAD = re.compile(
    r"^\W*(responsibilit\w*|key responsibilit\w*|duties(?: (?:and|&) responsibilities)?|job duties|"
    r"what you(?:'|’)ll do|what you will do|your role|role overview|day[- ]to[- ]day|the role)\b\s*[:\-–]?\s*(.*)$",
    re.I)


def _section(text: str, head: re.Pattern, n: int) -> list[str]:
    """Lines under a heading matched by `head`, until the next heading of any kind."""
    out, on = [], False
    for ln in _lines(text):
        if not ln:
            continue
        h = head.match(ln)
        if h and (len(ln) < 80 or ":" in ln[:40]):
            on = True
            rest = ln.split(":", 1)[1].strip() if ":" in ln else ""
            if len(rest) >= 8:
                out.append(rest)
            continue
        other = next((m for m in (_HEAD.match(ln), _RESP_HEAD.match(ln), _STOP.match(ln)) if m), None)
        if other and len(ln) < 60:
            on = False
            continue
        if on and 6 <= len(ln) <= 220 and "@" not in ln and not ln.startswith("#"):
            out.append(ln)
        if len(out) >= n * 2:
            break
    return out


def _dedupe(lines: list[str], n: int) -> list[str]:
    seen, res = set(), []
    for ln in lines:
        k = ln.lower()[:60]
        if k not in seen:
            seen.add(k)
            res.append(ln if len(ln) <= 200 else ln[:199] + "…")
    return res[:n]


def responsibilities(text: str, n: int = 8) -> list[str]:
    return _dedupe(_section(text, _RESP_HEAD, n), n)


MIN_DESC_CHARS = 120  # a job entry needs at least this much real description to be listed


def has_description(text: str) -> bool:
    words = re.findall(r"[A-Za-z]{2,}", text or "")
    return len(re.sub(r"\s+", " ", text or "").strip()) >= MIN_DESC_CHARS and len(words) >= 18


def requirements(text: str, n: int = 10) -> list[str]:
    """The 'Requirements / Qualifications / Skills' lines of a job post (falls back to requirement-like lines)."""
    out = _section(text, _HEAD, n)
    if not out:
        sents = [s.strip() for ln in _lines(text) for s in re.split(r"(?<=[.!?])\s+", ln)]
        out = [ln for ln in sents if 15 <= len(ln) <= 220 and _REQ_LINE.search(ln) and "@" not in ln
               and not ln.startswith("#") and not _STOP.match(ln)]
    return _dedupe(out, n)


def details(text: str, n: int = 3500) -> str:
    """Full description, cleaned for reading (line breaks kept)."""
    t = re.sub(r"[\U0001F300-\U0001FAFF️]+", " ", text or "")
    t = re.sub(r"(?:#\w+\s*){4,}", " ", t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n\s*\n\s*\n+", "\n\n", t).strip()
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0] + "…"


def short(text: str, n: int = 320) -> str:
    t = re.sub(r"[\U0001F300-\U0001FAFF☀-➿️]+", " ", text or "")
    t = re.sub(r"(?:#\w+\s*){3,}", " ", t)  # hashtag walls
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0] + "…"


# ---------------------------------------------------------------- decision
def judge(title: str, text: str, min_salary: int = MIN_SALARY_PKR, max_years: int = MAX_YEARS,
          it_checked: bool = False) -> dict:
    """{keep, reason, experience, years, level, salary, salary_label}. `it_checked`: caller already knows it's IT."""
    title = title or ""
    exp, years = experience_label(title, text)
    sal = parse_salary(text)
    res = {"experience": exp, "years": years, "level": level_of(title, text), "salary": sal,
           "salary_label": salary_label(sal), "keep": False, "reason": ""}
    if _NON_IT_RE.search(title):
        res["reason"] = "not an IT role"
    elif not it_checked and not _IT_TITLE_RE.search(title):
        res["reason"] = "not an IT role"
    elif _SENIOR_RE.search(title) and not re.search(r"associate|junior|trainee|intern", title, re.I):
        res["reason"] = "senior title"
    elif years is not None and years > max_years:
        res["reason"] = f"needs {years}+ years"
    elif sal and sal["high"] < min_salary:
        res["reason"] = f"salary below PKR {min_salary:,} ({salary_label(sal)})"
    else:
        res["keep"] = True
    return res
