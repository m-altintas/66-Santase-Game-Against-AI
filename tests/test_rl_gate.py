"""The promotion gate and the model registry."""

import json
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("torch")
from santase.rl import gate
from santase.rl.train import Net, export


def test_decide_accepts_only_a_clear_winner() -> None:
    assert gate.decide("greedy", "random", deals=30, workers=1)["accepted"]
    assert not gate.decide("random", "greedy", deals=30, workers=1)["accepted"]


def fake_run(tmp_path: Path) -> Path:
    run_dir = tmp_path / "runs" / "v9"
    run_dir.mkdir(parents=True)
    export(Net(), run_dir / "model.npz")
    (run_dir / "config.json").write_text(json.dumps({"iterations": 1}))
    (run_dir / "metrics.csv").write_text("iteration,entropy\n1,0.5\n")
    return run_dir / "model.npz"


@pytest.mark.parametrize("accepted", [True, False])
def test_main_records_only_accepted_models(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, accepted: bool
) -> None:
    model = fake_run(tmp_path)
    monkeypatch.chdir(tmp_path)
    seen: dict[str, Any] = {}

    def fake_decide(
        candidate: str, opponent: str, deals: int, workers: int, prefix: str
    ) -> dict[str, Any]:
        seen["opponent"], seen["prefix"] = opponent, prefix
        return {"accepted": accepted, "ci95": [0.6, 0.7] if accepted else [0.4, 0.5]}

    monkeypatch.setattr(gate, "decide", fake_decide)
    monkeypatch.setattr(
        sys,
        "argv",
        ["gate", str(model), "--version", "v9", "--baseline", "greedy", "--prefix", "fresh"],
    )
    if accepted:
        gate.main()
        registry = json.loads((tmp_path / "models" / "registry.json").read_text())
        assert registry[0]["version"] == "v9" and (tmp_path / "models" / "v9.npz").exists()
        assert registry[0]["training"]["final_metrics"] == {"iteration": "1", "entropy": "0.5"}
        assert seen["opponent"] == "greedy"
        assert seen["prefix"] == "fresh" and registry[0]["gate"]["prefix"] == "fresh"
        assert gate.incumbent(registry, "greedy") == "policy:models/v9.npz"
    else:
        with pytest.raises(SystemExit, match="rejected"):
            gate.main()
        assert not (tmp_path / "models").exists()


def test_prefix_changes_the_deals() -> None:
    a = gate.decide("greedy", "random", deals=20, workers=1, prefix="a")
    b = gate.decide("greedy", "random", deals=20, workers=1, prefix="b")
    assert a != b


def never_play(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object, **__: object) -> dict[str, Any]:
        pytest.fail("the gate played before validating its inputs")

    monkeypatch.setattr(gate, "decide", fail)


@pytest.mark.parametrize("version", ["../escape", "a/b", "", "v 1"])
def test_main_rejects_unsafe_versions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str
) -> None:
    model = fake_run(tmp_path)
    monkeypatch.chdir(tmp_path)
    never_play(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["gate", str(model), "--version", version])
    with pytest.raises(SystemExit, match="version"):
        gate.main()
    assert not (tmp_path / "models").exists()


def test_main_refuses_to_overwrite_a_model_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = fake_run(tmp_path)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "v9.npz").write_bytes(b"keep")
    never_play(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["gate", str(model), "--version", "v9"])
    with pytest.raises(SystemExit, match="exists"):
        gate.main()
    assert (tmp_path / "models" / "v9.npz").read_bytes() == b"keep"


def test_main_needs_a_run_directory_before_playing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = tmp_path / "loose.npz"
    export(Net(), model)
    monkeypatch.chdir(tmp_path)
    never_play(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["gate", str(model), "--version", "v9"])
    with pytest.raises(SystemExit, match="run directory"):
        gate.main()
