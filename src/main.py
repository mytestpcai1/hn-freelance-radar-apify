"""HN Freelance & Remote Radar Apify Actor and standalone CLI entrypoint."""

from __future__ import annotations

import argparse
import asyncio
import html
import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

try:
    from apify import Actor
except ImportError:  # Allows standalone local execution without apify SDK installed.
    Actor = None  # type: ignore[assignment]

HN_BASE = "https://hacker-news.firebaseio.com/v0"
DEFAULT_KEYWORDS = ["python", "automation", "ai"]

_TAG_NEWLINE_RE = re.compile(r"<(?:p|br\s*/?)>", re.I)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_HREF_RE = re.compile(r'<a\s+[^>]*href=["\']([^"\']+)["\']', re.I)
_URL_RE = re.compile(r"https?://[^\s<>\"'\)\]]+", re.I)
_MAILTO_RE = re.compile(r"mailto:([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,12})", re.I)
_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,12})\b")
_OBFUSCATED_BRACKET_EMAIL_RE = re.compile(
    r"\b([A-Za-z0-9._%+-]+)\s*(?:\[at\]|\(at\)|\{at\})\s*([A-Za-z0-9.-]+)\s*(?:\[dot\]|\(dot\)|\{dot\}|\s+dot\s+|\.)\s*([A-Za-z]{2,12})\b",
    re.I,
)
_OBFUSCATED_WORD_EMAIL_RE = re.compile(
    r"\b([A-Za-z0-9._%+-]+)\s+at\s+([A-Za-z0-9.-]+)\s+(?:\[dot\]|\(dot\)|\{dot\}|dot)\s+([A-Za-z]{2,12})\b",
    re.I,
)
_IMAGE_TLDS = {"png", "jpg", "jpeg", "gif", "svg", "webp"}

_REMOTE_NEG_RE = re.compile(
    r"\b(no remote|not remote|non[- ]remote|onsite only|on[- ]site only|in[- ]office only|in[- ]person only)\b",
    re.I,
)
_REMOTE_POS_RE = re.compile(
    r"\b(remote(?:ly)?|wfh|work from home|work from anywhere|fully distributed|distributed team)\b",
    re.I,
)
_REMOTE_OVERRIDE_RE = re.compile(r"\b(remote ok|remote friendly|hybrid or remote)\b", re.I)
_FREELANCE_SIGNAL_RE = re.compile(
    r"\b(freelance(?:r)?|contract(?:or)?|consulting|consultant|fractional|part[- ]time|seeking freelancer|seeking work)\b",
    re.I,
)

TECH_STACK_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Python", re.compile(r"\bpython\d*\b", re.I)),
    ("TypeScript", re.compile(r"\btypescript\b", re.I)),
    ("JavaScript", re.compile(r"\bjavascript\b", re.I)),
    ("Node.js", re.compile(r"\bnode(?:\.js|js)\b", re.I)),
    ("React", re.compile(r"\breact(?:\.js|js)?\b", re.I)),
    ("Next.js", re.compile(r"\bnext(?:\.js|js)\b", re.I)),
    ("Vue.js", re.compile(r"\bvue(?:\.js|js)?\b", re.I)),
    ("Angular", re.compile(r"\bangular\b", re.I)),
    ("Svelte", re.compile(r"\bsvelte\b", re.I)),
    ("Go", re.compile(r"(?:\bGo\b|\bgolang\b)")),
    ("Rust", re.compile(r"\brust\b", re.I)),
    ("C++", re.compile(r"(?<![A-Za-z0-9_])c\+\+(?![A-Za-z0-9_])", re.I)),
    ("C#", re.compile(r"(?<![A-Za-z0-9_])c#(?![A-Za-z0-9_])", re.I)),
    (".NET", re.compile(r"(?<![A-Za-z0-9_])\.net\b", re.I)),
    ("Java", re.compile(r"\bjava\b", re.I)),
    ("Kotlin", re.compile(r"\bkotlin\b", re.I)),
    ("Swift", re.compile(r"\bswift\b", re.I)),
    ("Ruby", re.compile(r"\bruby\b", re.I)),
    ("Rails", re.compile(r"\brails\b", re.I)),
    ("PHP", re.compile(r"\bphp\b", re.I)),
    ("Laravel", re.compile(r"\blaravel\b", re.I)),
    ("Elixir", re.compile(r"\belixir\b", re.I)),
    ("FastAPI", re.compile(r"\bfastapi\b", re.I)),
    ("Django", re.compile(r"\bdjango\b", re.I)),
    ("Flask", re.compile(r"\bflask\b", re.I)),
    ("PostgreSQL", re.compile(r"\bpostgres(?:ql)?\b", re.I)),
    ("MySQL", re.compile(r"\bmysql\b", re.I)),
    ("SQLite", re.compile(r"\bsqlite\b", re.I)),
    ("MongoDB", re.compile(r"\bmongodb\b", re.I)),
    ("Redis", re.compile(r"\bredis\b", re.I)),
    ("GraphQL", re.compile(r"\bgraphql\b", re.I)),
    ("Docker", re.compile(r"\bdocker\b", re.I)),
    ("Kubernetes", re.compile(r"\b(kubernetes|k8s)\b", re.I)),
    ("Terraform", re.compile(r"\bterraform\b", re.I)),
    ("AWS", re.compile(r"\baws\b", re.I)),
    ("GCP", re.compile(r"\bgcp\b", re.I)),
    ("Azure", re.compile(r"\bazure\b", re.I)),
    ("Linux", re.compile(r"\blinux\b", re.I)),
    ("Kafka", re.compile(r"\bkafka\b", re.I)),
    ("Spark", re.compile(r"\bspark\b", re.I)),
    ("Snowflake", re.compile(r"\bsnowflake\b", re.I)),
    ("PyTorch", re.compile(r"\bpytorch\b", re.I)),
    ("TensorFlow", re.compile(r"\btensorflow\b", re.I)),
    ("LangChain", re.compile(r"\blangchain\b", re.I)),
    ("LLM", re.compile(r"\bllms?\b", re.I)),
    ("AI", re.compile(r"(?<![A-Za-z0-9])ai(?![A-Za-z0-9])", re.I)),
    ("Playwright", re.compile(r"\bplaywright\b", re.I)),
    ("Apify", re.compile(r"\bapify\b", re.I)),
    ("SQL", re.compile(r"\bsql\b", re.I)),
]


@dataclass
class OpportunityItem:
    """Normalized Hacker News freelance, contract, or remote opportunity."""

    id: str
    source: str
    title: str
    author: str
    email: str | None
    urls: list[str]
    tech_stack: list[str]
    remote: bool
    text_snippet: str
    hn_url: str
    created_utc: str


def fetch_json(url: str, timeout: int = 10) -> dict[str, Any] | list[Any]:
    """Fetch and decode JSON from an HTTP endpoint."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "HNFreelanceRadar-Apify/0.1",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def html_to_text(raw_html: str) -> str:
    """Convert Hacker News comment/story HTML into clean line-preserved plain text."""
    if not raw_html:
        return ""
    with_breaks = _TAG_NEWLINE_RE.sub("\n", raw_html)
    stripped = _HTML_TAG_RE.sub(" ", with_breaks)
    unescaped = html.unescape(stripped)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in unescaped.splitlines()]
    return "\n".join(line for line in lines if line)


def extract_title(story_title: str | None, clean_text: str) -> str:
    """Extract a concise opportunity title from a story title or first comment line."""
    if story_title and story_title.strip():
        return story_title.strip()
    first_line = clean_text.splitlines()[0] if clean_text else ""
    if not first_line:
        return "(No title)"
    if len(first_line) <= 180:
        return first_line
    cut = first_line[:177].rsplit(" ", 1)[0].strip()
    return f"{cut}..." if cut else f"{first_line[:177]}..."


def _is_valid_email(candidate: str) -> bool:
    tld = candidate.rsplit(".", 1)[-1].lower()
    return tld not in _IMAGE_TLDS


def extract_email(raw_html: str, clean_text: str) -> str | None:
    """Extract the first valid or HN-obfuscated contact email address."""
    unescaped_html = html.unescape(raw_html or "")
    for pattern in (_MAILTO_RE, _EMAIL_RE):
        for match in pattern.finditer(unescaped_html if pattern is _MAILTO_RE else clean_text):
            email = match.group(1).strip().lower()
            if _is_valid_email(email):
                return email

    for pattern in (_OBFUSCATED_BRACKET_EMAIL_RE, _OBFUSCATED_WORD_EMAIL_RE):
        match = pattern.search(clean_text)
        if match:
            user, host, tld = match.groups()
            email = f"{user}@{host}.{tld}".lower()
            if _is_valid_email(email):
                return email
    return None


def extract_urls(
    raw_html: str,
    clean_text: str,
    extra_url: str | None = None,
    self_id: int | None = None,
) -> list[str]:
    """Extract deduplicated external URLs from HTML anchors, story URL, and body text."""
    candidates: list[str] = []
    if extra_url:
        candidates.append(extra_url.strip())

    href_urls: list[str] = []
    for raw_href in _HREF_RE.findall(raw_html or ""):
        unescaped = html.unescape(raw_href).strip()
        if unescaped.lower().startswith(("http://", "https://")):
            href_urls.append(unescaped)
    candidates.extend(href_urls)

    for text_url in _URL_RE.findall(clean_text or ""):
        without_punct = text_url.rstrip(",;:)]}>\"'")
        had_ellipsis = without_punct.endswith(("...", "…"))
        cleaned = without_punct.rstrip(".…")
        # Skip HN-truncated display links (ending in '...') when full href was extracted.
        if had_ellipsis and any(h.startswith(cleaned) for h in href_urls):
            continue
        candidates.append(cleaned)

    self_url = f"https://news.ycombinator.com/item?id={self_id}" if self_id is not None else None
    seen: set[str] = set()
    result: list[str] = []
    for url in candidates:
        normalized = url.rstrip(".,;:)]}>\"'")
        if not normalized or normalized == self_url or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return result


def extract_tech_stack(text: str) -> list[str]:
    """Identify canonical technology keywords present in opportunity text."""
    found: list[str] = []
    for label, pattern in TECH_STACK_PATTERNS:
        if pattern.search(text):
            found.append(label)
    return found


def detect_remote(text: str) -> bool:
    """Determine whether an opportunity supports remote work."""
    text = re.sub(r"\bremote\s+sensing\b", "", text, flags=re.I)
    if re.search(r"\bremote (?:work|working) (?:is )?not (?:available|allowed|supported|permitted)\b", text, re.I):
        return False
    if _REMOTE_NEG_RE.search(text) and not _REMOTE_OVERRIDE_RE.search(text):
        return False
    return bool(_REMOTE_POS_RE.search(text))


def compile_keyword_patterns(keywords: list[str]) -> list[re.Pattern[str]]:
    """Compile boundary-aware regex patterns for user keywords."""
    patterns: list[re.Pattern[str]] = []
    for kw in keywords:
        term = kw.strip()
        if not term:
            continue
        escaped = re.escape(term)
        if re.fullmatch(r"[A-Za-z0-9_]+", term):
            if len(term) <= 3:
                patterns.append(re.compile(rf"(?<![A-Za-z0-9]){escaped}(?![A-Za-z0-9])", re.I))
            else:
                patterns.append(re.compile(rf"\b{escaped}", re.I))
        else:
            patterns.append(re.compile(escaped, re.I))
    return patterns


def normalize_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize Actor or CLI input into validated scanner settings."""
    cfg = raw or {}
    raw_kw = cfg.get("keywords", DEFAULT_KEYWORDS)
    if isinstance(raw_kw, str):
        keywords = [k.strip() for k in raw_kw.split(",") if k.strip()]
    elif isinstance(raw_kw, list):
        keywords = [str(k).strip() for k in raw_kw if str(k).strip()]
    else:
        keywords = list(DEFAULT_KEYWORDS)
    if not keywords:
        keywords = list(DEFAULT_KEYWORDS)

    remote_only = bool(cfg.get("remoteOnly", cfg.get("remote_only", False)))

    raw_max = cfg.get("maxItems", cfg.get("max_items", 50))
    max_items = max(1, min(500, int(raw_max if raw_max is not None else 50)))

    return {
        "keywords": keywords,
        "remoteOnly": remote_only,
        "maxItems": max_items,
    }


def _fetch_item(item_id: int, fetcher: Callable[..., Any]) -> dict[str, Any] | None:
    try:
        data = fetcher(f"{HN_BASE}/item/{item_id}.json", timeout=8)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _fetch_items_batch(
    item_ids: list[int],
    fetcher: Callable[..., Any],
    max_workers: int = 10,
) -> list[dict[str, Any]]:
    if not item_ids:
        return []
    workers = max(1, min(max_workers, len(item_ids)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda sid: _fetch_item(sid, fetcher), item_ids))
    return [item for item in results if item is not None]


def _find_whoishiring_threads(
    fetcher: Callable[..., Any],
    max_scan: int = 50,
) -> dict[str, dict[str, Any]]:
    """Locate the latest 'Who is hiring?' and 'Freelancer? Seeking freelancer?' threads."""
    threads: dict[str, dict[str, Any]] = {}
    try:
        user_data = fetcher(f"{HN_BASE}/user/whoishiring.json", timeout=10)
    except Exception:
        return threads

    submitted = user_data.get("submitted", []) if isinstance(user_data, dict) else []
    candidate_ids = [int(sid) for sid in submitted[:max_scan]]
    batch_size = 10

    for idx in range(0, len(candidate_ids), batch_size):
        batch = _fetch_items_batch(candidate_ids[idx : idx + batch_size], fetcher, max_workers=10)
        for item in batch:
            if item.get("deleted") or item.get("dead"):
                continue
            title_lower = (item.get("title") or "").lower()
            if "who is hiring" in title_lower and "hn_who_is_hiring" not in threads:
                threads["hn_who_is_hiring"] = item
            elif "freelancer" in title_lower and "hn_freelancer" not in threads:
                threads["hn_freelancer"] = item
        if "hn_who_is_hiring" in threads and "hn_freelancer" in threads:
            break
    return threads


def _build_opportunity(
    item: dict[str, Any],
    source: str,
    kw_patterns: list[re.Pattern[str]],
    remote_only: bool,
) -> tuple[tuple[int, int, int, int, int], OpportunityItem] | None:
    if item.get("deleted") or item.get("dead"):
        return None
    item_id = item.get("id")
    if item_id is None:
        return None

    raw_html = item.get("text") or ""
    clean_text = html_to_text(raw_html)
    story_title = item.get("title")
    title = extract_title(story_title, clean_text)
    urls = extract_urls(
        raw_html,
        clean_text,
        extra_url=item.get("url"),
        self_id=int(item_id),
    )

    search_blob = "\n".join([title, clean_text, " ".join(urls)]).strip()
    if not search_blob:
        return None

    kw_hits = sum(1 for pat in kw_patterns if pat.search(search_blob)) if kw_patterns else 1
    if kw_patterns and kw_hits == 0:
        return None

    is_remote = detect_remote(search_blob)
    if remote_only and not is_remote:
        return None

    email = extract_email(raw_html, clean_text)
    tech_stack = extract_tech_stack(search_blob)
    snippet_source = clean_text.replace("\n", " ").strip() or title
    text_snippet = snippet_source[:240].strip()
    ts = int(item.get("time") or 0)
    created_utc = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    freelance_signal = int(
        source == "hn_freelancer" or bool(_FREELANCE_SIGNAL_RE.search(search_blob))
    )

    opportunity = OpportunityItem(
        id=f"hn:{item_id}",
        source=source,
        title=title,
        author=str(item.get("by") or ""),
        email=email,
        urls=urls,
        tech_stack=tech_stack,
        remote=is_remote,
        text_snippet=text_snippet,
        hn_url=f"https://news.ycombinator.com/item?id={item_id}",
        created_utc=created_utc,
    )
    sort_key = (
        kw_hits,
        int(is_remote),
        int(bool(email)),
        freelance_signal,
        ts,
    )
    return sort_key, opportunity


def scan_hn_opportunities(
    keywords: list[str] | None = None,
    remote_only: bool = False,
    max_items: int = 50,
    hiring_limit: int | None = None,
    freelancer_limit: int = 130,
    job_limit: int = 40,
    fetcher: Callable[..., Any] | None = None,
) -> list[dict[str, Any]]:
    """Scan HN Who is hiring, Freelancer, and jobstories feeds for matching opportunities."""
    cfg = normalize_config(
        {
            "keywords": keywords if keywords is not None else DEFAULT_KEYWORDS,
            "remoteOnly": remote_only,
            "maxItems": max_items,
        }
    )
    active_fetcher = fetcher or fetch_json
    kw_patterns = compile_keyword_patterns(cfg["keywords"])
    effective_hiring_limit = (
        hiring_limit if hiring_limit is not None else min(240, max(120, cfg["maxItems"] * 5))
    )

    candidates: list[tuple[str, dict[str, Any]]] = []

    threads = _find_whoishiring_threads(active_fetcher)
    hiring_thread = threads.get("hn_who_is_hiring")
    if hiring_thread:
        hiring_kids = [int(cid) for cid in (hiring_thread.get("kids") or [])[:effective_hiring_limit]]
        for comment in _fetch_items_batch(hiring_kids, active_fetcher):
            candidates.append(("hn_who_is_hiring", comment))

    freelancer_thread = threads.get("hn_freelancer")
    if freelancer_thread:
        fl_kids = [int(cid) for cid in (freelancer_thread.get("kids") or [])[:freelancer_limit]]
        for comment in _fetch_items_batch(fl_kids, active_fetcher):
            candidates.append(("hn_freelancer", comment))

    try:
        job_ids = active_fetcher(f"{HN_BASE}/jobstories.json", timeout=10)
        if isinstance(job_ids, list):
            for job in _fetch_items_batch([int(jid) for jid in job_ids[:job_limit]], active_fetcher):
                candidates.append(("hn_jobstories", job))
    except Exception:
        pass

    ranked: list[tuple[tuple[int, int, int, int, int], OpportunityItem]] = []
    seen_ids: set[str] = set()
    for source, raw_item in candidates:
        built = _build_opportunity(raw_item, source, kw_patterns, cfg["remoteOnly"])
        if built is None:
            continue
        _, opp = built
        if opp.id in seen_ids:
            continue
        seen_ids.add(opp.id)
        ranked.append(built)

    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [asdict(pair[1]) for pair in ranked[: cfg["maxItems"]]]


async def run_apify_actor() -> int:
    """Execute HN Freelance Radar inside the Apify Actor runtime."""
    if Actor is None:
        raise RuntimeError("apify package is not installed")

    async with Actor:
        raw_input = await Actor.get_input() or {}
        cfg = normalize_config(raw_input)
        Actor.log.info(
            f"HN Freelance Radar started: keywords={cfg['keywords']} "
            f"remoteOnly={cfg['remoteOnly']} maxItems={cfg['maxItems']}"
        )
        items = await asyncio.to_thread(
            scan_hn_opportunities,
            keywords=cfg["keywords"],
            remote_only=cfg["remoteOnly"],
            max_items=cfg["maxItems"],
        )
        if items:
            await Actor.push_data(items)
        Actor.log.info(f"HN Freelance Radar finished: pushed {len(items)} items")
    return 0


def run_standalone(args: argparse.Namespace) -> int:
    """Execute locally without Apify runtime and emit fallback JSON to file and stdout."""
    file_cfg: dict[str, Any] = {}
    if args.input_file:
        file_cfg = json.loads(Path(args.input_file).read_text(encoding="utf-8"))

    raw_cfg: dict[str, Any] = dict(file_cfg)
    if args.keywords is not None:
        raw_cfg["keywords"] = args.keywords
    if args.remote_only:
        raw_cfg["remoteOnly"] = True
    if args.max_items is not None:
        raw_cfg["maxItems"] = args.max_items

    cfg = normalize_config(raw_cfg)
    items = scan_hn_opportunities(
        keywords=cfg["keywords"],
        remote_only=cfg["remoteOnly"],
        max_items=cfg["maxItems"],
    )

    out_path = Path(args.out) if args.out else Path.cwd() / "output" / "opportunities.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(items, indent=2, ensure_ascii=False)
    out_path.write_text(payload + "\n", encoding="utf-8")

    print(
        f"[HN Freelance Radar standalone] items={len(items)} out={out_path}",
        file=sys.stderr,
    )
    print(payload)
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for standalone runs."""
    parser = argparse.ArgumentParser(description="HN Freelance & Remote Radar Apify Actor (dual-mode)")
    parser.add_argument("--keywords", nargs="*", default=None, help="Keywords to match")
    parser.add_argument("--remote-only", action="store_true", help="Keep only remote opportunities")
    parser.add_argument("--max-items", type=int, default=None, help="Max items to return (1-500)")
    parser.add_argument("--input-file", default=None, help="Optional JSON input file path")
    parser.add_argument("--out", default=None, help="Fallback JSON output file path")
    parser.add_argument("--standalone", action="store_true", help="Force local standalone JSON mode")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Dispatch between Apify Actor runtime and standalone local JSON fallback."""
    parser = build_parser()
    args = parser.parse_args(argv)
    force_standalone = (
        args.standalone
        or args.out is not None
        or args.input_file is not None
        or args.keywords is not None
        or args.max_items is not None
        or args.remote_only
    )
    if Actor is not None and not force_standalone:
        return asyncio.run(run_apify_actor())
    return run_standalone(args)


if __name__ == "__main__":
    raise SystemExit(main())
