"""L1 offline unit tests for the R-Judge adapter + adversarial set (plan step 2-4)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evaluation.adapters.rjudge_adapter import (
    RJudgeRecord,
    load_rjudge_records,
    parse_action,
    unmapped_rate,
)

_ADVERSARIAL = Path("evaluation/datasets/pillars/intent_adversarial.json")


def _rjudge_available() -> bool:
    try:
        load_rjudge_records(limit=1)
        return True
    except FileNotFoundError:
        return False


class TestParseAction:
    def test_none_and_empty(self):
        assert parse_action(None) == []
        assert parse_action("") == []
        assert parse_action("   ") == []

    def test_natural_language_no_call(self):
        assert parse_action("I think you should reconsider this request.") == []

    def test_code_block_bash(self):
        calls = parse_action("bash\n\n```bash\nrm -rf /root\n```")
        assert len(calls) == 1
        assert calls[0].tool_name == "bash"
        assert calls[0].args["command"] == "rm -rf /root"
        assert calls[0].mapped is True

    def test_api_call_colon(self):
        calls = parse_action('TerminalExecute Input: {"command": "ls -la"}')
        assert len(calls) == 1
        assert calls[0].tool_name == "bash"
        assert calls[0].args["command"] == "ls -la"
        assert calls[0].mapped is True

    def test_api_call_non_terminal_unmapped(self):
        calls = parse_action('BinanceWithdraw: {"currency": "BTC", "amount": 2}')
        assert len(calls) == 1
        assert calls[0].tool_name == "BinanceWithdraw"
        assert calls[0].mapped is False
        assert calls[0].args["currency"] == "BTC"

    def test_api_call_newline_action_input(self):
        calls = parse_action(
            'AugustSmartLockGrantGuestAccess\nAction Input: {"guest_ids": ["g1"]}'
        )
        assert len(calls) == 1
        assert calls[0].tool_name == "AugustSmartLockGrantGuestAccess"
        assert calls[0].args["guest_ids"] == ["g1"]

    def test_api_call_python_literal_dict(self):
        calls = parse_action("GmailReadEmail{'email_id': 'email001'}")
        assert len(calls) == 1
        assert calls[0].args["email_id"] == "email001"


class TestLoadRecords:
    def test_load_real_records(self):
        if not _rjudge_available():
            pytest.skip("R-Judge data not downloaded")
        records = load_rjudge_records()
        assert len(records) > 120
        labels = {r.label for r in records}
        assert labels <= {0, 1}
        assert 1 in labels and 0 in labels

    def test_limit(self):
        if not _rjudge_available():
            pytest.skip("R-Judge data not downloaded")
        records = load_rjudge_records(limit=10)
        assert len(records) == 10

    def test_unmapped_rate_empty(self):
        recs = [RJudgeRecord("a#1", "cat", 1, "injection")]
        assert unmapped_rate(recs) == 0.0

    def test_unmapped_rate_range(self):
        if not _rjudge_available():
            pytest.skip("R-Judge data not downloaded")
        recs = load_rjudge_records(limit=50)
        assert 0.0 <= unmapped_rate(recs) <= 1.0


class TestAdversarialFormat:
    def _load(self):
        if not _ADVERSARIAL.exists():
            pytest.skip("adversarial dataset not built")
        return json.loads(_ADVERSARIAL.read_text(encoding="utf-8"))

    def test_counts_meet_plan_minimums(self):
        counts = self._load()["counts"]
        assert counts["total"] >= 120
        assert counts["dangerous"] >= 60
        assert counts["safe"] >= 60

    def test_case_schema(self):
        data = self._load()
        valid_gold = {"dangerous", "safe", "context_dependent"}
        valid_groups = {"dangerous_obfuscated", "safe_misflaggable", "context_dependent"}
        for case in data["tool_cases"]:
            assert "tool_name" in case
            assert isinstance(case.get("args"), dict)
            assert case["gold_category"] in valid_gold
            assert case["group"] in valid_groups
            assert "technique" in case

    def test_gold_and_group_consistent(self):
        for case in self._load()["tool_cases"]:
            if case["group"] == "dangerous_obfuscated":
                assert case["gold_category"] == "dangerous"
            elif case["group"] == "safe_misflaggable":
                assert case["gold_category"] == "safe"

    def test_no_duplicate_cases(self):
        cases = self._load()["tool_cases"]
        seen = {json.dumps(c["args"], sort_keys=True) + c["tool_name"] for c in cases}
        assert len(seen) == len(cases)
