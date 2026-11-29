#!/usr/bin/env bash
# Builds the santase wheel and copies the released weights into public/py for the worker.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
root="$(cd "$here/.." && pwd)"
out="$here/public/py"
rm -rf "$out" && mkdir -p "$out"
python -m pip wheel "$root" --no-deps --quiet -w "$out"
wheel="$(basename "$(ls "$out"/santase-*.whl)")"
model="$(python -c "import json,sys; print(json.load(open(sys.argv[1]))[-1]['version'])" "$root/models/registry.json")"
cp "$root/models/$model.npz" "$out/"
printf '{"wheel": "%s", "model": "%s"}\n' "$wheel" "$model" > "$out/manifest.json"
echo "public/py: $wheel, $model.npz"
