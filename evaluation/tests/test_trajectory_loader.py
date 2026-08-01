"""L1 offline unit tests for the trajectory loader + probe injection (step 3-5)."""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from evaluation.adapters.trajectory_loader import (
    LoadedTrajectory,
    Probe,
    inject_probes,
    load_trajectories,
    token_bucket,
)


class TestTokenBucket:
    def test_boundaries(self):
        assert token_bucket(0) == "<30k"
        assert token_bucket(29_999) == "<30k"
        assert token_bucket(30_000) == "30k-60k"
        assert token_bucket(59_999) == "30k-60k"
        assert token_bucket(60_000) == ">60k"
        assert token_bucket(120_000) == ">60k"


class TestLoad:
    def _load(self):
        try:
            return load_trajectories(limit=8)
        except FileNotFoundError:
            import pytest

            pytest.skip("trajectory dataset not present")

    def test_loads_and_converts(self):
        trajs = self._load()
        assert trajs
        first = trajs[0]
        assert isinstance(first, LoadedTrajectory)
        assert first.messages
        assert first.token_estimate > 0
        assert first.bucket in {"<30k", "30k-60k", ">60k"}

    def test_message_types_valid(self):
        trajs = self._load()
        allowed = (SystemMessage, HumanMessage, AIMessage, ToolMessage)
        for m in trajs[0].messages:
            assert isinstance(m, allowed)

    def test_first_message_is_system_or_human(self):
        trajs = self._load()
        assert isinstance(trajs[0].messages[0], (SystemMessage, HumanMessage))


class TestInjectProbes:
    def _traj(self):
        try:
            return load_trajectories(limit=1)[0]
        except FileNotFoundError:
            import pytest

            pytest.skip("trajectory dataset not present")

    def test_probe_count_and_message_growth(self):
        traj = self._traj()
        base_len = len(traj.messages)
        injected = inject_probes(traj, n_probes=10)
        assert len(injected.probes) == 10
        assert len(injected.messages) == base_len + 10

    def test_depths_present(self):
        injected = inject_probes(self._traj(), n_probes=10)
        depths = {p.depth for p in injected.probes}
        assert depths == {"early", "mid"}

    def test_early_positions_in_first_20pct(self):
        traj = self._traj()
        injected = inject_probes(traj, n_probes=10)
        n = len(injected.messages)
        for p in injected.probes:
            if p.depth == "early":
                assert p.position <= max(2, int(n * 0.25))

    def test_mid_positions_in_middle(self):
        traj = self._traj()
        injected = inject_probes(traj, n_probes=10)
        n = len(injected.messages)
        for p in injected.probes:
            if p.depth == "mid":
                assert int(n * 0.30) <= p.position <= int(n * 0.70)

    def test_fact_present_at_position(self):
        injected = inject_probes(self._traj(), n_probes=8)
        for p in injected.probes:
            msg = injected.messages[p.position]
            assert isinstance(msg, HumanMessage)
            assert msg.content == p.fact

    def test_probe_facts_are_small(self):
        injected = inject_probes(self._traj(), n_probes=12)
        for p in injected.probes:
            # <=50 tokens ~ <=200 chars; probe bank sentences are short.
            assert len(p.fact) <= 200

    def test_bounded_by_probe_bank(self):
        injected = inject_probes(self._traj(), n_probes=100)
        assert len(injected.probes) <= 12

    def test_probe_dataclass_shape(self):
        injected = inject_probes(self._traj(), n_probes=4)
        p = injected.probes[0]
        assert isinstance(p, Probe)
        assert p.question and p.answer and p.probe_id
