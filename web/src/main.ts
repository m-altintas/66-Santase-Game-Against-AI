import "./style.css";
import { Engine } from "./engine";
import type { View } from "./protocol";
import { dealSummary, narrate, render } from "./render";

const BOT_DELAY_MS = 600;

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const board = $("board");
const status = $("status");
const score = $("score");
const log = $("log");
const opponentPicker = $<HTMLSelectElement>("opponent");
const newButton = $<HTMLButtonElement>("new");

const engine = new Engine();
let busy = false;
let lastDealShown: number | null = null;

function setStatus(text: string): void {
  status.textContent = text;
}

function show(view: View): void {
  score.textContent = `You ${view.match.scores[0]} : ${view.match.scores[1]} Bot (to ${view.match.target})`;
  log.replaceChildren(
    ...view.events.map(narrate).filter((line): line is string => line !== null).map((line) => {
      const li = document.createElement("li");
      li.textContent = line;
      return li;
    }),
  );
  log.scrollTop = log.scrollHeight;
  render(board, view, (action) => void act({ kind: "play", action }));
  if (view.last_deal && lastDealShown !== view.match.deal) {
    lastDealShown = view.match.deal;
    $("deal-result").textContent = `Last deal: ${dealSummary(view.last_deal)}`;
  }
}

async function act(request: Parameters<Engine["send"]>[0]): Promise<void> {
  if (busy) return;
  busy = true;
  setStatus("…");
  try {
    let { view, ms } = await engine.send(request);
    show(view);
    while (!view.your_turn && view.match.winner === null) {
      setStatus("Bot is thinking…");
      await new Promise((r) => setTimeout(r, BOT_DELAY_MS));
      ({ view, ms } = await engine.send({ kind: "bot" }));
      console.info(`[santase] bot move ${ms.toFixed(0)} ms`);
      show(view);
    }
    if (view.match.winner !== null) setStatus(view.match.winner === 0 ? "You won the match!" : "The bot won the match.");
    else setStatus(request.kind === "bot" ? "Your turn." : `Your turn. (last engine call ${ms.toFixed(0)} ms)`);
  } catch (err) {
    setStatus(`Error: ${(err as Error).message}`);
  } finally {
    busy = false;
  }
}

function newMatch(): void {
  lastDealShown = null;
  $("deal-result").textContent = "";
  const seed = Math.floor(Math.random() * 2 ** 31);
  void act({ kind: "new", seed, bot: opponentPicker.value });
}

setStatus("Loading the engine…");
engine.ready
  .then(({ model, loadMs }) => {
    const policy = opponentPicker.querySelector<HTMLOptionElement>('option[value="policy"]')!;
    policy.value = `policy:/models/${model}.npz`;
    policy.textContent = `RL agent (${model})`;
    console.info(`[santase] engine ready in ${loadMs.toFixed(0)} ms`);
    newButton.disabled = false;
    newMatch();
  })
  .catch((err) => setStatus(`Could not load the engine: ${err.message}`));

newButton.onclick = newMatch;
