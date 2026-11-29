// Messages between the UI thread and the Pyodide worker. The view mirrors
// santase.session.Session.view(); the UI renders it and never applies rules itself.

export type GameEvent = { type: string; player?: number; [key: string]: unknown };

export interface DealResult {
  winner: number | null;
  game_points: number;
  reason: string;
  card_points: [number, number];
  events: GameEvent[];
  dealt: { hands: [string[], string[]]; talon: string[] }; // sent only after the deal
}

export interface View {
  hand: string[];
  trump_suit: string;
  trump_card: string | null;
  talon: number;
  opponent_cards: number;
  dealer: number;
  leader: number;
  your_turn: boolean;
  trick: string[];
  closed_by: number | null;
  events: GameEvent[];
  legal: string[];
  match: { scores: [number, number]; target: number; deal: number; winner: number | null };
  last_deal: DealResult | null;
}

export type Request =
  | { kind: "new"; seed: number; bot: string }
  | { kind: "play"; action: string }
  | { kind: "bot" };

export type Response =
  | { id: number; ok: true; view: View; ms: number }
  | { id: number; ok: false; error: string };

export interface Ready {
  ready: true;
  model: string;
  loadMs: number;
}
