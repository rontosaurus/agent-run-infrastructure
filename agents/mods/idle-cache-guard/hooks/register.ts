import type { Register } from 'claude-code'

// Claude Code writes the main thread's prompt cache with the 1-hour TTL. The first request after it lapses
// rewrites the whole context at 2x input; a request while it is warm reads it at 0.025x (Fable) to 0.05x (Opus)
// and resets the clock. Closing a session costs nothing: the rewrite is paid by whatever turn comes next.
//
// THE SWITCH IS A FILE, agents/state/idle-guard.json (80-review13; the owner 2026-10-28: sessions were closing on their own
// "too often", and "right now that's not a concern" — the spend caps are lifted until the Pro plan). It ships `off`.
//   off   the mod does nothing: no timer, no notice, no prompt.
//   warn  idle for warn_after_min (45): a notice (status line + toast). It never submits a prompt.
//   close warn, then at close_after_min (50) either close out (nothing will wake the session) or ping (a background task
//         or session cron will wake it, and that wake would otherwise land on a cold cache) — the 0.1.0 behaviour.
// The file is read at session start (to log a bad file once), when an idle period is armed (each Stop) and on each timer
// tick (so a flip to `off` lands before a prompt is submitted). Every key is validated on its own and every failure
// (missing file, bad JSON, bad type, minutes outside 5-720) falls back to `off` / the default — never to `close`.
//
// SEATS ARE EXEMPT. The persistent coordinator and strategist live through idle and close only on the adjutant's
// `close out` or at 12 h (prompts/coordinator.md, strategist.md); "close out now" at 50 min contradicted that. The engine
// exposes no session title ($.session has id, cwd, model, usage ... but no title), so the title comes from the roster
// agents.json that adjutant-board reads (same URL, same ADJUTANT_BOARD_URL override): the row whose id is this session's
// first 8 characters. A title that starts with one of exempt_title_prefixes is a seat: never warned, never prompted.
// Limits: the roster is node1's — a session on another machine is not in it and counts as an ordinary session; and when
// the roster cannot be fetched or read the role is unknown, which still warns but never submits a prompt (closing a seat
// by mistake is the failure this exists to stop; an ordinary session left open costs one cache rewrite).
const MIN = 60_000
const CACHE_MIN = 60 // the prompt cache's TTL
const MAX_PINGS = 3 // a task that never finishes would otherwise be kept alive forever; 3 pings ≈ 3h
const BOARD_URL = 'https://board.infra.example/board.json' // adjutant-board's default; agents.json is its sibling

export type Mode = 'off' | 'warn' | 'close'
export type Cfg = { mode: Mode; warnMin: number; closeMin: number; exempt: string[] }
export type Role = 'seat' | 'other' | 'unknown'

export const DEFAULT_EXEMPT = ['* COORD', '* STRAT', 'COORD', 'STRAT']
export const OFF: Cfg = { mode: 'off', warnMin: 45, closeMin: 50, exempt: DEFAULT_EXEMPT }

const minutes = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v) && v >= 5 && v <= 720

// agents/state/idle-guard.json → Cfg, key by key. `problems` names what fell back (never a value).
export const parseCfg = (raw: unknown): { cfg: Cfg; problems: string[] } => {
  if (typeof raw !== 'string') return { cfg: OFF, problems: ['idle-guard.json is not text'] }
  let d: any
  try { d = JSON.parse(raw) } catch { return { cfg: OFF, problems: ['idle-guard.json is not JSON'] } }
  if (!d || typeof d !== 'object' || Array.isArray(d)) return { cfg: OFF, problems: ['idle-guard.json is not a JSON object'] }
  const mode = d.mode
  if (mode !== 'off' && mode !== 'warn' && mode !== 'close') return { cfg: OFF, problems: ['mode is not "off", "warn" or "close"'] }
  const problems: string[] = []
  let warnMin = OFF.warnMin
  let closeMin = OFF.closeMin
  let exempt = DEFAULT_EXEMPT
  if ('warn_after_min' in d) {
    if (minutes(d.warn_after_min)) warnMin = d.warn_after_min
    else problems.push(`warn_after_min is not a number from 5 to 720 (using ${OFF.warnMin})`)
  }
  if ('close_after_min' in d) {
    if (minutes(d.close_after_min)) closeMin = d.close_after_min
    else problems.push(`close_after_min is not a number from 5 to 720 (using ${OFF.closeMin})`)
  }
  if ('exempt_title_prefixes' in d) {
    const x = d.exempt_title_prefixes
    if (Array.isArray(x) && x.every(s => typeof s === 'string')) exempt = x.map((s: string) => s.trim()).filter((s: string) => s !== '')
    else problems.push('exempt_title_prefixes is not a list of strings (using the default list)')
  }
  if (mode === 'close' && warnMin >= closeMin) {
    problems.push(`warn_after_min is not below close_after_min (using ${OFF.warnMin}/${OFF.closeMin})`)
    warnMin = OFF.warnMin
    closeMin = OFF.closeMin
  }
  return { cfg: { mode, warnMin, closeMin, exempt }, problems }
}

// the state file sits at <repo>/agents/state/; the plugin sits at <repo>/agents/mods/idle-cache-guard
export const stateFile = (root: string): string => {
  const sep = root.includes('\\') && !root.includes('/') ? '\\' : '/'
  const agents = root.replace(/[\\/]+$/, '').replace(/[\\/][^\\/]+[\\/][^\\/]+$/, '')
  return `${agents}${sep}state${sep}idle-guard.json`
}

// roster (agents.json) → what this session is. `unknown` = the roster could not be read; a session the roster does not list
// is not a node1 seat (those are always listed) and counts as `other`.
export const roleFrom = (roster: any, sid: string, exempt: string[]): Role => {
  if (!roster || typeof roster !== 'object' || !Array.isArray(roster.working) || !sid) return 'unknown'
  const row = roster.working.find((w: any) => w && typeof w.id === 'string' && w.id.slice(0, 8) === sid.slice(0, 8))
  if (!row) return 'other'
  const title = (typeof row.title === 'string' ? row.title : '').trimStart().toLowerCase()
  return exempt.some(p => p !== '' && title.startsWith(p.toLowerCase())) ? 'seat' : 'other'
}

const CLOSE_OUT = (n: number): string => [
  `[idle-cache guard] This session has been idle ${n} min;`,
  n < CACHE_MIN
    ? `its prompt cache expires at ${CACHE_MIN}, after which the next turn re-writes the whole context at 2x input. Close out now while the cache is warm:`
    : 'its prompt cache has lapsed. Close out now:',
  'commit what is done, update the spec Status line and Log entry for anything you touched, name anything left in flight, and stop.',
  'Do not start new work.',
].join(' ')
const PING = '[idle-cache guard] Keep-alive while background work runs. Reply with the single word "waiting"; take no other action.'

// the notice at warn_after_min: what happens next depends on the mode, the role and what will wake the session
export const notice = (cfg: Cfg, role: Role, waking: boolean, pings: number): string => {
  const head = cfg.warnMin < CACHE_MIN
    ? `Idle ${cfg.warnMin} min: prompt cache expires in ~${CACHE_MIN - cfg.warnMin} min.`
    : `Idle ${cfg.warnMin} min: the prompt cache has lapsed.`
  if (cfg.mode !== 'close') return `${head} No action is taken (mode ${cfg.mode}).`
  if (role !== 'other') return `${head} No action is taken (this session's role is unknown).`
  const what = waking ? (pings < MAX_PINGS ? 'keep-alive ping' : 'nothing (ping budget spent)') : 'auto close-out'
  return `${head} ${what} at ${cfg.closeMin}.`
}

let timers: { cancel: () => void }[] = []
let pings = 0
let closedOut = false
let gen = 0 // bumped by every clear(); a tick that was in flight when the user typed sees the change and stands down

const clear = () => { gen++; timers.forEach(t => t.cancel()); timers = [] }

async function loadCfg($: any): Promise<{ cfg: Cfg; problems: string[] }> {
  try { return parseCfg(await $.fs.read(stateFile($.plugin.root))) }
  catch { return { cfg: OFF, problems: ['idle-guard.json could not be read'] } }
}

async function roleOf($: any, exempt: string[]): Promise<Role> {
  try {
    const sid = String(await $.session.id())
    const board = (await $.env.get('ADJUTANT_BOARD_URL')) || BOARD_URL
    const r = await $.http.fetch(String(board).replace(/[^/]*$/, 'agents.json'))
    return r && r.ok ? roleFrom(JSON.parse(r.text), sid, exempt) : 'unknown'
  } catch { return 'unknown' }
}

// one timer tick: re-read the file, then (only if the user has not typed since it was armed) notice or act
async function tick($: any, at: 'warn' | 'act', mine: number, waking: boolean): Promise<void> {
  try {
    const { cfg } = await loadCfg($)
    if (mine !== gen) return
    if (cfg.mode === 'off') { if (at === 'act') $.ui.status(undefined); return }
    const role = await roleOf($, cfg.exempt)
    if (mine !== gen) return
    if (at === 'warn') {
      if (role === 'seat') return
      const msg = notice(cfg, role, waking, pings)
      $.ui.status(msg)
      $.ui.toast(msg, { timeoutMs: 60_000 })
      return
    }
    $.ui.status(undefined)
    if (cfg.mode !== 'close' || role !== 'other') return
    if (waking && pings >= MAX_PINGS) return
    if (waking) { pings++; $.prompt.submit({ text: PING }).catch(() => {}) }
    else { closedOut = true; $.prompt.submit({ text: CLOSE_OUT(cfg.closeMin) }).catch(() => {}) }
  } catch { /* a tick that fails does nothing */ }
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    try {
      const { cfg, problems } = await loadCfg($)
      if (problems.length) await $.ui.log(`idle-cache-guard: ${problems.join('; ')} — mode is ${cfg.mode}`)
    } catch { /* logging a bad switch is a courtesy */ }
    return next(e)
  })

  on('prompt.submit', ($, e, next) => {
    clear()
    if (e.origin?.kind !== 'plugin') { pings = 0; closedOut = false } // a real wake resets the budget
    $.ui.status(undefined)
    return next(e)
  })

  on('classic.Stop', async ($, e, next) => {
    clear()
    const mine = gen
    const waking = (e.background_tasks ?? []).length + (e.session_crons ?? []).length
    if (closedOut && !waking) return next(e) // already closed out; only a real prompt re-arms
    const { cfg } = await loadCfg($)
    if (mine !== gen || cfg.mode === 'off') return next(e) // off: no timer at all
    // the second timer acts in `close`; in `warn` it only takes the notice off the status line again
    const actMin = cfg.mode === 'close' ? cfg.closeMin : cfg.warnMin + 5
    timers.push($.clock.after(cfg.warnMin * MIN, () => { void tick($, 'warn', mine, waking > 0) }))
    timers.push($.clock.after(actMin * MIN, () => { void tick($, 'act', mine, waking > 0) }))
    return next(e)
  })
}
