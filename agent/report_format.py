"""Report post-processing to the house standard (SPEC §5.1 / docs/REVIEW_STANDARD.md).

Deterministic clean-up applied to the LLM's report body before it is shown/saved, so the
hard rules of the standard always hold regardless of the model: zero emoji, the exact
opening line, link allowlist, and (Hebrew only) no em dash / ' - ' separator plus the RTL
wrapper. Also the verdict parser, shared by the runner and the PR flow.

Imports only lower modules (config, resources, prompts) — no upward imports (CONTRIBUTING §4).
"""

from __future__ import annotations

import re

from agent import prompts, resources

DEFAULT_LANG = "he"

# Emoji / pictographic ranges to strip (severity and status are bracketed text only).
_EMOJI = re.compile(
    "[\U0001f300-\U0001faff\U00002600-\U000027bf\U0001f000-\U0001f0ff"
    "\U00002190-\U000021ff\U00002b00-\U00002bff️‍]",
    flags=re.UNICODE,
)
_MD_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)\)")
_BARE_URL = re.compile(r"(?<![\(\]])\bhttps?://[^\s)<>]+")
_INLINE_CODE = re.compile(r"`[^`]*`")

# Common masculine singular imperatives → feminine, for Hebrew reviews addressed to "the
# writer" (she). Conservative, high-signal list only; ambiguous words that double as nouns
# (e.g. "שנה" year, "שקול" weight, "שלב" stage) are deliberately left out.
_FEM_IMPERATIVES: dict[str, str] = {
    "הרץ": "הריצי",
    "ודא": "ודאי",
    "בדוק": "בדקי",
    "הסר": "הסירי",
    "הוסף": "הוסיפי",
    "עטוף": "עטפי",
    "כתוב": "כתבי",
    "קרא": "קראי",
    "השתמש": "השתמשי",
    "הגדר": "הגדירי",
    "שים": "שימי",
    "ראה": "ראי",
    "הפעל": "הפעילי",
    "רשום": "רשמי",
    "מחק": "מחקי",
    "החלף": "החליפי",
    "נסה": "נסי",
    "בצע": "בצעי",
    "העבר": "העבירי",
    "פצל": "פצלי",
    "הימנע": "הימנעי",
    "פרק": "פרקי",
    "שמור": "שמרי",
    "קבע": "קבעי",
}
# Whole-word match with an optional ו/ש prefix, not inside a longer Hebrew word.
_FEM_RE = re.compile(r"(?<![֐-׿])([וש]?)(" + "|".join(_FEM_IMPERATIVES) + r")(?![֐-׿])")


def normalize_lang(lang: str | None) -> str:
    """Return a supported language code; anything unknown falls back to the default."""
    value = (lang or "").strip().lower()
    return value if value in prompts.REPORT_TOKENS else DEFAULT_LANG


def finalize_report(body: str, lang: str, context_trailer: str, header: str | None = None) -> str:
    """Clean the LLM report body, append the context trailer, and wrap it for the language.

    Steps: strip emoji, drop off-allowlist links, (Hebrew) fix em dash / ' - ' separators and
    masculine imperatives, ensure the exact opening line, inject the deterministic ``header``
    block (if given) right below the opening line, append the deterministic context trailer,
    and (Hebrew) wrap the whole thing in ``<div dir="rtl"> … </div>`` for right-alignment.

    ``header`` is inserted AFTER the prose fixes so its gh-derived content (PR title, the
    ``[#n](url) — title → base`` line, author name) is kept verbatim and never mangled.
    """
    lang = normalize_lang(lang)
    t = prompts.tokens(lang)
    text = _strip_emoji(body).strip()
    text = _strip_disallowed_links(text)
    if lang == "he":
        text = _hebrew_prose_fixes(text)
        text = feminize(text)
    text = _ensure_opening(text, str(t["opening"]))
    if header:
        first_section = str(t["sections"][0])  # type: ignore[index]
        text = _inject_header(text, str(t["opening"]), header.strip(), first_section)
    full = f"{text}\n\n{context_trailer}".rstrip() + "\n"
    if lang == "he":
        return f'<div dir="rtl">\n\n{full}\n</div>\n'
    return full


def _inject_header(text: str, opening: str, header: str, first_section: str) -> str:
    """Plant the deterministic header between the opening line and the first standard section.

    Anything the model wrote between them (a stray ``**משימה:**`` line, an invented preamble)
    is dropped, so the skeleton always reads: opening → header → the fixed sections. If the
    first standard section is absent, the header is simply placed right after the opening.
    """
    lines = text.splitlines()
    op_idx = next((i for i, ln in enumerate(lines) if ln.strip() == opening), None)
    sec_idx = next((i for i, ln in enumerate(lines) if ln.strip().startswith(first_section)), None)
    if op_idx is not None and sec_idx is not None and sec_idx > op_idx:
        rest = "\n".join(lines[sec_idx:])
        return f"{opening}\n\n{header}\n\n{rest}".rstrip() + "\n"
    if op_idx is not None:
        rest = "\n".join(lines[op_idx + 1 :]).lstrip("\n")
        return f"{opening}\n\n{header}\n\n{rest}".rstrip() + "\n"
    return f"{opening}\n\n{header}\n\n{text}"


def _strip_emoji(text: str) -> str:
    return _EMOJI.sub("", text)


def _ensure_opening(text: str, opening: str) -> str:
    """Guarantee the report starts with the standard opening heading."""
    return text if text.lstrip().startswith(opening) else f"{opening}\n\n{text}"


def _strip_disallowed_links(text: str) -> str:
    """Keep only allowlisted links; a markdown link to an off-list URL keeps its text."""

    def _md(match: re.Match[str]) -> str:
        label, url = match.group(1), match.group(2)
        return match.group(0) if resources.is_allowed(url) else label

    text = _MD_LINK.sub(_md, text)
    # Drop any remaining bare URL that is not on the allowlist.
    return _BARE_URL.sub(lambda m: m.group(0) if resources.is_allowed(m.group(0)) else "", text)


def _hebrew_prose_fixes(text: str) -> str:
    """Replace em/en dashes and ' - ' separators with a colon, outside inline-code spans."""
    parts = _INLINE_CODE.split(text)
    codes = _INLINE_CODE.findall(text)
    fixed = [_dash_to_colon(p) for p in parts]
    # Re-interleave: parts and codes alternate (len(parts) == len(codes) + 1).
    out: list[str] = []
    for i, segment in enumerate(fixed):
        out.append(segment)
        if i < len(codes):
            out.append(codes[i])
    return "".join(out)


def _dash_to_colon(segment: str) -> str:
    segment = segment.replace(" — ", ": ").replace(" – ", ": ")
    segment = segment.replace("—", ":").replace("–", ":")
    segment = re.sub(r" - (?=\S)", ": ", segment)
    return segment


def feminize(text: str) -> str:
    """Rewrite common masculine imperatives to feminine, outside inline-code spans.

    The report addresses the writer (a woman), so a masculine imperative is an error. Only
    whole-word matches (with an optional ``ו``/``ש`` prefix) are changed, and inline code is
    left untouched, so identifiers and commands are never altered.
    """
    parts = _INLINE_CODE.split(text)
    codes = _INLINE_CODE.findall(text)
    fixed = [_FEM_RE.sub(lambda m: m.group(1) + _FEM_IMPERATIVES[m.group(2)], p) for p in parts]
    out: list[str] = []
    for i, segment in enumerate(fixed):
        out.append(segment)
        if i < len(codes):
            out.append(codes[i])
    return "".join(out)


def masculine_imperatives_in(text: str) -> list[str]:
    """Return the masculine imperatives still present as whole words (outside inline code).

    Used by tests to guard that a finished Hebrew report addresses the writer in the feminine.
    """
    parts = _INLINE_CODE.split(text)  # ignore anything inside backticks
    found: list[str] = []
    for part in parts:
        found.extend(m.group(2) for m in _FEM_RE.finditer(part))
    return found


def parse_verdict(report: str) -> str:
    """Return the report's verdict as a canonical bracketed token, or ''.

    Looks for any known verdict token (Hebrew or English) in the report, preferring one that
    sits under the overall-assessment heading. Falls back to the legacy ``## Verdict`` heading.
    """
    # Prefer a bracketed verdict token.
    for token in prompts.ALL_VERDICTS:
        if token in report:
            return token
    # Legacy fallback: first non-empty line under a "Verdict" heading.
    lines = report.splitlines()
    heading = re.compile(r"^#{1,6}\s*verdict\b", re.IGNORECASE)
    for i, line in enumerate(lines):
        if heading.match(line.strip()):
            for nxt in lines[i + 1 :]:
                if nxt.strip():
                    return nxt.strip().lstrip("*-# ").strip()
    return ""
