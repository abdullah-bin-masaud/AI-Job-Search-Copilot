"""Truthful tailoring: an ATS gap report, a tailored summary and a cover letter for one job.

The AI may only select, order and reword what is already in the candidate profile. Every draft is checked by
`truth.py`; any skill or technical term that is not in the profile makes the draft fail, the AI gets one retry
with the exact violations, and if it still invents something the deterministic template is used instead.
"""
from . import ats, llm
from .truth import PLACEHOLDER_RE, corpus_of, unknown_skills, unknown_tech_tokens

SYSTEM = (
    "You write job-application text for a candidate. STRICT RULES: use only facts, skills, tools and projects "
    "that appear in the CANDIDATE PROFILE. Never add a skill, tool, employer, metric or year that is not there. "
    "Do not mention any skill or tool the candidate lacks (not even as 'keen to learn'): write only about strengths that are in the profile. "
    "Plain, specific, professional English; no clichés like 'passionate' or 'dynamic'."
)


def _profile_text(profile: dict) -> str:
    lines = [f"Name: {profile.get('personal', {}).get('name', '')}", "Skills: " + ", ".join(profile.get("skills", []))]
    for e in profile.get("experience", []):
        lines.append(f"Experience: {e.get('title')} at {e.get('org')} ({e.get('dates', '')}): " + " ".join(e.get("bullets", [])))
    for p in profile.get("projects", []):
        lines.append(f"Project: {p.get('name')} [{p.get('tech', '')}]: " + " ".join(p.get("bullets", [])))
    for ed in profile.get("education", []):
        lines.append(f"Education: {ed.get('degree')}, {ed.get('school')} ({ed.get('dates', '')})")
    return "\n".join(lines)


def check(text: str, profile: dict) -> list[str]:
    problems = []
    bad = unknown_tech_tokens(text, corpus_of(profile))
    if bad:
        problems.append("terms not in the profile: " + ", ".join(bad))
    extra = unknown_skills(text, profile)
    if extra:
        problems.append("skills not in the profile: " + ", ".join(extra))
    if PLACEHOLDER_RE.search(text):
        problems.append("placeholder text left in")
    return problems


def best_projects(profile: dict, wanted: list[str], n: int = 2) -> list[dict]:
    def score(p):
        have = set(ats.find_terms(" ".join([p.get("name", ""), p.get("tech", "")] + p.get("bullets", []))))
        return len(have & set(wanted))
    return sorted(profile.get("projects", []), key=score, reverse=True)[:n]


def template_letter(profile: dict, job: dict, gap: dict) -> str:
    name = profile.get("personal", {}).get("name", "")
    projects = best_projects(profile, gap["matched"] + gap["missing"])
    proj = "; ".join(f"{p['name']} ({p.get('tech', '')})" for p in projects)
    matched = ", ".join(gap["matched"][:6]) or "the core requirements"
    return (f"Dear Hiring Team,\n\nI am applying for the {job['title']} role at {job['company']}. My background "
            f"matches your requirements in {matched}. Relevant work: {proj}.\n\nI would welcome the chance to discuss "
            f"how I can contribute. My CV is attached.\n\nKind regards,\n{name}")


def tailor(profile: dict, job: dict, log=print) -> dict:
    """job = {"title", "company", "description"}. Returns gap report + summary + cover letter (+ how made)."""
    reqs = ats.extract(job["description"])
    gap = ats.match(reqs, profile)
    result = {"job": {k: job.get(k) for k in ("title", "company")}, "ats": gap, "mode": "template",
              "summary": "", "cover_letter": template_letter(profile, job, gap), "violations": []}
    prompt = (f"CANDIDATE PROFILE:\n{_profile_text(profile)}\n\nJOB: {job['title']} at {job['company']}\n"
              f"{job['description'][:5000]}\n\nThe candidate matches: {', '.join(gap['matched']) or 'none'}.\n"
              f"Do NOT mention these (the candidate does not have them): {', '.join(gap['missing']) or '-'}.\n\n"
              'Return JSON {"summary": "<=60-word CV summary for this job", '
              '"cover_letter": "<=180-word cover letter, greeting to sign-off"}')
    feedback = ""
    for attempt in range(2):
        try:
            out = llm.ask_json(SYSTEM, prompt + feedback, log=log)
        except llm.NoLLM as e:
            log(f"[tailor] AI unavailable ({e}); using the template")
            return result
        draft = f"{out.get('summary', '')}\n{out.get('cover_letter', '')}"
        problems = check(draft, profile)
        if not problems and out.get("cover_letter"):
            result.update(mode="ai", summary=out.get("summary", "").strip(), cover_letter=out["cover_letter"].strip())
            return result
        result["violations"] = problems
        log(f"[tailor] draft {attempt + 1} rejected: {'; '.join(problems)}")
        feedback = "\n\nYOUR PREVIOUS DRAFT WAS REJECTED: " + "; ".join(problems) + ". Remove those claims."
    return result
