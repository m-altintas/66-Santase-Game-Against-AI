// Promise wrapper around the Pyodide worker.

import type { Ready, Request, Response, View } from "./protocol";

export class Engine {
  private worker = new Worker(new URL("./worker.ts", import.meta.url), { type: "module" });
  private nextId = 0;
  private pending = new Map<number, (r: Response) => void>();
  readonly ready: Promise<Ready>;

  constructor() {
    this.ready = new Promise((resolve, reject) => {
      this.worker.onmessage = (msg: MessageEvent) => {
        const data = msg.data;
        if ("ready" in data) resolve(data as Ready);
        else if ("bootError" in data) reject(new Error(data.bootError));
        else this.pending.get(data.id)?.(data as Response);
      };
    });
    this.worker.postMessage({ init: new URL(`${import.meta.env.BASE_URL}py/`, document.baseURI).href });
  }

  async send(request: Request): Promise<{ view: View; ms: number }> {
    const id = this.nextId++;
    const response = await new Promise<Response>((resolve) => {
      this.pending.set(id, resolve);
      this.worker.postMessage({ id, request });
    });
    this.pending.delete(id);
    if (!response.ok) throw new Error(response.error);
    return { view: response.view, ms: response.ms };
  }
}
