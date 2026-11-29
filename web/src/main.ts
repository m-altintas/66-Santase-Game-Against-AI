import "./style.css";
import { Engine } from "./engine";
import type { View } from "./protocol";
import { narrate, render, renderDealEnd } from "./render";

const BOT_DELAY_MS = 600;

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const board = $("board");
const status = $("status");
const score = $("score");
const log = $("log");
const opponentPicker = $<HTMLSelectElement>("opponent");
const newButton = $<HTMLButtonElement>("new");
const dealEnd = $<HTMLDialogElement>("deal-end");
const dealEndBody = $("deal-end-body");
const dealEndButton = $<HTMLButtonElement>("deal-end-continue");
const rules = $<HTMLDialogElement>("rules");

const engine = new Engine();
let busy = false;
let dealsShown = 0; // finished deals already shown in the deal-end dialog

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
}

/** When a deal has just ended, show its result and wait until the dialog is closed. */
async function pauseAfterDeal(view: View): Promise<void> {
  const finished = view.match.deal + (view.match.winner !== null ? 1 : 0);
  if (!view.last_deal || finished <= dealsShown) return;
  dealsShown = finished;
  setStatus("Deal over.");
  renderDealEnd(dealEndBody, view);
  dealEndButton.textContent = view.match.winner !== null ? "New match" : "Next deal";
  dealEnd.showModal();
  await new Promise((resolve) => dealEnd.addEventListener("close", resolve, { once: true }));
}

async function act(request: Parameters<Engine["send"]>[0]): Promise<void> {
  if (busy) return;
  busy = true;
  setStatus("…");
  let matchOver = false;
  try {
    let { view, ms } = await engine.send(request);
    show(view);
    await pauseAfterDeal(view);
    while (!view.your_turn && view.match.winner === null) {
      setStatus("Bot is thinking…");
      await new Promise((r) => setTimeout(r, BOT_DELAY_MS));
      ({ view, ms } = await engine.send({ kind: "bot" }));
      console.info(`[santase] bot move ${ms.toFixed(0)} ms`);
      show(view);
      await pauseAfterDeal(view);
    }
    matchOver = view.match.winner !== null;
    setStatus(matchOver ? "Match over." : "Your turn.");
  } catch (err) {
    setStatus(`Error: ${(err as Error).message}`);
  } finally {
    busy = false;
  }
  if (matchOver) newMatch();
}

function newMatch(): void {
  dealsShown = 0;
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
dealEndButton.onclick = () => dealEnd.close();
$("rules-open").onclick = () => rules.showModal();
$("rules-close").onclick = () => rules.close();
