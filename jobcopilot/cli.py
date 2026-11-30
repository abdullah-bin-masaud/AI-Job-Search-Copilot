"""AI Job-Search Copilot: find jobs that fit you, see the gap, write truthful applications. Applies to nothing.

    python -m jobcopilot find   --profile examples/profile.example.json [--sources pakistan,companies,remote]
    python -m jobcopilot match  --profile examples/profile.example.json --job examples/job_posting.txt
    python -m jobcopilot tailor --profile examples/profile.example.json --job examples/job_posting.txt \
                                --title "Associate Software Engineer" --company "Example Tech"
"""
import argparse
import json
import sys
from pathlib import Path

from . import ats, llm, pipeline, tailor


def _load(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def cmd_find(a) -> int:
    profile = _load(a.profile) if a.profile else None
    stats = pipeline.run(profile, a.sources.split(","), Path(a.out), a.min_salary, a.max_years, a.min_match)
    print(f"\n{stats['jobs']} jobs with full descriptions, {stats['contacts']} contacts. "
          f"Dropped: {dict(sorted(stats['dropped'].items(), key=lambda kv: -kv[1])[:6])}")
    print(f"Open {Path(a.out) / 'JOB_LIST.html'}")
    return 0


def cmd_match(a) -> int:
    profile, text = _load(a.profile), Path(a.job).read_text(encoding="utf-8")
    reqs = ats.extract(text)
    m = ats.match(reqs, profile)
    print(f"CV match: {m['score']}% ({m['verdict']})")
    print(f"  matched:          {', '.join(m['matched']) or '-'}")
    print(f"  missing (must):   {', '.join(m['missing_must']) or '-'}")
    print(f"  missing (nice):   {', '.join(m['missing_nice']) or '-'}")
    print(f"  years asked: {m['years'] if m['years'] is not None else 'not stated'} | degree mentioned: {'yes' if m['degree'] else 'no'}")
    return 0


def cmd_tailor(a) -> int:
    profile = _load(a.profile)
    job = {"title": a.title, "company": a.company, "description": Path(a.job).read_text(encoding="utf-8")}
    r = tailor.tailor(profile, job)
    print(f"CV match {r['ats']['score']}% | written by: {r['mode']}")
    if r["summary"]:
        print(f"\nSummary:\n{r['summary']}")
    print(f"\nCover letter:\n{r['cover_letter']}")
    if a.out:
        Path(a.out).write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    llm.load_dotenv()
    ap = argparse.ArgumentParser(prog="jobcopilot", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("find", help="collect, filter and rank jobs into an HTML/CSV list")
    f.add_argument("--profile")
    f.add_argument("--sources", default="pakistan,companies,remote")
    f.add_argument("--out", default="out")
    f.add_argument("--min-salary", type=int, default=50000, help="PKR per month; posts without a salary are kept")
    f.add_argument("--max-years", type=int, default=2)
    f.add_argument("--min-match", type=int, default=0, help="drop jobs below this CV match %%")
    f.set_defaults(fn=cmd_find)
    m = sub.add_parser("match", help="ATS-style gap report for one job posting")
    m.add_argument("--profile", required=True)
    m.add_argument("--job", required=True, help="text file with the job description")
    m.set_defaults(fn=cmd_match)
    t = sub.add_parser("tailor", help="truthful summary + cover letter for one job")
    t.add_argument("--profile", required=True)
    t.add_argument("--job", required=True)
    t.add_argument("--title", required=True)
    t.add_argument("--company", required=True)
    t.add_argument("--out")
    t.set_defaults(fn=cmd_tailor)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
