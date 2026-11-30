# AI Job-Search Copilot

[![tests](https://github.com/abdullah-bin-masaud/AI-Job-Search-Copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/abdullah-bin-masaud/AI-Job-Search-Copilot/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-blue) ![deps](https://img.shields.io/badge/dependencies-standard%20library%20only-success)
![LLMs](https://img.shields.io/badge/LLMs-Groq%20%7C%20Gemini%20%7C%20OpenRouter%20%7C%20Ollama-8a2be2) ![License](https://img.shields.io/badge/license-MIT-green)

A job-search assistant for fresh graduates that does the slow parts well and the risky parts not at all:

1. **find**: collects jobs from public sources (Pakistani job boards, employers' own job boards, remote
   job APIs), keeps only roles that fit (IT, entry level to 2 years, salary floor), extracts requirements and
   responsibilities, ranks every job by **how well your CV matches it**, and writes a searchable HTML/CSV list.
2. **match**: an ATS-style gap report for one posting: what you match, what is missing (must-have vs nice-to-have).
3. **tailor**: a CV summary and cover letter for one job written by a free LLM, with a **truth check**: any
   skill or technical term that is not in your profile gets the draft rejected; after one retry the tool falls
   back to a deterministic template rather than send something untrue.

It never applies, never sends email and never automates LinkedIn or any site that forbids bots. It reads public
pages politely (honest User-Agent, robots.txt respected, rate-limited) and uses documented job-board APIs.

## Example
```console
$ python -m jobcopilot match --profile examples/profile.example.json --job examples/job_posting.txt
CV match: 80% (strong)
  matched:          Python, REST API, Unit Testing, Docker, SQL, FastAPI, Git, Linux
  missing (must):   Django
  missing (nice):   AWS, Redis
  years asked: 0 | degree mentioned: yes
```
`tailor` on the same job (Gemini via the free API): the first draft was accepted by the truth check because
every claim maps to the profile. Earlier, with a looser prompt, the model mentioned AWS and Redis, which the
candidate does not have; both drafts were rejected and the template was used. Full output:
[docs/tailor_example.json](docs/tailor_example.json).

![Job list produced by find](docs/job_list.png)

## How it works
```mermaid
flowchart LR
    S1[Rozee / Mustakbil / Bayt / BrightSpyre] --> C[collect]
    S2[employer boards: Workable, Pinpoint,<br/>JazzHR, Simplicant, Greenhouse] --> C
    S3[remote APIs: Remotive, RemoteOK,<br/>Himalayas, Jobicy, Arbeitnow, WWR] --> C
    C --> F{filters<br/>IT role, level, years,<br/>salary, location}
    F --> M[ATS match vs profile<br/>score + missing skills]
    M --> R[HTML + CSV list<br/>requirements, links, emails]
    P[profile.json] --> M
    P --> T[tailor: LLM draft] --> V{truth check} -- ok --> O[summary + cover letter]
    V -- invented claims --> T
    V -- still failing --> TPL[template]
```

| Module | What it does |
|---|---|
| `sources/` | polite HTTP collectors: Pakistani boards (robots.txt checked), employer boards (public APIs), remote job APIs |
| `rules.py` | salary parsing (PKR/USD, monthly/annual, "45k", "1.2 lac"), experience (the *highest* stated requirement decides), level, requirement/responsibility extraction |
| `ats.py` | ~250-term skill vocabulary with aliases; must-have vs nice-to-have; match score and gaps |
| `truth.py` | rejects skills and technical tokens that are not in the profile |
| `llm.py` | one client for Groq, Gemini, OpenRouter (free models only) and Ollama; picks current models from `/models`, falls back across providers on rate limits, errors or retired models; scrubs emails/phones before sending |
| `report.py` | searchable HTML list (filters: source, new, has email, salary stated) + CSV |

## Quick start
```bash
git clone https://github.com/abdullah-bin-masaud/AI-Job-Search-Copilot && cd AI-Job-Search-Copilot
cp examples/profile.example.json profile.json        # replace with YOUR true details
cp .env.example .env                                 # optional: a free Groq or Gemini key for `tailor`
python -m jobcopilot find --profile profile.json     # -> out/JOB_LIST.html
python -m jobcopilot match --profile profile.json --job posting.txt
python -m jobcopilot tailor --profile profile.json --job posting.txt --title "..." --company "..."
pytest -q
```
No packages are needed to run it (Python standard library only); `pytest` for the tests.

Options for `find`: `--sources pakistan,companies,remote`, `--min-salary 50000` (PKR/month; posts without a
salary are kept and marked), `--max-years 2`, `--min-match 40`. Add employers in
`jobcopilot/sources/companies_pk.json`.

## Background
This is the public, cleaned-up core of a personal job-search automation I built for myself and friends. The
private version also handled email outreach and LinkedIn; those parts are deliberately left out: they carry
account-ban risk and, honestly, measured results showed that targeted applications beat volume.

## License
MIT. Job data belongs to the sites it comes from; the tool only links to the original postings.
