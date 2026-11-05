// The distilled state the mod keeps in the session: plain data cut from board.json / agents.json / pipelines.json,
// never the 400 KB documents themselves. Everything here was H3-scanned by agents/bin/board before it was published.
export type Row = { n: string; slot: string; what: string; next: string }
export type Thread = { thread: string; on: string; since: string }
export type Review = {
  lastMarker: string // date of the last overmind review marker, '' if none
  debriefsSince: number
  drift: { hookAsk: number; hookBlock: number; classifierDeny: number; waived: number } // drift.log lines since that marker
  gates: string // last line of the gates run, '' if none was recorded
  golden: { caught: number; total: number; ts: string } | null
}
export type Topic = { color: string; topic: string; ids: string[] }
export type Board = {
  renderedEpoch: number // unix seconds the board was rendered (node1's 2-minute timer)
  lastWake: string
  now: string
  deck: string
  week: string
  nextAgeHours: number
  priorities: Row[] // priorities.md, ranked; the first three are "your three"
  asksOpen: number // open Ask the owner rows
  open: number // open initiatives
  openIds: string[] // open / waiting / running card ids: the ones the board page has an anchor for
  waiting: string[] // every Ask the owner card title (open and answered)
  watching: number
  acts: string[] // autonomous actions in the last 24 h, newest first
  brief: string // the morning brief's first lines
  tick: string // "10-21 06:04 propose success" or "none"
  ceiling: string // "$1.07/$25"
  ceilingCell: { text: string; spent: boolean } | null // the binding ceiling (live when the live seats run): "live $11.11/$10 SPENT · 3 held"
  oldestAsk: { n: string; ageDays: number; reply: string } | null // the longest-open Ask the owner row
  plan: string // "5h 0% · 7d 27%"
  arcAlarms: string[] // "30 DEAD STALE" per spec with an alarm
  threads: Thread[] // threads tagged owner: the world is waiting on him
  errors: number // sections the board could not parse
  strategist: { mode: string; ok: boolean; rc: number | null; lastRun: string } | null // framework.strategist
  coordinator: { pending: number; asks: number; lastEpoch: number } | null // framework.coordinator
  staleGuard: string[] // alarms.stale_guard: installed guard files that differ from the repo
  recentDenies: number // alarms.recent_denies: interactive guard denies in the last 15 min
  review: Review | null
  topics: Topic[] // board.json `topics` (80-work-alignment M3); [] until it lands
}
export type Sub = { type: string; label: string; state: 'working' | 'quiet' | 'blocked'; min: number }
export type Who = {
  id: string; title: string // title as published, minus the `*` and backticks (a leading `✓` stays: it marks a closed session)
  mark: '*' | '✓' | '' // the title's leading state mark: `*` a live tab, `✓` closed ("finished, do not reopen"), '' neither
  role: string; model: string; busy: boolean; idleMin: number; ageMin: number
  usd: number; ctx: number; initiative: string; subs: Sub[]
}
export type Done = { parent: string; type: string; label: string; outcome: string; usd: number; finished: string }
export type Agents = {
  epoch: number
  who: Who[]
  recent: Done[] // subagents of the last 24 h, newest first
  usd: { attended: number; subagents: number; coordinator: number; strategist: number; total: number }
}
export type PipeRow = { text: string; pct: number; tone: string; bare: boolean }
export type PipeItem = { kind: string; title: string; error: string; rows: PipeRow[] }
export type PipeGroup = { title: string; rows: PipeRow[]; items: PipeItem[] }

declare module 'claude-code' {
  interface PluginState {
    'adjutant-board': {
      board: Board | null; agents: Agents | null; pipes: PipeGroup[]; me: string; fetchedAt: number; polled: boolean; frame: number
    }
  }
}
