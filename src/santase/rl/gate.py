"""Promote a trained model only if it beats the incumbent.

    python -m santase.rl.gate runs/v1/model.npz --version v1 --deals 200

The candidate plays a mirrored arena match against the latest model in models/registry.json
(or against --baseline when the registry is empty). It is accepted only when the lower end of
the 95% interval on its game points per deal is above 0 (seeds are the sampling unit, since each
is played from both seats) and the lower end of the 95% Wilson interval on its win rate is above
WIN_RATE_FLOOR. Game points come first because a match is won on them, not on deals. The floor
stops a model that chases big deals while losing most of them. An accepted model is copied to
models/<version>.npz and recorded with its training summary and the arena result.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from santase.arena.report import summarize
from santase.arena.runner import run

MODELS = Path("models")
REGISTRY = MODELS / "registry.json"
WIN_RATE_FLOOR = 0.48


def load_registry(path: Path = REGISTRY) -> list[dict[str, Any]]:
    return json.loads(path.read_text()) if path.exists() else []


def incumbent(registry: list[dict[str, Any]], baseline: str) -> str:
    return f"policy:{registry[-1]['file']}" if registry else baseline


def decide(
    candidate: str, opponent: str, deals: int, workers: int, prefix: str = "gate"
) -> dict[str, Any]:
    results = run([candidate, opponent], deals, workers, prefix=prefix)
    summary = summarize([candidate, opponent], results)
    pair: dict[str, Any] = summary["pairs"][0]  # type: ignore[index]
    errors = len(summary["errors"])  # type: ignore[arg-type]
    return {
        "opponent": opponent,
        "deals": pair["deals"],
        "win_rate": pair["win_rate_a"],
        "ci95": pair["ci95"],
        "game_points_per_deal": pair["game_points_per_deal_a"],
        "game_points_ci95": pair["game_points_ci95_a"],
        "errors": errors,
        # a crashed deal is never ignored: it could be one the candidate was losing
        "accepted": errors == 0 and accept(pair["game_points_ci95_a"], pair["ci95"]),
    }


def accept(game_points_ci95: list[float], win_rate_ci95: list[float]) -> bool:
    return game_points_ci95[0] > 0 and win_rate_ci95[0] > WIN_RATE_FLOOR


def training_summary(run_dir: Path) -> dict[str, Any]:
    config = json.loads((run_dir / "config.json").read_text())
    lines = (run_dir / "metrics.csv").read_text().strip().splitlines()
    header, last = lines[0].split(","), lines[-1].split(",")
    return {
        "run": str(run_dir),
        "config": config,
        "final_metrics": dict(zip(header, last, strict=True)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Gate a trained model against the incumbent")
    parser.add_argument("model", type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--baseline", default="ismcts", help="opponent when no model exists yet")
    parser.add_argument("--deals", type=int, default=200)
    parser.add_argument("--prefix", default="gate", help="deal seed prefix; use a new one per test")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = parser.parse_args()

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.version):
        sys.exit(f"bad version name {args.version!r}: use letters, digits, '.', '_' or '-'")
    registry = load_registry()
    target = MODELS / f"{args.version}.npz"
    if any(entry["version"] == args.version for entry in registry) or target.exists():
        sys.exit(f"version {args.version} already exists")
    try:
        training = training_summary(args.model.parent)
    except (OSError, ValueError, IndexError) as error:
        sys.exit(f"the model must sit in a run directory with config.json and metrics.csv: {error}")
    result = decide(
        f"policy:{args.model}",
        incumbent(registry, args.baseline),
        args.deals,
        args.workers,
        args.prefix,
    )
    print(json.dumps(result, indent=2))
    if not result["accepted"]:
        sys.exit("rejected: the candidate does not beat the incumbent")
    MODELS.mkdir(exist_ok=True)
    shutil.copyfile(args.model, target)
    registry.append(
        {
            "version": args.version,
            "file": str(target),
            "created": datetime.now(UTC).isoformat(timespec="seconds"),
            "training": training,
            "gate": {**result, "prefix": args.prefix},
        }
    )
    staged = REGISTRY.with_suffix(".json.tmp")
    staged.write_text(json.dumps(registry, indent=2) + "\n")
    os.replace(staged, REGISTRY)  # atomic: a crash never leaves a half-written registry
    print(f"accepted as {args.version}")


if __name__ == "__main__":
    main()
