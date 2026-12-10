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
