// Draws a View. Display only: which moves are possible comes from view.legal.

import type { DealResult, GameEvent, View } from "./protocol";

const SUITS: Record<string, string> = { C: "♣", D: "♦", H: "♥", S: "♠" };
const NAMES = ["You", "Bot"];
const REASONS: Record<string, string> = {
  declared_out: "declared out",
  wrong_declaration: "wrong declaration",
  closer_failed: "closer failed",
  closer_won: "closer won",
  cards_exhausted: "last trick",
  draw: "draw",
};

export function cardLabel(card: string): string {
  return `${card.slice(0, -1)}${SUITS[card.slice(-1)]}`;
}

function el(tag: string, cls = "", text = ""): HTMLElement {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text) node.textContent = text;
  return node;
}

function cardFace(card: string): HTMLElement {
  const suit = card.slice(-1);
  const face = el("div", `card face suit-${suit}`);
  face.dataset.card = card;
  face.append(el("span", "rank", card.slice(0, -1)), el("span", "pip", SUITS[suit]));
  return face;
}

function cardBack(): HTMLElement {
  return el("div", "card back");
}

const ACTION_LABELS: Record<string, (arg: string) => string> = {
  marriage: (s) => `Marriage ${SUITS[s.toUpperCase()]}`,
  exchange: () => "Exchange 9",
  close: () => "Close talon",
  out: () => "Out (66)",
};

export function narrate(e: GameEvent): string | null {
  const who = e.player === undefined ? "" : NAMES[e.player];
  switch (e.type) {
    case "card_played":
      return `${who} played ${cardLabel(e.card as string)}`;
    case "trick_taken":
      return `${NAMES[e.winner as number]} took the trick`;
    case "marriage_announced":
      return `${who} announced ${e.points} in ${SUITS[e.suit as string]}`;
    case "trump_exchanged":
      return `${who} exchanged the 9 for ${cardLabel(e.taken as string)}`;
    case "talon_closed":
      return `${who} closed the talon`;
    case "trump_card_taken":
      return `${who} took the trump card ${cardLabel(e.card as string)}`;
    case "out_declared":
      return `${who} declared out`;
    default:
      return null;
  }
}

export function dealSummary(d: DealResult): string {
  const head = d.winner === null ? "Draw" : `${NAMES[d.winner]} +${d.game_points}`;
  return `${head} (${REASONS[d.reason] ?? d.reason}). Card points: you ${d.card_points[0]}, bot ${d.card_points[1]}.`;
}

function cardRow(label: string, cards: string[]): HTMLElement {
  const row = el("div", "reveal-row");
  const faces = el("div", "reveal-cards");
  cards.forEach((card) => faces.append(cardFace(card)));
  row.append(el("span", "reveal-label", label), faces);
  return row;
}

export function renderDealEnd(root: HTMLElement, view: View): void {
  const deal = view.last_deal!;
  const winner = view.match.winner;
  const title =
    winner !== null
      ? winner === 0 ? "You won the match!" : "The bot won the match."
      : deal.winner === null ? "Draw" : deal.winner === 0 ? "You win the deal" : "The bot wins the deal";

  const developer = el("details", "developer");
  developer.append(
    el("summary", "", "Developer view: the deal as dealt"),
    cardRow("Your hand", deal.dealt.hands[0]),
    cardRow("Bot's hand", deal.dealt.hands[1]),
    cardRow("Talon (draw order, trump last)", deal.dealt.talon),
  );

  root.replaceChildren(
    el("h2", "", title),
    el("p", "", dealSummary(deal)),
    el("p", "match-score", `Match: you ${view.match.scores[0]} : ${view.match.scores[1]} bot (to ${view.match.target})`),
    developer,
  );
}

export function render(root: HTMLElement, view: View, onAction: (action: string) => void): void {
  const legal = new Set(view.legal);

  const opponent = el("div", "row opponent");
  for (let i = 0; i < view.opponent_cards; i++) opponent.append(cardBack());

  const table = el("div", "row table");
  const talon = el("div", "talon");
  if (view.talon > 0) {
    if (view.trump_card) talon.append(cardFace(view.trump_card));
    talon.append(cardBack(), el("span", "count", `${view.talon}`));
  }
  if (view.closed_by !== null) talon.append(el("span", "closed", "closed"));
  talon.append(el("span", "trump", `Trump ${SUITS[view.trump_suit]}`));
  const trick = el("div", "trick");
  view.trick.forEach((card) => trick.append(cardFace(card)));
  table.append(talon, trick);

  const hand = el("div", "row hand");
  for (const card of view.hand) {
    const face = cardFace(card);
    if (legal.has(`play:${card}`)) {
      face.classList.add("playable");
      face.onclick = () => onAction(`play:${card}`);
    }
    hand.append(face);
  }

  const actions = el("div", "row actions");
  for (const action of view.legal.filter((a) => !a.startsWith("play:"))) {
    const [head, arg = ""] = action.split(":");
    const button = el("button", "", ACTION_LABELS[head]?.(arg) ?? action) as HTMLButtonElement;
    button.onclick = () => onAction(action);
    actions.append(button);
  }

  root.replaceChildren(opponent, table, hand, actions);
}
