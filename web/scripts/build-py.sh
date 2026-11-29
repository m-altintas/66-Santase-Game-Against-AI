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
# Content-addressed folder, so a browser never mixes a cached old wheel with a new page.
rev="$(cat "$out/$wheel" "$out/$model.npz" | sha256sum | cut -c1-12)"
mkdir "$out/$rev" && mv "$out/$wheel" "$out/$model.npz" "$out/$rev/"
printf '{"dir": "%s", "wheel": "%s", "model": "%s"}\n' "$rev" "$wheel" "$model" > "$out/manifest.json"
echo "public/py/$rev: $wheel, $model.npz"
