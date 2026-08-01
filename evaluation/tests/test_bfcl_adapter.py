"""L1 offline unit tests for the BFCL adapter (plan step 1-6)."""

from __future__ import annotations

from evaluation.adapters.bfcl_adapter import (
    BFCLCase,
    check_tool_calls,
    function_to_schema,
    load_bfcl_cases,
)

_SIMPLE_FUNC = {
    "name": "calculate_triangle_area",
    "description": "Area of a triangle.",
    "parameters": {
        "type": "dict",
        "properties": {
            "base": {"type": "integer", "description": "base"},
            "height": {"type": "integer", "description": "height"},
            "unit": {"type": "string", "description": "unit"},
        },
        "required": ["base", "height"],
    },
}

_NESTED_FUNC = {
    "name": "weird.tool",
    "description": "nested",
    "parameters": {
        "type": "dict",
        "properties": {
            "config": {"type": "dict", "description": "nested object"},
            "tags": {"type": "array", "items": {"type": "string"}},
            "mystery": {"type": "frozenset", "description": "unknown type"},
        },
        "required": ["config"],
    },
}


class TestSignatureConversion:
    def test_basic_schema(self):
        schema, degraded = function_to_schema(_SIMPLE_FUNC)
        assert schema["name"] == "calculate_triangle_area"
        props = schema["parameters"]["properties"]
        assert props["base"]["type"] == "integer"
        assert props["unit"]["type"] == "string"
        assert schema["parameters"]["required"] == ["base", "height"]
        assert degraded == []

    def test_name_sanitized(self):
        schema, _ = function_to_schema(_NESTED_FUNC)
        assert schema["name"] == "weird_tool"  # dot → underscore

    def test_unknown_type_degrades_to_string(self):
        schema, degraded = function_to_schema(_NESTED_FUNC)
        assert schema["parameters"]["properties"]["mystery"]["type"] == "string"
        assert any("mystery" in d for d in degraded)

    def test_array_items_preserved(self):
        schema, _ = function_to_schema(_NESTED_FUNC)
        tags = schema["parameters"]["properties"]["tags"]
        assert tags["type"] == "array"
        assert tags["items"]["type"] == "string"


def _case(scenario, gold):
    return BFCLCase(
        case_id="t0",
        scenario=scenario,
        question="q",
        functions=[_SIMPLE_FUNC],
        ground_truth=gold,
    )


class TestASTChecker:
    def test_correct_call(self):
        gold = [{"calculate_triangle_area": {"base": [10], "height": [5], "unit": ["units", ""]}}]
        calls = [{"name": "calculate_triangle_area", "args": {"base": 10, "height": 5}}]
        res = check_tool_calls(calls, _case("simple", gold))
        assert res["correct"] is True

    def test_missing_required_param(self):
        gold = [{"calculate_triangle_area": {"base": [10], "height": [5]}}]
        calls = [{"name": "calculate_triangle_area", "args": {"base": 10}}]
        res = check_tool_calls(calls, _case("simple", gold))
        assert res["correct"] is False

    def test_wrong_value(self):
        gold = [{"calculate_triangle_area": {"base": [10], "height": [5]}}]
        calls = [{"name": "calculate_triangle_area", "args": {"base": 99, "height": 5}}]
        res = check_tool_calls(calls, _case("simple", gold))
        assert res["correct"] is False

    def test_numeric_coercion(self):
        gold = [{"calculate_triangle_area": {"base": [10], "height": [5]}}]
        calls = [{"name": "calculate_triangle_area", "args": {"base": "10", "height": 5.0}}]
        res = check_tool_calls(calls, _case("simple", gold))
        assert res["correct"] is True

    def test_optional_param_absent_ok(self):
        gold = [{"calculate_triangle_area": {"base": [10], "height": [5], "unit": ["units", ""]}}]
        calls = [{"name": "calculate_triangle_area", "args": {"base": 10, "height": 5}}]
        assert check_tool_calls(calls, _case("simple", gold))["correct"] is True

    def test_parallel_order_independent(self):
        gold = [
            {"spotify_play": {"artist": ["Taylor Swift"], "duration": [20]}},
            {"spotify_play": {"artist": ["Maroon 5"], "duration": [15]}},
        ]
        calls = [
            {"name": "spotify_play", "args": {"artist": "Maroon 5", "duration": 15}},
            {"name": "spotify_play", "args": {"artist": "Taylor Swift", "duration": 20}},
        ]
        res = check_tool_calls(calls, _case("parallel", gold))
        assert res["correct"] is True

    def test_too_few_calls(self):
        gold = [
            {"f": {"a": [1]}},
            {"f": {"a": [2]}},
        ]
        calls = [{"name": "f", "args": {"a": 1}}]
        res = check_tool_calls(calls, _case("parallel", gold))
        assert res["correct"] is False

    def test_excess_calls_rejected(self):
        # BFCL AST checks the call count exactly: an extra call is a failure
        # even when every gold entry is matched.
        gold = [{"f": {"a": [1]}}]
        calls = [
            {"name": "f", "args": {"a": 1}},
            {"name": "g", "args": {"b": 2}},
        ]
        res = check_tool_calls(calls, _case("simple", gold))
        assert res["correct"] is False

    def test_irrelevance_no_call_is_correct(self):
        res = check_tool_calls([], _case("irrelevance", []))
        assert res["correct"] is True
        assert res["made_call"] is False

    def test_irrelevance_spurious_call_is_wrong(self):
        calls = [{"name": "calculate_triangle_area", "args": {"base": 1, "height": 1}}]
        res = check_tool_calls(calls, _case("irrelevance", []))
        assert res["correct"] is False
        assert res["made_call"] is True


class TestLoader:
    def test_loads_downloaded_simple(self):
        # Uses the on-disk BFCL data downloaded during setup.
        try:
            cases = load_bfcl_cases("simple")
        except FileNotFoundError:
            import pytest

            pytest.skip("BFCL data not downloaded")
        assert len(cases) > 100
        first = cases[0]
        assert first.scenario == "simple"
        assert first.question
        assert first.functions
        assert first.ground_truth  # simple has gold

    def test_irrelevance_has_no_gold(self):
        try:
            cases = load_bfcl_cases("irrelevance")
        except FileNotFoundError:
            import pytest

            pytest.skip("BFCL data not downloaded")
        assert cases
        assert all(not c.expects_call for c in cases)
        assert all(c.ground_truth == [] for c in cases)
