"""ATS keyword engine (free, no AI needed): what a job asks for vs what the candidate's master CV shows.

    reqs = extract(job_text)              # {"must": [...], "nice": [...], "years": int|None, "degree": bool}
    m = match(reqs, master)               # {"score", "matched", "missing", "missing_must", ...}

Real ATS systems mostly do keyword matching against the posting, so this mirrors that: a skill counts as
matched only if it appears in the CV content (skills, bullets, project tech). The optional AI step
(ats.engine.requirements) can add terms the vocabulary misses, but matching stays deterministic.
"""
import re

# Canonical name -> extra spellings. Covers the IT fields a fresh graduate applies to.
VOCAB = {
    # languages
    "Python": [], "Java": [], "JavaScript": ["js", "ecmascript"], "TypeScript": ["ts"], "C++": ["cpp"], "C#": ["csharp", ".net c#"],
    "C": ["c language", "embedded c", "ansi c"], "Go": ["golang"], "Rust": [], "PHP": [], "Ruby": [], "Kotlin": [], "Swift": [],
    "Dart": [], "R": ["r language", "rstudio"], "MATLAB": [], "Bash": ["shell scripting", "shell script"], "PowerShell": [],
    "SQL": ["t-sql", "pl/sql"], "HTML": ["html5"], "CSS": ["css3", "scss", "sass"], "Scala": [], "Assembly": [],
    # web / backend
    "React": ["react.js", "reactjs"], "Next.js": ["nextjs"], "Angular": [], "Vue": ["vue.js", "vuejs"], "Node.js": ["nodejs", "node"],
    "Express": ["express.js", "expressjs"], "Django": [], "Flask": [], "FastAPI": [], "Spring Boot": ["spring"], "Laravel": [],
    ".NET": ["asp.net", "dotnet", ".net core"], "REST API": ["rest", "restful", "rest apis", "restful api"], "GraphQL": [],
    "Microservices": ["microservice"], "WordPress": [], "Tailwind": ["tailwindcss"], "Bootstrap": [], "jQuery": [],
    "Flutter": [], "React Native": [], "Android": [], "iOS": [],
    # data / AI
    "Machine Learning": ["ml"], "Deep Learning": [], "Computer Vision": ["opencv"], "NLP": ["natural language processing"],
    "PyTorch": [], "TensorFlow": ["keras"], "Scikit-Learn": ["sklearn", "scikit learn"], "Pandas": [], "NumPy": [],
    "Matplotlib": [], "Seaborn": [], "OpenCV": [], "YOLO": [], "ONNX": [], "LLM": ["large language model", "llms"],
    "Generative AI": ["genai", "gen ai"], "Data Analysis": ["data analytics"], "Data Visualization": ["data visualisation", "data visualisations"],
    "Power BI": ["powerbi"], "Tableau": [], "Excel": ["microsoft excel", "ms excel"], "Statistics": [], "ETL": [],
    "Spark": ["pyspark", "apache spark"], "Hadoop": [], "Kafka": [], "Airflow": [], "Jupyter": [],
    # databases
    "MySQL": [], "PostgreSQL": ["postgres"], "MongoDB": [], "SQLite": [], "Redis": [], "Oracle": [], "Firebase": [],
    "DynamoDB": [], "Elasticsearch": [],
    # cloud / devops
    "AWS": ["amazon web services"], "Azure": [], "GCP": ["google cloud"], "Docker": [], "Kubernetes": ["k8s"],
    "Terraform": [], "Ansible": [], "Jenkins": [], "CI/CD": ["ci cd", "continuous integration"], "GitHub Actions": [],
    "Git": ["github", "gitlab", "version control"], "Linux": ["ubuntu", "unix"], "Nginx": [], "Serverless": ["lambda"],
    # QA
    "Selenium": [], "Pytest": [], "JUnit": [], "Cypress": [], "Playwright": [], "Postman": [], "Manual Testing": [],
    "Automation Testing": ["test automation", "automated testing"], "Unit Testing": ["unit tests"], "API Testing": [],
    "JMeter": [], "Jira": [],
    # networks / systems / embedded
    "Networking": ["computer networks", "network administration"], "TCP/IP": ["tcp", "tcp ip"], "Cisco": ["ccna"],
    "Routing": [], "Switching": [], "Firewall": [], "VPN": [], "DNS": [], "DHCP": [], "Active Directory": [],
    "Windows Server": [], "VMware": ["virtualization"], "Troubleshooting": [], "IT Support": ["help desk", "helpdesk"],
    "Cybersecurity": ["cyber security", "information security", "infosec"], "Embedded Systems": ["embedded"],
    "Microcontrollers": ["microcontroller", "arduino", "stm32", "pic"], "Raspberry Pi": [], "IoT": ["internet of things"],
    "RTOS": ["freertos"], "UART": [], "SPI": [], "I2C": [], "PCB Design": ["pcb"], "VHDL": [], "Verilog": [], "FPGA": [],
    "Telecom": ["telecommunications", "5g", "lte", "4g"], "Signal Processing": ["dsp"],
    # practices
    "Agile": ["scrum", "kanban"], "OOP": ["object oriented", "object-oriented"], "Data Structures": ["algorithms", "dsa"],
    "System Design": [], "Problem Solving": [], "Communication": ["communication skills"], "Teamwork": ["team player"],
}
SOFT = {"Problem Solving", "Communication", "Teamwork"}
_NICE = re.compile(r"nice to have|bonus|plus\b|preferred|desirable|advantage|good to have|is a plus|ideally", re.I)
_YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:[-–to]+\s*\d{1,2}\s*)?(?:years?|yrs?)[^.\n]{0,25}?(?:experience|exp\b)", re.I)
_DEGREE = re.compile(r"\b(bachelor|bs\b|bsc|b\.s\.|degree in|computer science|computer engineering)", re.I)


def _pattern(term: str) -> re.Pattern:
    alts = [term] + VOCAB.get(term, [])
    parts = []
    for a in alts:
        e = re.escape(a.lower())
        parts.append(r"(?<![a-z0-9+#])" + e + r"(?![a-z0-9+#])")
    return re.compile("|".join(parts))


_PATTERNS = {t: _pattern(t) for t in VOCAB}
# Short or common words that need care: only count "Go", "C", "R" when written as a language mention.
_STRICT = {"Go": re.compile(r"\bgo(lang)?\b(?=[ ,/)]*(developer|engineer|language|programming|services|,|/|\)))|golang", re.I),
           "C": re.compile(r"(?<![a-z0-9+#])c(?![a-z0-9+#])(?=\s*(/|,|and|or)\s*c\+\+|\s+language|\s+programming)|embedded c|ansi c|c/c\+\+", re.I),
           "R": re.compile(r"(?<![a-z])r(?![a-z])(?=\s*(,|/|and)\s*(python|sql))|r language|rstudio", re.I)}


def find_terms(text: str) -> list[str]:
    low = (text or "").lower()
    out = []
    for term, pat in _PATTERNS.items():
        hit = _STRICT[term].search(text or "") if term in _STRICT else pat.search(low)
        if hit:
            out.append(term)
    return out


def extract(job_text: str) -> dict:
    """Skills the posting asks for, split into must-have and nice-to-have, plus years and degree."""
    must, nice = [], []
    for sentence in re.split(r"(?<=[.!?\n])\s+|\n", job_text or ""):
        terms = find_terms(sentence)
        bucket = nice if _NICE.search(sentence) else must
        for t in terms:
            if t not in must and t not in nice:
                bucket.append(t)
    years = [int(m.group(1)) for m in _YEARS.finditer(job_text or "")]
    return {"must": must, "nice": nice, "years": min(years) if years else None,
            "degree": bool(_DEGREE.search(job_text or ""))}


def candidate_terms(master: dict) -> set[str]:
    """Every vocabulary term the master CV demonstrates (skills list, bullets, project tech, certifications)."""
    parts = list(master.get("skills", []))
    s = master.get("summaries")
    parts += list(s.values()) if isinstance(s, dict) else [str(s or "")]
    for e in master.get("experience", []):
        parts += [e.get("title", "")] + e.get("bullets", [])
    for p in master.get("projects", []):
        parts += [p.get("name", ""), p.get("tech", "")] + p.get("bullets", [])
    parts += [str(c) for c in master.get("certifications", [])]
    return set(find_terms("\n".join(parts)))


def match(reqs: dict, master: dict, have: set | None = None) -> dict:
    have = have if have is not None else candidate_terms(master)
    must = [t for t in reqs["must"] if t not in SOFT]
    nice = [t for t in reqs["nice"] if t not in SOFT]
    m_must = [t for t in must if t in have]
    m_nice = [t for t in nice if t in have]
    total = 2 * len(must) + len(nice)
    score = round(100 * (2 * len(m_must) + len(m_nice)) / total) if total else 50
    return {"score": score, "matched": m_must + m_nice, "missing_must": [t for t in must if t not in have],
            "missing_nice": [t for t in nice if t not in have], "missing": [t for t in must + nice if t not in have],
            "years": reqs.get("years"), "degree": reqs.get("degree"),
            "verdict": "strong" if score >= 70 else "good" if score >= 50 else "stretch" if score >= 30 else "weak"}
