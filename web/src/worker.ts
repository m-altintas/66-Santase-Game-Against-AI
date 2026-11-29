// Runs the santase package inside Pyodide. All game logic lives here, off the UI thread.

import { loadPyodide, version, type PyodideInterface } from "pyodide";
import type { Ready, Request, Response } from "./protocol";

// The first message carries the absolute URL of the py/ folder (wheel, weights, manifest).
async function boot(PY_DIR: URL): Promise<{ py: PyodideInterface; ready: Ready }> {
  const start = performance.now();
  const manifest = await (await fetch(new URL("manifest.json", PY_DIR), { cache: "no-store" })).json();
  const files = new URL(`${manifest.dir}/`, PY_DIR);
  const py = await loadPyodide({ indexURL: `https://cdn.jsdelivr.net/pyodide/v${version}/full/` });
  await py.loadPackage(["numpy", "micropip"]);
  const micropip = py.pyimport("micropip");
  await micropip.install(new URL(manifest.wheel, files).href);

  const weights = new Uint8Array(await (await fetch(new URL(`${manifest.model}.npz`, files))).arrayBuffer());
  py.FS.mkdirTree("/models");
  py.FS.writeFile(`/models/${manifest.model}.npz`, weights);

  py.runPython(`
import json
from santase.session import Session
session = None

def handle(request):
    global session
    req = json.loads(request)
    if req["kind"] == "new":
        session = Session(seed=req["seed"], bot=req["bot"])
        view = session.view()
    elif req["kind"] == "play":
        view = session.play(req["action"])
    else:
        view = session.bot_turn()
    return json.dumps(view)
`);
  return { py, ready: { ready: true, model: manifest.model, loadMs: performance.now() - start } };
}

let booting: ReturnType<typeof boot> | undefined;

self.onmessage = async (msg: MessageEvent<{ init: string } | { id: number; request: Request }>) => {
  if ("init" in msg.data) {
    booting = boot(new URL(msg.data.init));
    booting.then(({ ready }) => self.postMessage(ready)).catch((err) => self.postMessage({ bootError: String(err) }));
    return;
  }
  if (!booting) throw new Error("worker not initialised");
  const { id, request } = msg.data;
  const { py } = await booting;
  const handle = py.globals.get("handle");
  const start = performance.now();
  let response: Response;
  try {
    const view = JSON.parse(handle(JSON.stringify(request)));
    response = { id, ok: true, view, ms: performance.now() - start };
  } catch (err) {
    response = { id, ok: false, error: String(err).split("\n").slice(-2).join(" ") };
  } finally {
    handle.destroy();
  }
  self.postMessage(response);
};
