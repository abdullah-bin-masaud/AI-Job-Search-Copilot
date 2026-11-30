import json
from pathlib import Path

import pytest

from jobcopilot import ats, llm, pipeline, tailor
from jobcopilot import rules as R
from jobcopilot.truth import unknown_skills, unknown_tech_tokens

ROOT = Path(__file__).resolve().parents[1]
PROFILE = json.loads((ROOT / "examples" / "profile.example.json").read_text(encoding="utf-8"))
JOB = (ROOT / "examples" / "job_posting.txt").read_text(encoding="utf-8")


# ---------------------------------------------------------------- filter rules
def test_salary_parsing():
    assert R.parse_salary("Salary: PKR 60,000 - 80,000 per month")["high"] == 80000
    assert R.parse_salary("Package Rs. 45k-70k")["low"] == 45000
    assert R.parse_salary("Salary PKR 1,200,000 per annum")["high"] == 100000
    assert R.parse_salary("Compensation $500 per month")["high"] == 500 * R.USD_TO_PKR
    assert R.parse_salary("We raised $20M in 2025") is None


def test_experience_uses_the_highest_requirement():
    assert R.judge("SQA Engineer", "3+ years of QA experience, including 2+ years in healthcare")["reason"] == "needs 3+ years"
    assert R.judge("Python Developer", "1-2 years of experience")["keep"]
    assert R.judge("Senior Python Developer", "")["reason"] == "senior title"
    assert R.judge("Sales Executive", "")["reason"] == "not an IT role"
    assert "salary below" in R.judge("Web Developer Intern", "Stipend: 20,000 per month")["reason"]


def test_requirements_and_responsibilities_extracted():
    assert "Familiarity with FastAPI or Django" in R.requirements(JOB)
    assert "Build and maintain REST APIs in Python" in R.responsibilities(JOB)


# ---------------------------------------------------------------- ATS match
def test_ats_gap_report():
    m = ats.match(ats.extract(JOB), PROFILE)
    assert {"Python", "SQL", "FastAPI", "Docker", "Git", "Linux"} <= set(m["matched"])
    assert set(m["missing_nice"]) == {"AWS", "Redis"}        # "is a plus" lines are nice-to-have
    assert m["years"] == 0 and m["degree"] and m["verdict"] == "strong"


# ---------------------------------------------------------------- truthfulness
def test_truth_checks_catch_invented_skills():
    assert unknown_skills("Experienced with Kubernetes and Python", PROFILE) == ["Kubernetes"]
    assert unknown_tech_tokens("Built REST APIs with FastAPI", json.dumps(PROFILE).lower()) == []   # plural ok
    assert "tensorflow" in unknown_tech_tokens("Trained TensorFlow models", json.dumps(PROFILE).lower())


def test_tailor_rejects_invented_skills_then_falls_back(monkeypatch):
    calls = []

    def fake(system, user, **kw):
        calls.append(user)
        return {"summary": "Python and AWS expert", "cover_letter": "Dear team, I use AWS daily. Regards"}
    monkeypatch.setattr(llm, "ask_json", fake)
    r = tailor.tailor(PROFILE, {"title": "Backend Engineer", "company": "X", "description": JOB}, log=lambda *_: None)
    assert r["mode"] == "template" and len(calls) == 2           # one retry with the violations, then template
    assert "REJECTED" in calls[1] and "AWS" not in r["cover_letter"]


def test_tailor_accepts_truthful_draft(monkeypatch):
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: {
        "summary": "Python developer who built REST APIs with FastAPI and PostgreSQL.",
        "cover_letter": "Dear Hiring Team, I built a Library Management API with FastAPI and Docker. Kind regards"})
    r = tailor.tailor(PROFILE, {"title": "Backend Engineer", "company": "X", "description": JOB}, log=lambda *_: None)
    assert r["mode"] == "ai" and "Library Management API" in r["cover_letter"]


def test_tailor_without_ai_uses_template(monkeypatch):
    def down(*a, **k):
        raise llm.NoLLM("offline")
    monkeypatch.setattr(llm, "ask_json", down)
    r = tailor.tailor(PROFILE, {"title": "Backend Engineer", "company": "X", "description": JOB}, log=lambda *_: None)
    assert r["mode"] == "template" and "Backend Engineer" in r["cover_letter"]


# ---------------------------------------------------------------- LLM client
def test_model_picking_and_privacy():
    groq = llm.PROVIDERS[0]
    assert llm.pick_model(groq, ["whisper-large-v3", "openai/gpt-oss-20b", "openai/gpt-oss-120b"]) == "openai/gpt-oss-120b"
    router = llm.PROVIDERS[2]
    assert llm.pick_model(router, ["meta/llama-3.3-70b", "meta/llama-3.3-70b:free"]) == "meta/llama-3.3-70b:free"
    with pytest.raises(llm.NoLLM):
        llm.pick_model(router, ["paid-model"])
    s = llm.Scrubber()
    text = s.scrub("Mail ayesha@example.com or call +92 300 1234567")
    assert "example.com" not in text and "1234567" not in text
    assert s.restore(text) == "Mail ayesha@example.com or call +92 300 1234567"


def test_no_provider_raises(monkeypatch):
    for v in ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(llm, "PROVIDERS", [p for p in llm.PROVIDERS if p.key_env])
    with pytest.raises(llm.NoLLM):
        llm.ask("s", "u")


# ---------------------------------------------------------------- pipeline item
def test_make_item_has_match_and_contacts():
    job = {"title": "Associate Software Engineer", "company": "Example Tech", "url": "https://example.com/job/1",
           "description": JOB + "\nSend your CV to careers@exampletech.pk", "source": "rozee"}
    jd = R.judge(job["title"], job["description"])
    gap = ats.match(ats.extract(job["description"]), PROFILE)
    it = pipeline.make_item("Job board", job, jd, gap)
    assert it["emails"] == ["careers@exampletech.pk"] and it["how"].startswith("Email your CV")
    assert it["match_score"] == gap["score"] and "CV match" in it["extra"] and it["complete"]
    assert it["salary"] == "PKR 80,000 - 110,000/month"
    assert pipeline._remote_ok({"location": "Worldwide"}) and not pipeline._remote_ok({"location": "USA only"})
