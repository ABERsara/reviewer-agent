"""Tests for agent/report_format.py — report post-processing to the house standard."""

from __future__ import annotations

from agent import report_format


def test_normalize_lang_defaults_to_hebrew():
    assert report_format.normalize_lang(None) == "he"
    assert report_format.normalize_lang("") == "he"
    assert report_format.normalize_lang("klingon") == "he"
    assert report_format.normalize_lang("EN") == "en"
    assert report_format.normalize_lang("he") == "he"


def test_parse_verdict_hebrew_and_english_tokens():
    assert report_format.parse_verdict("## הערכה כוללת\n[דרושים תיקונים]\n") == "[דרושים תיקונים]"
    assert report_format.parse_verdict("## הערכה כוללת\n[מוכן למיזוג]") == "[מוכן למיזוג]"
    assert (
        report_format.parse_verdict("## Overall Assessment\n[NEEDS CHANGES]") == "[NEEDS CHANGES]"
    )
    assert report_format.parse_verdict("no verdict here") == ""


def test_parse_verdict_legacy_heading_fallback():
    legacy = "## Verdict (Ready for PR / Needs changes)\nNeeds changes\n"
    assert report_format.parse_verdict(legacy) == "Needs changes"


def test_finalize_report_hebrew_wraps_rtl_and_appends_trailer():
    body = "### דוח סקירת קוד\n\n## הערכה כוללת\n[מוכן למיזוג]"
    out = report_format.finalize_report(body, "he", "## הקשר שנקרא\nאין.")
    assert out.startswith('<div dir="rtl">')
    assert out.rstrip().endswith("</div>")
    assert "## הקשר שנקרא" in out


def test_finalize_report_prepends_opening_if_missing():
    out = report_format.finalize_report("## הערכה כוללת\n[חסום]", "he", "trailer")
    assert "### דוח סקירת קוד" in out


def test_finalize_report_english_has_no_rtl_wrapper():
    out = report_format.finalize_report(
        "### Code Review Report\nbody", "en", "## Project context used"
    )
    assert '<div dir="rtl">' not in out
    assert out.startswith("### Code Review Report")


def test_finalize_report_strips_emoji():
    out = report_format.finalize_report("### דוח סקירת קוד\nשורה ✅ עם אמוג'י 🚀", "he", "t")
    assert "✅" not in out
    assert "🚀" not in out


def test_finalize_report_drops_off_allowlist_links_keeps_allowed():
    body = (
        "### דוח סקירת קוד\n"
        "ראי [מקור טוב](https://docs.python.org/3/) וגם [מקור רע](https://evil.example.com/x)."
    )
    out = report_format.finalize_report(body, "he", "t")
    assert "https://docs.python.org/3/" in out  # allowed link kept
    assert "evil.example.com" not in out  # off-list link removed
    assert "מקור רע" in out  # the link text is preserved


def test_hebrew_prose_fixes_dash_outside_backticks_only():
    # Em dash in prose becomes a colon; a dash inside inline code is left untouched.
    body = "### דוח סקירת קוד\nזה טקסט — עם מקף, אבל `a - b` נשאר."
    out = report_format.finalize_report(body, "he", "t")
    assert "טקסט: עם מקף" in out
    assert "`a - b`" in out  # inline-code span preserved


def test_feminize_rewrites_masculine_imperatives_outside_code():
    body = "### דוח סקירת קוד\nהרץ את הטסטים, ודא שאין שגיאות, ובדוק `run()`."
    out = report_format.finalize_report(body, "he", "t")
    assert "הריצי" in out and "ודאי" in out and "בדקי" in out
    assert "הרץ " not in out and "ודא " not in out
    assert "`run()`" in out  # inline code untouched


def test_feminize_keeps_already_feminine_and_prefixed_forms():
    # 'ודאי' is already feminine; a ו-prefixed masculine imperative is still fixed.
    out = report_format.feminize("ודאי שהכול תקין והרץ שוב")
    assert "ודאי" in out
    assert "והריצי" in out  # ו + הרץ → ו + הריצי


def test_masculine_imperatives_in_detects_and_passes_when_clean():
    assert "הרץ" in report_format.masculine_imperatives_in("בבקשה הרץ את זה")
    assert report_format.masculine_imperatives_in("הריצי את הטסטים ובדקי את הפלט") == []
    # a finished feminized report has none left
    out = report_format.finalize_report("### דוח סקירת קוד\nהרץ, ודא, בדוק.", "he", "t")
    assert report_format.masculine_imperatives_in(out) == []


def test_finalize_report_injects_header_below_opening():
    pr_line = "**PR:** [#31](https://github.com/o/r/pull/31) — t → main"
    header = f"**משימה:** x  \n**כותבת:** Sara  \n{pr_line}"
    out = report_format.finalize_report(
        "### דוח סקירת קוד\n\n## כיסוי דרישות\nאין", "he", "trailer", header=header
    )
    # Header sits right under the opening, and its em dash / PR link survive verbatim.
    assert "**כותבת:** Sara" in out
    assert "[#31](https://github.com/o/r/pull/31)" in out
    assert "— t → main" in out
    opening_at = out.index("### דוח סקירת קוד")
    header_at = out.index("**משימה:** x")
    section_at = out.index("## כיסוי דרישות")
    assert opening_at < header_at < section_at


def test_inject_header_drops_model_preamble_before_first_section():
    # The model ignored "no header" and wrote its own **משימה:** line + invented sections.
    body = (
        "### דוח סקירת קוד\n\n"
        "**משימה:** model wrote this\n\n"
        "## מה\nסיכום שהמודל המציא\n\n"
        "## כיסוי דרישות\n- דרישה [מולא]\n\n"
        "## הערכה כוללת\n[מוכן למיזוג]"
    )
    header = "**משימה:** real task  \n**כותבת:** Sara"
    out = report_format.finalize_report(body, "he", "trailer", header=header)
    assert "**כותבת:** Sara" in out
    assert "model wrote this" not in out  # stray header line dropped
    assert "## מה" not in out and "המציא" not in out  # invented preamble dropped
    assert "## כיסוי דרישות" in out  # standard skeleton kept
    # header sits directly before the first standard section
    assert out.index("**כותבת:** Sara") < out.index("## כיסוי דרישות")
