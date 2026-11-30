"""Writes the job hunt list: JOB_LIST.html (main view), JOB_LIST.md, jobs.csv, contacts.csv.

Only jobs with a real description are listed (anything else is useless to apply to); companies' careers pages
and HR emails are not jobs, so they get their own section.
"""
import csv
import html
import json
import time
from pathlib import Path

CONTACT_KINDS = ("Career page", "HR email")
JOB_COLS = ["title", "company", "location", "level", "experience", "salary", "posted", "source", "emails",
            "apply_link", "post_link", "how", "requirements", "responsibilities", "details", "extra", "first_seen",
            "new"]
CONTACT_COLS = ["company", "location", "kind", "emails", "apply_link", "source", "description", "extra"]


def _usable(i: dict) -> bool:
    if i.get("complete"):
        return True
    # hiring posts saved before full text was kept: the post excerpt is the description (most posts are short)
    if i["kind"] == "LinkedIn hiring post" and len(i.get("description", "")) >= 120:
        if not i.get("details"):
            i["details"] = i["description"] + "\n\n(Excerpt of the LinkedIn post: its full text was not saved.)"
        return True
    return False


def _dedupe(jobs: list[dict]) -> list[dict]:
    """Same job reached twice (reposts, several searches): keep the entry with the longest description."""
    best = {}
    for j in jobs:
        k = (j["title"].lower(), (j["emails"][0] if j["emails"] else j["company"]).lower())
        if k not in best or len(j.get("details", "")) > len(best[k].get("details", "")):
            best[k] = j
    return list(best.values())


def split(items: list[dict]) -> tuple[list[dict], list[dict], int]:
    jobs = [i for i in items if i["kind"] not in CONTACT_KINDS]
    complete = _dedupe([i for i in jobs if _usable(i)])
    contacts = [i for i in items if i["kind"] in CONTACT_KINDS]
    # best CV match first; then Pakistani/company boards before remote; then posts that state a salary
    jobs_sorted = sorted(complete, key=lambda x: (-(x.get("match_score") or 0), x["priority"],
                                                  x["salary"] == "Not stated", x["company"].lower()))
    contacts_sorted = sorted(contacts, key=lambda x: (x["kind"] != "Career page", x["company"].lower()))
    return jobs_sorted, contacts_sorted, len(jobs) - len(complete)


def _cell(r: dict, c: str) -> str:
    v = r.get(c, "")
    if isinstance(v, list):
        return ("; " if c == "emails" else " | ").join(v)
    return "" if v is None else str(v)


def write(out_dir: Path, db: dict, summary: dict) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs, contacts, hidden = split(list(db["items"].values()))
    (out_dir / "hunt.json").write_text(json.dumps(db, ensure_ascii=False, indent=1), encoding="utf-8")
    for name, rows, cols in (("jobs.csv", jobs, JOB_COLS), ("contacts.csv", contacts, CONTACT_COLS)):
        with open(out_dir / name, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(cols)
            w.writerows([[_cell(r, c) for c in cols] for r in rows])
    old = out_dir / "job_list.csv"
    if old.exists():
        old.unlink()
    (out_dir / "JOB_LIST.md").write_text(markdown(jobs, contacts, hidden), encoding="utf-8")
    (out_dir / "JOB_LIST.html").write_text(page(jobs, contacts, hidden, summary), encoding="utf-8")
    return {"jobs": len(jobs), "contacts": len(contacts), "hidden_no_description": hidden}


# ---------------------------------------------------------------- markdown
def markdown(jobs: list[dict], contacts: list[dict], hidden: int) -> str:
    when = time.strftime("%d %b %Y, %H:%M")
    md = [f"# Job hunt list", "", f"Updated {when}. Nothing here has been applied to.", "",
          "Filters: IT / engineering roles · fresh graduate, graduate engineer, trainee, intern, entry level or "
          "1–2 years · salary at least PKR 50,000 a month, or not stated.", "",
          f"**{len(jobs)} jobs** with full descriptions · **{sum(1 for j in jobs if j['emails'])}** with an HR "
          f"email · **{len(contacts)}** company careers pages and HR contacts"
          + (f" · {hidden} jobs left out because they had no description" if hidden else ""), ""]
    groups = {}
    for j in jobs:
        groups.setdefault(j["kind"], []).append(j)
    n = 0
    for kind, rows in groups.items():
        md += [f"## {kind}s ({len(rows)})", ""]
        for j in rows:
            n += 1
            md.append(f"### {n}. {j['title']} — {j['company']}{'  `NEW`' if j.get('new') else ''}")
            md.append("")
            md.append("| Location | Level | Experience | Salary | Posted | Source |")
            md.append("|---|---|---|---|---|---|")
            md.append(f"| {j['location']} | {j['level'] or 'Not stated'} | {j['experience'] or 'Not stated'} | "
                      f"{j['salary']} | {j.get('posted') or '—'} | {j['source']} |")
            md.append("")
            md.append(f"**How to apply:** {j['how']}  ")
            if j["emails"]:
                md.append(f"**Email:** {', '.join(j['emails'])}  ")
            if j.get("apply_link"):
                md.append(f"**Job link:** {j['apply_link']}  ")
            if j.get("post_link"):
                md.append(f"**LinkedIn post:** {j['post_link']}  ")
            if j.get("extra"):
                md.append(f"**Note:** {j['extra']}  ")
            if j.get("requirements"):
                md += ["", "**Requirements**", ""] + [f"- {q}" for q in j["requirements"]]
            if j.get("responsibilities"):
                md += ["", "**Responsibilities**", ""] + [f"- {q}" for q in j["responsibilities"]]
            md += ["", "<details><summary>Full job description</summary>", "", j.get("details", ""), "",
                   "</details>", "", "---", ""]
    md += [f"## Company careers pages and HR contacts ({len(contacts)})", "",
           "These are not specific jobs: use them to check openings or send a CV for the role you want.", "",
           "| Company | City | Careers page / source | HR email |", "|---|---|---|---|"]
    for c in contacts:
        md.append(f"| {c['company']} | {c['location']} | {c.get('apply_link') or '—'} | "
                  f"{', '.join(c['emails']) or '—'} |")
    return "\n".join(md) + "\n"


# ---------------------------------------------------------------- html
def page(jobs: list[dict], contacts: list[dict], hidden: int, summary: dict) -> str:
    keep = ("id", "kind", "source", "title", "company", "location", "level", "experience", "salary", "emails",
            "apply_link", "post_link", "posted", "how", "requirements", "responsibilities", "details", "extra",
            "new", "first_seen", "description")
    data = json.dumps({"jobs": [{k: j.get(k) for k in keep} for j in jobs],
                       "contacts": [{k: c.get(k) for k in keep} for c in contacts], "hidden": hidden},
                      ensure_ascii=False).replace("</", "<\\/")
    return (TEMPLATE.replace("__DATA__", data).replace("__WHEN__", time.strftime("%d %b %Y, %H:%M"))
            .replace("__SUMMARY__", html.escape(json.dumps(summary, ensure_ascii=False))))


TEMPLATE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Job List</title>
<style>
:root{--bg:#f4f6f8;--card:#fff;--ink:#14171c;--mute:#5b6472;--line:#e1e5ea;--acc:#1a5fd0;--acc-ink:#fff;--soft:#eef3fb;--new:#0b7a43;--warn:#9a5b00}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#0e1116;--card:#161a21;--ink:#e7eaef;--mute:#9aa4b2;--line:#29303a;--acc:#5b9bff;--acc-ink:#0e1116;--soft:#1b2330;--new:#46d18a;--warn:#e0a24a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14.5px/1.55 "Segoe UI",system-ui,Arial,sans-serif}
.wrap{max-width:1080px;margin:0 auto;padding:0 16px}
header{padding:26px 0 14px}h1{margin:0;font-size:24px;letter-spacing:-.01em}.sub{color:var(--mute);margin-top:4px}
.stats{display:flex;flex-wrap:wrap;gap:10px;margin-top:14px}.stat{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 14px;min-width:120px}
.stat b{display:block;font-size:20px}.stat span{color:var(--mute);font-size:12.5px}
.tabs{display:flex;gap:4px;border-bottom:1px solid var(--line);margin-top:18px}.tab{border:0;background:none;color:var(--mute);padding:10px 14px;font:inherit;font-weight:600;cursor:pointer;border-bottom:2px solid transparent}
.tab.on{color:var(--acc);border-bottom-color:var(--acc)}
.tools{position:sticky;top:0;z-index:3;background:var(--bg);padding:12px 0;display:flex;flex-wrap:wrap;gap:8px;align-items:center;border-bottom:1px solid var(--line)}
.tools input[type=search]{flex:1 1 240px;padding:8px 12px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink);font:inherit}
.chip{border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:999px;padding:5px 12px;cursor:pointer;font:inherit;font-size:13px}
.chip.on{background:var(--acc);border-color:var(--acc);color:var(--acc-ink)}
.tools label{color:var(--mute);font-size:13px;display:flex;gap:5px;align-items:center}
.count{color:var(--mute);font-size:13px;margin:10px 0}
.job{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin-bottom:12px}
.head{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}.title{font-size:16.5px;font-weight:650;margin:0}
.title a{color:inherit;text-decoration:none}.title a:hover{color:var(--acc)}
.new{background:var(--new);color:#fff;border-radius:5px;font-size:11px;font-weight:700;padding:1px 6px;margin-left:8px;vertical-align:2px}
.co{color:var(--mute);margin-top:2px}.src{color:var(--mute);font-size:12.5px;text-align:right}
.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px;margin:12px 0;padding:10px 12px;background:var(--soft);border-radius:8px}
.facts div{font-size:13px}.facts span{display:block;color:var(--mute);font-size:11.5px;text-transform:uppercase;letter-spacing:.04em}
.apply{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:6px 0 4px}
.btn{display:inline-block;padding:6px 12px;border-radius:7px;border:1px solid var(--acc);color:var(--acc);text-decoration:none;font-size:13px;font-weight:600}
.btn.primary{background:var(--acc);color:var(--acc-ink)}.how{font-size:13.5px;margin:6px 0}
h4{margin:12px 0 4px;font-size:13px;text-transform:uppercase;letter-spacing:.05em;color:var(--mute)}
ul{margin:0;padding-left:20px}li{margin:2px 0}
details{margin-top:10px}summary{cursor:pointer;color:var(--acc);font-weight:600;font-size:13.5px}
.full{white-space:pre-wrap;font-size:13.5px;margin-top:8px;max-height:480px;overflow:auto;border-left:3px solid var(--line);padding:2px 0 2px 12px}
.note{color:var(--warn);font-size:13px;margin-top:6px}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden;font-size:13.5px}
th,td{text-align:left;padding:9px 12px;border-bottom:1px solid var(--line);vertical-align:top}th{background:var(--soft);font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--mute)}
td a{color:var(--acc);word-break:break-all}.tablewrap{overflow-x:auto;margin-bottom:30px}
.empty{color:var(--mute);padding:30px;text-align:center}
@media (max-width:600px){.src{text-align:left}.job{padding:14px}}
</style></head><body><div class="wrap">
<header><h1>Job list</h1>
<div class="sub">Updated __WHEN__ · nothing here has been applied to · IT / engineering · fresh graduate to 2 years · salary ≥ PKR 50,000 a month or not stated</div>
<div class="stats" id="stats"></div>
<div class="tabs"><button class="tab on" data-tab="jobs">Jobs</button><button class="tab" data-tab="contacts">Companies &amp; HR contacts</button></div></header>
<section id="jobs-view">
<div class="tools"><input type="search" id="q" placeholder="Search title, company, city, skill…">
<label><input type="checkbox" id="f-new"> New only</label><label><input type="checkbox" id="f-mail"> Has email</label>
<label><input type="checkbox" id="f-sal"> Salary stated</label><label><input type="checkbox" id="f-easy"> Easy Apply</label>
<div id="chips" style="display:flex;flex-wrap:wrap;gap:6px;width:100%"></div></div>
<div class="count" id="count"></div><div id="list"></div></section>
<section id="contacts-view" hidden>
<div class="tools"><input type="search" id="cq" placeholder="Search company or city…"></div>
<p class="count">Not specific jobs: open the careers page to see current openings, or send your CV to the HR email for the role you want.</p>
<div class="tablewrap"><table><thead><tr><th>Company</th><th>City</th><th>Careers page / source</th><th>HR email</th><th>Note</th></tr></thead><tbody id="ctable"></tbody></table></div></section>
</div>
<script>
const D = __DATA__;
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const src = re => j => re.test(j.source || "");
const GROUPS = [["All", () => true], ["Strong match (70%+)", j => (j.match_score ?? 0) >= 70],
  ["Rozee", src(/rozee/i)], ["Mustakbil", src(/mustakbil/i)], ["Bayt", src(/bayt/i)], ["BrightSpyre", src(/brightspyre/i)],
  ["Company boards", j => j.kind === "Company job board"], ["Remote", j => j.kind === "Remote job"]];
let group = "All";
const stat = (n, t) => `<div class="stat"><b>${n}</b><span>${t}</span></div>`;
document.getElementById("stats").innerHTML = stat(D.jobs.length, "jobs with full description")
  + stat(D.jobs.filter(j => (j.match_score ?? 0) >= 70).length, "strong CV match (70%+)")
  + stat(D.jobs.filter(j => j.emails.length).length, "with HR email")
  + stat(D.jobs.filter(j => !/not stated/i.test(j.salary || "Not stated")).length, "salary stated");
const chips = document.getElementById("chips");
GROUPS.forEach(([name, fn]) => { const n = D.jobs.filter(fn).length; if (!n) return;
  const b = document.createElement("button"); b.className = "chip" + (name === group ? " on" : ""); b.textContent = `${name} (${n})`;
  b.onclick = () => { group = name; chips.querySelectorAll(".chip").forEach(x => x.classList.remove("on")); b.classList.add("on"); draw(); };
  chips.appendChild(b); });
const list = arr => arr && arr.length ? `<ul>${arr.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
const subj = j => encodeURIComponent(`Application for ${j.title}`);
function card(j) {
  const link = j.apply_link ? `<a class="btn primary" href="${esc(j.apply_link)}" target="_blank" rel="noopener">${/easy apply/i.test(j.source) ? "Open (Easy Apply)" : "Open job / apply"}</a>` : "";
  const mails = j.emails.map(e => `<a class="btn" href="mailto:${esc(e)}?subject=${subj(j)}">✉ ${esc(e)}</a>`).join("");
  const post = j.post_link ? `<a class="btn" href="${esc(j.post_link)}" target="_blank" rel="noopener">View LinkedIn post</a>` : "";
  return `<article class="job"><div class="head"><div><h3 class="title">${j.apply_link ? `<a href="${esc(j.apply_link)}" target="_blank" rel="noopener">${esc(j.title)}</a>` : esc(j.title)}${j.new ? '<span class="new">NEW</span>' : ""}</h3>
    <div class="co">${esc(j.company)} · ${esc(j.location)}</div></div><div class="src">${esc(j.source)}<br>found ${esc(j.first_seen || "today")}</div></div>
    <div class="facts"><div><span>Level</span>${esc(j.level || "Not stated")}</div><div><span>Experience</span>${esc(j.experience || "Not stated")}</div>
    <div><span>Salary</span>${esc(j.salary || "Not stated")}</div><div><span>Posted</span>${esc(j.posted || "Not stated")}</div></div>
    <div class="how"><b>How to apply:</b> ${esc(j.how)}</div><div class="apply">${link}${mails}${post}</div>
    ${j.extra ? `<div class="note">⚠ ${esc(j.extra)}</div>` : ""}
    ${j.requirements && j.requirements.length ? `<h4>Requirements</h4>${list(j.requirements)}` : ""}
    ${j.responsibilities && j.responsibilities.length ? `<h4>Responsibilities</h4>${list(j.responsibilities)}` : ""}
    <details><summary>Full job description</summary><div class="full">${esc(j.details)}</div></details></article>`;
}
function draw() {
  const q = document.getElementById("q").value.toLowerCase(), fn = GROUPS.find(g => g[0] === group)[1];
  const f = id => document.getElementById(id).checked;
  const rows = D.jobs.filter(j => fn(j) && (!f("f-new") || j.new) && (!f("f-mail") || j.emails.length)
    && (!f("f-sal") || !/not stated/i.test(j.salary || "Not stated")) && (!f("f-easy") || /easy apply/i.test(j.source))
    && (!q || [j.title, j.company, j.location, j.details, (j.requirements || []).join(" ")].join(" ").toLowerCase().includes(q)));
  document.getElementById("count").textContent = `${rows.length} of ${D.jobs.length} jobs` + (D.hidden ? ` · ${D.hidden} found but left out (no description)` : "");
  document.getElementById("list").innerHTML = rows.length ? rows.map(card).join("") : '<div class="empty">No jobs match these filters.</div>';
}
function drawContacts() {
  const q = document.getElementById("cq").value.toLowerCase();
  document.getElementById("ctable").innerHTML = D.contacts.filter(c => !q || `${c.company} ${c.location}`.toLowerCase().includes(q)).map(c =>
    `<tr><td><b>${esc(c.company)}</b><br><span style="color:var(--mute)">${esc(c.kind)}</span></td><td>${esc(c.location)}</td>
     <td>${c.apply_link ? `<a href="${esc(c.apply_link)}" target="_blank" rel="noopener">${esc(c.apply_link)}</a>` : "—"}</td>
     <td>${c.emails.map(e => `<a href="mailto:${esc(e)}">${esc(e)}</a>`).join("<br>") || "—"}</td><td>${esc(c.extra || c.description || "")}</td></tr>`).join("");
}
document.querySelectorAll(".tab").forEach(t => t.onclick = () => {
  document.querySelectorAll(".tab").forEach(x => x.classList.toggle("on", x === t));
  document.getElementById("jobs-view").hidden = t.dataset.tab !== "jobs";
  document.getElementById("contacts-view").hidden = t.dataset.tab !== "contacts"; });
["q", "f-new", "f-mail", "f-sal", "f-easy"].forEach(id => document.getElementById(id).addEventListener("input", draw));
document.getElementById("cq").addEventListener("input", drawContacts);
draw(); drawContacts();
</script><!-- summary: __SUMMARY__ --></body></html>"""
