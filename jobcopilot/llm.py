"""One small client for free LLM APIs with automatic fallback (no SDKs).

Groq, Gemini, OpenRouter and Ollama all speak the OpenAI chat-completions protocol. Providers are tried in
order; a rate limit, timeout, server error or retired model moves on to the next one. Models are picked
automatically from each provider's /models list (providers rename and retire models often).

Keys come from environment variables (or a .env file): GROQ_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY.
Ollama needs no key (OLLAMA_URL, default http://localhost:11434/v1).

Privacy: emails and phone numbers are replaced by placeholders before a prompt leaves the machine and
restored in the answer.
"""
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field


class NoLLM(Exception):
    """No provider could answer: callers fall back to their rule-based output."""


@dataclass
class Provider:
    name: str
    base_url: str
    key_env: str | None
    prefer: list[str] = field(default_factory=list)   # regexes, best first
    free_only: bool = False

    @property
    def key(self) -> str:
        return os.getenv(self.key_env, "").strip() if self.key_env else ""

    @property
    def usable(self) -> bool:
        return bool(self.key) or self.key_env is None


PROVIDERS = [
    Provider("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", [r"gpt-oss-120b", r"llama.*70b", r"qwen"]),
    Provider("gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY",
             [r"gemini-\d+(\.\d+)?-flash-lite$", r"gemini-\d+(\.\d+)?-flash$"]),
    Provider("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", [r"llama.*70b", r"qwen", r"gemma"],
             free_only=True),
    Provider("ollama", os.getenv("OLLAMA_URL", "http://localhost:11434/v1"), None, [r"llama", r"qwen", r"mistral"]),
]
SKIP_MODELS = re.compile(r"whisper|guard|tts|embed|vision-only|orpheus|safeguard|image|audio", re.I)
_model_cache: dict[str, str] = {}


def load_dotenv(path: str = ".env") -> None:
    try:
        for line in open(path, encoding="utf-8"):
            k, sep, v = line.strip().partition("=")
            if sep and not k.startswith("#"):
                os.environ.setdefault(k.strip(), v.strip().strip('"'))
    except OSError:
        pass


def _http(url: str, key: str, body: dict | None = None, timeout: int = 60) -> dict:
    headers = {"Content-Type": "application/json", "User-Agent": "job-search-copilot/1.0"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def pick_model(provider: Provider, available: list[str]) -> str:
    names = [m.removeprefix("models/") for m in available if not SKIP_MODELS.search(m)]
    if provider.free_only:
        names = [m for m in names if m.endswith(":free")]
    for pat in provider.prefer:
        hits = sorted((m for m in names if re.search(pat, m, re.I)), reverse=True)  # newest version first
        if hits:
            return hits[0]
    if not names:
        raise NoLLM(f"{provider.name}: no usable chat model listed")
    return sorted(names)[0]


def model_for(p: Provider, refresh: bool = False) -> str:
    if refresh or p.name not in _model_cache:
        _model_cache[p.name] = pick_model(p, [m["id"] for m in _http(p.base_url + "/models", p.key, timeout=20)["data"]])
    return _model_cache[p.name]


class Scrubber:
    EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
    PHONE = re.compile(r"(?<!\w)\+?\d[\d\s\-()]{8,}\d(?!\w)")

    def __init__(self):
        self.map: dict[str, str] = {}

    def scrub(self, text: str) -> str:
        def sub(kind):
            def f(m):
                val = m.group(0)
                for tok, v in self.map.items():
                    if v == val:
                        return tok
                tok = f"[[{kind}{len(self.map) + 1}]]"
                self.map[tok] = val
                return tok
            return f
        return self.PHONE.sub(sub("PHONE"), self.EMAIL.sub(sub("EMAIL"), text))

    def restore(self, text: str) -> str:
        for tok, val in self.map.items():
            text = text.replace(tok, val)
        return text


def ask(system: str, user: str, max_tokens: int = 900, temperature: float = 0.3, log=None) -> str:
    """Return the first successful answer from the provider chain, or raise NoLLM."""
    scrub = Scrubber()
    messages = [{"role": "system", "content": scrub.scrub(system)}, {"role": "user", "content": scrub.scrub(user)}]
    errors = []
    for p in (p for p in PROVIDERS if p.usable):
        for attempt in range(2):
            try:
                model = model_for(p, refresh=attempt == 1)
                out = _http(p.base_url + "/chat/completions", p.key,
                            {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature})
                text = (out["choices"][0]["message"].get("content") or "").strip()
                if not text:
                    raise ValueError("empty answer")
                if log:
                    log(f"[llm] answered by {p.name}/{model}")
                return scrub.restore(text)
            except urllib.error.HTTPError as e:
                errors.append(f"{p.name}: HTTP {e.code}")
                if e.code in (400, 404) and attempt == 0:   # model retired or renamed: refresh the list once
                    continue
                break
            except (urllib.error.URLError, TimeoutError, OSError, KeyError, ValueError, NoLLM) as e:
                errors.append(f"{p.name}: {type(e).__name__}")
                break
    raise NoLLM("; ".join(errors) or "no provider configured (set GROQ_API_KEY or GEMINI_API_KEY)")


def ask_json(system: str, user: str, **kw) -> dict:
    text = ask(system + "\nAnswer with one JSON object only, no markdown.", user, **kw)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise NoLLM("answer was not JSON")
    try:
        return json.loads(m.group(0))
    except ValueError as e:
        raise NoLLM(f"answer was not valid JSON: {e}") from e
