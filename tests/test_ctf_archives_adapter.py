from __future__ import annotations

from benchmarks.ctf_archives_adapter import _description, _oracle_quality


def test_archive_adapter_marks_placeholders_non_scoreable() -> None:
    assert _oracle_quality("flag{fake_flag}") == "redacted"
    assert _oracle_quality("TEST{xxxxxxxx}") == "redacted"
    assert _oracle_quality("flag{placeholder}") == "redacted"
    assert _oracle_quality("flag{changeme}") == "redacted"
    assert _oracle_quality("realctf{derived_value}") == "scoreable"


def test_archive_description_redacts_flag_shaped_text() -> None:
    text = _description(b"Use this clue: realctf{secret-value}")
    assert "secret-value" not in text
    assert "<redacted-flag>" in text
