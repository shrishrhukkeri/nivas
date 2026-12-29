export type Level = "info" | "advisory" | "warning" | "critical";
export type RoomName = "living" | "bedroom" | "kitchen" | "bathroom";
export type Lang = "en" | "hi" | "kn";
export interface Zone { id: string; unit: string; room: string; floor: number; x: number; z: number; w: number; d: number }
export interface Scene { key: string; icon: string; title: string; hint: string }
export interface Layout { height: number; units: string[]; corridors: string[]; zones: Zone[]; scenes: Scene[] }
export type Texts = Record<string, Record<string, [string, string, string]>>;
export interface Config { demo: boolean; who: string | null; layout: Layout; text: Texts; push_key: string }
export interface Alert { id: number; to: string; key: string; level: Level; params: Record<string, string | number>; incident: number | null; at: number }
export interface Incident {
  id: number; unit: string; room: string; hazard: "co" | "lpg" | "noise"; level: Level; value: number; peak: number;
  stage: "alert" | "paused" | "escalated" | "resolved"; left: number | null; age: number; node_lost: boolean; sensor_doubt: boolean; answered: boolean; log: [number, string][]; at: number; summary: string | null;
}
export interface Reply { severity: Level; explanation: string; likely_cause: string; actions: string[]; emergency_summary: string; confidence: number }
export interface Card {
  id: number; unit: string; room: string; kind: string; sensor: string; at: number; lang: Lang; question: string; incident: number | null;
  params: Record<string, Record<string, number | string | boolean>>; source: "sensors" | "rules" | "local" | "groq"; reviewed: boolean; thinking: boolean; reply: Reply; done?: string[]; seconds?: number;
}
export type DeviceState = "ok" | "warming" | "offline" | "missing" | "erratic" | "frozen" | "wrong" | "suspect";
export interface NodeHealth { node: "ok" | "offline" | "absent"; sensors: Record<string, DeviceState> }
export interface Fault { room: string; sensor: string | null; problem: string }
export interface Room { t?: number; rh?: number; co2?: number; co?: number; lpg?: number; pir?: number; window?: number; db?: number; online: boolean; real: boolean }
interface Base { rev?: number; now: number; speed: number; who: string; outdoor: { t: number; pm: number }; alerts: Alert[]; system: { mqtt: boolean; local: boolean; groq: boolean } }
export interface FlatState extends Base {
  unit: string; rooms: Record<RoomName, Room>; comfort: { vote: number; score: number; label: string; feels: number } | null;
  air: number | null; co2: number | null; ready: boolean; devices: Record<RoomName, NodeHealth>; occupancy: string; guests: boolean; forecast: number | null; ac: { on: number; set: number }; fan: number; locked: boolean; private: boolean; offset: number; auto: Auto;
  near: { unit: string; hazard: string }[]; status: string; incidents: Incident[]; history: Incident[]; cards: Card[];
}
export interface Auto { on: boolean; saved: boolean; paused: boolean; why: ("heat" | "crowd")[]; blocked: "" | "locked" | "offline"; fan: number; ac: number; set: number }
export interface UnitRow { id: string; risk: number; status: string; online: number; nodes: number; locked: boolean; faults: Fault[] }
export interface BuildingState extends Base { units: UnitRow[]; incidents: Incident[]; history: Incident[] }
export interface LabState {
  zones: Record<string, { co2: number; t: number; co: number; lpg: number; online: boolean; real: boolean; window: boolean; fan: boolean; ac: boolean }>; people: Record<string, number>;
  scenes: Record<string, string[]>; live: Record<string, string[]>; auto: Record<string, Auto & { t: number }>; units: UnitRow[]; incidents: Incident[];
  groq_online: boolean; groq_configured: boolean;
  kpi: { help_s: number | null; forecast_error: number | null; schema_first: number | null; answer_s: number | null; replies: number };
}
