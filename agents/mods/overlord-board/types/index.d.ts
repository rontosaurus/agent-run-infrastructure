// The distilled board the mod keeps in session state: plain data cut from board.json (agents/bin/board --json),
// never the 400 KB document itself. Everything here is already H3-scanned by the board before it is published.
export type Row = { n: string; slot: string; what: string; next: string }
export type Thread = { thread: string; on: string; since: string }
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
  waiting: string[] // every Ask the owner card title (open and answered)
  watching: number
  acts: string[] // autonomous actions in the last 24 h, newest first
  brief: string // the morning brief's first lines
  tick: string // "10-21 06:04 propose success" or "none"
  ceiling: string // "$1.07/$25"
  plan: string // "5h 0% · 7d 27%"
  arcAlarms: string[] // "30 DEAD STALE" per spec with an alarm
  threads: Thread[] // threads tagged owner: the world is waiting on him
  errors: number // sections the board could not parse
}

declare module 'claude-code' {
  interface PluginState {
    'overlord-board': { board: Board | null; fetchedAt: number }
  }
}
