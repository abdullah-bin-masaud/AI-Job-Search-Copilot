"""Truthfulness guards: the AI may select / reorder / reword, never invent.

Rule: every tech-looking token (YOLO, PyTorch, C++, PIC18, ROC-AUC ...) in generated text
must already appear somewhere in the candidate profile. Referenced experience/project ids and
skills must exist in the master.
"""
import json
import re

PLACEHOLDER_RE = re.compile(r"\[[^\]]{1,40}\]|\{\{|<[A-Za-z ]+>|lorem ipsum|\bTODO\b", re.I)
_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9+#./&-]*")


def corpus_of(master: dict) -> str:
    return json.dumps({k: v for k, v in master.items() if not k.startswith("_")}, ensure_ascii=False).lower()


def _looks_technical(tok: str) -> bool:
    rest = tok[1:]
    return bool(re.search(r"[A-Z]", rest) or re.search(r"[0-9+#]", tok))


def unknown_tech_tokens(text: str, corpus: str, extra_allowed: str = "") -> list[str]:
    bad = []
    for tok in _TOKEN_RE.findall(text):
        tok = tok.strip(".,/&-")
        if len(tok) < 2 or not _looks_technical(tok):
            continue
        low = tok.lower()
        if low in corpus or low in extra_allowed or (low.endswith("s") and low[:-1] in corpus):
            continue  # plural of a known term ("APIs") is fine
        if low not in bad:
            bad.append(low)
    return bad


def unknown_skills(text: str, master: dict) -> list[str]:
    """Known tech skills (ATS vocabulary) mentioned in `text` that the master CV doesn't show anywhere.

    Catches plain-looking words the token check misses (Kubernetes, Terraform, Django...)."""
    from .ats import candidate_terms, find_terms
    have = candidate_terms(master)
    return [t for t in find_terms(text) if t not in have]


def validate_tailored(tailored: dict, master: dict) -> list[str]:
    """Return a list of human-readable violations (empty list == OK)."""
    problems = []
    corpus = corpus_of(master)
    exp_ids = {e["id"] for e in master["experience"]}
    proj_ids = {p["id"] for p in master["projects"]}

    for e in tailored.get("experience", []):
        if e.get("id") not in exp_ids:
            problems.append(f"unknown experience id {e.get('id')!r}")
    for p in tailored.get("projects", []):
        if p.get("id") not in proj_ids:
            problems.append(f"unknown project id {p.get('id')!r}")

    chunks = [tailored.get("summary", "")]
    for section in ("experience", "projects"):
        for item in tailored.get(section, []):
            chunks.extend(item.get("bullets", []))
    text = "\n".join(chunks)
    bad = unknown_tech_tokens(text, corpus)
    if bad:
        problems.append("terms not present in master CV (invented?): " + ", ".join(bad))
    extra = unknown_skills(tailored.get("summary", ""), master)
    if extra:
        problems.append("summary claims skills not in master CV: " + ", ".join(extra))
    if PLACEHOLDER_RE.search(text):
        problems.append("placeholder text left in output")
    if len(tailored.get("summary", "").split()) > 75:
        problems.append("summary longer than 75 words")
    return problems


def validate_email(subject: str, body: str, max_words: int = 220) -> list[str]:
    problems = []
    if PLACEHOLDER_RE.search(subject + body):
        problems.append("placeholder text left in email")
    if len(body.split()) > max_words:
        problems.append(f"email body over {max_words} words")
    if not body.strip() or not subject.strip():
        problems.append("empty subject or body")
    return problems
