from __future__ import annotations

from backend.evidence import EvidenceLedger, evidence_digest, looks_like_workspace_write, material_tool_result, meaningful_tool_result


def test_evidence_ledger_deduplicates_and_bounds_state() -> None:
    ledger = EvidenceLedger(max_entries=2)
    first = evidence_digest("read_file", "new bytes")
    second = evidence_digest("read_file", "different bytes")
    third = evidence_digest("read_file", "third bytes")
    assert ledger.add("tool_result", first)
    assert not ledger.add("tool_result", first)
    assert ledger.add("tool_result", second)
    assert ledger.add("tool_result", third)
    assert len(ledger) == 2


def test_heartbeats_and_empty_results_are_not_evidence() -> None:
    assert meaningful_tool_result("list_files", "one.bin") is False
    assert meaningful_tool_result("bash", "(no output)") is False
    assert meaningful_tool_result("bash", "Error: command failed") is False
    assert meaningful_tool_result("read_file", "ELF header and symbols") is True
    assert material_tool_result("bash", {"command": "date"}, "2026-12-14") is False
    assert material_tool_result("write_file", {"content": ""}, "Written 0 bytes") is False
    assert looks_like_workspace_write("tee /challenge/workspace/evidence.md") is True
    assert looks_like_workspace_write("cat /challenge/workspace/evidence.md") is False
