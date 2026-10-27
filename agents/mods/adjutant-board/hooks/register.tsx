import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { Agents, Board, Done, PipeGroup, PipeItem, PipeRow, Review, Row, Sub, Topic, Who } from '../types'

// The adjutant board above the prompt, plus a /board pane (spec 80, ROUTING §10; 80-adjutant-mod) — the home counterpart
// of an earlier kit's activity board. Same shape: it draws per role (the Adjutant board in an ADJ / LORD session, the
// Overmind board in a MIND session, one dim line elsewhere), role rows first (Adjutant, Coordinator, Strategist, their
// running subagents), then your three, pipelines, alerts (centred) and a foot. Unlike the earlier kit there is ONE data path
// on every host, all of it files agents/bin/board renders on node1 (docs/work-board.md): board.json every 60 s,
// agents.json and pipelines.json every 30 s, fetched over the LAN by the engine ($.http.fetch — the mod has no network of
// its own). All parsing of the state files lives in that script and its tests; this mod only distils the JSON into plain
// data, composes rows (`compose`, pure, tested on fixtures) and draws them. Drawn in the terminal / Desktop / VS Code
// surfaces only, never in a Remote Control client (on the phone the /band page is the same board). It reads and writes
// nothing else. Away from the LAN the fetches fail and the band stays empty.
const BOARD_URL = 'https://board.infra.example/board.json'
const POLL_MS = 60_000 // board.json re-renders every 2 min; a minute keeps the band within one render of it
const FAST_MS = 30_000 // agents.json / pipelines.json have their own 30 s timer on node1
const SPIN_MS = 250
const STALE_MS = 10 * 60_000 // older than this = the render timer on node1 is dead, which is itself a finding
const QUIET_MIN = 10 // an unfinished subagent whose parent has been idle this long is "quiet"
const ROTATE_K = 150 // H6's WARN_AT (agents/hooks/context-watch.conf): the attended session's rotation point
const WIP_INITIATIVES = 5 // ROUTING §7 WIP limits (agents/eval/config.json wip_initiatives / ask_backpressure)
const WIP_ASKS = 4
const PANE = 'adjutant-board'
const FRAMES = ['⠋', '⠙', '⠹', '⠸', '⠼', '⠴', '⠦', '⠧', '⠇', '⠏']
const SLOT_COLOR: Record<string, 'success' | 'suggestion' | 'warning' | 'planMode' | 'claude'> = {
  tap: 'success', reply: 'suggestion', 'at-pc': 'warning', evening: 'planMode', decide: 'claude',
}
// style tokens as an earlier mod's activity script uses them; colours are theme keys, so they follow the person's theme
const STYLE: Record<string, { color?: string; dimColor?: boolean; bold?: boolean }> = {
  adjutant: { color: 'claude', bold: true }, coordinator: { color: 'suggestion', bold: true }, strategist: { color: 'warning', bold: true },
  overseer: { color: 'planMode', bold: true }, agent: { color: 'merged' },
  block: { color: 'error', bold: true }, warn: { color: 'warning' }, blocked: { color: 'error' }, quiet: { color: 'warning' },
  ok: { color: 'success' }, bad: { color: 'error', bold: true }, dim: { dimColor: true }, plain: {},
  'h:agents': { color: 'claude', bold: true }, 'h:three': { color: 'success', bold: true }, 'h:pipes': { color: 'suggestion', bold: true },
  'h:alarms': { color: 'warning', bold: true }, 'h:spend': { color: 'planMode', bold: true }, 'h:overmind': { color: 'planMode', bold: true },
  adjsub: { color: '#f0906a' }, coordsub: { color: '#c4d4ff' }, stratsub: { color: '#f2d98a' },
}
const SPIN_STYLE: Record<string, string> = { adjutant: 'claude', coordinator: 'suggestion', strategist: 'warning', overseer: 'planMode', agent: 'merged' }

const board = atom({ plugin: 'adjutant-board', key: 'board' } as const, null as Board | null)
const agentsAtom = atom({ plugin: 'adjutant-board', key: 'agents' } as const, null as Agents | null)
const pipes = atom({ plugin: 'adjutant-board', key: 'pipes' } as const, [] as PipeGroup[])
const me = atom({ plugin: 'adjutant-board', key: 'me' } as const, '')
const fetchedAt = atom({ plugin: 'adjutant-board', key: 'fetchedAt' } as const, 0)
const frame = atom({ plugin: 'adjutant-board', key: 'frame' } as const, 0)

const text = (v: unknown): string => (typeof v === 'string' ? v : v == null ? '' : String(v))
const clean = (s: string): string => s.replace(/[*`]/g, '').replace(/\s+/g, ' ').trim()
const list = (v: unknown): any[] => (Array.isArray(v) ? v : [])
const num = (v: unknown): number => (Number.isFinite(Number(v)) ? Number(v) : 0)
const pct = (v: unknown): string => `${Math.round((Number(v) || 0) * 100)}%`
const usd = (n: number): string => `$${n.toFixed(n >= 100 ? 0 : 2)}`
const tasks = (n: number): string => `${n} task${n === 1 ? '' : 's'}`
const hhmm = (iso: string): string => (/T\d\d:\d\d/.test(iso) ? iso.slice(11, 16) : '—')
const topicOf = (t: string): string => clean(t.replace(/^\W*(ADJ|LORD|MIND|COORD)\b\W*/i, ''))

// board.json → Board: the few fields the band and pane draw, nothing else kept in state. Every new key is optional:
// absent or malformed gives null / [] / 0, never a throw (a half-deployed renderer must not blank the band).
export const distil = (d: any): Board => {
  const cards = list(d?.cards)
  const s = d?.strategist ?? {}
  const n = s.next ?? {}
  const brief = cards.find(c => c.col === 'autonomous' && c.kind === 'brief')
  const t = d?.tick
  const c = d?.ceiling
  const p = d?.plan
  const fs = d?.framework?.strategist
  const fc = d?.framework?.coordinator
  const rv = d?.review
  return {
    renderedEpoch: num(d?.rendered_epoch),
    lastWake: clean(text(d?.last_wake)),
    now: clean(text(n.now)),
    deck: clean(text(n.deck)),
    week: clean(text(n.week)),
    nextAgeHours: num(n.age_hours),
    priorities: list(s.priorities).map((r: any): Row => ({
      n: text(r['#']), slot: text(r.slot), what: clean(text(r.what)), next: clean(text(r['next (who)'])),
    })),
    asksOpen: num(d?.asks_open),
    open: cards.filter(x => x.col === 'open').length,
    openIds: cards.filter(x => ['running', 'open', 'waiting'].includes(x.col)).map(x => text(x.id)),
    waiting: cards.filter(x => x.col === 'waiting').map(x => clean(text(x.title))),
    watching: cards.filter(x => x.col === 'watching').length,
    acts: cards.filter(x => x.col === 'autonomous' && x.kind === 'act').map(x => clean(text(x.status))),
    brief: brief ? clean(text(brief.excerpt)).slice(0, 600) : '',
    tick: t ? `${text(t.finished).slice(5, 16).replace('T', ' ')} ${text(t.mode)} ${text(t.subtype)}`.trim() : 'none',
    ceiling: c ? `$${num(c.usd_used).toFixed(2)}/$${text(c.usd_ceiling)}${c.spent ? ' SPENT' : ''}` : '',
    plan: p ? `5h ${pct(p.five_hour)} · 7d ${pct(p.seven_day)}` : '',
    arcAlarms: list(s.arc).filter((a: any) => a.alarms && a.alarms !== '—').map((a: any) => `${text(a.spec)} ${text(a.alarms)}`),
    threads: list(s.threads).filter((x: any) => text(x.tag) === 'the owner').map((x: any) => ({
      thread: clean(text(x.thread)), on: clean(text(x['waiting on'])), since: text(x.since),
    })),
    errors: list(d?.errors).length,
    strategist: fs && typeof fs === 'object'
      ? { mode: clean(text(fs.mode)), ok: fs.rc === 0, rc: typeof fs.rc === 'number' ? fs.rc : null, lastRun: text(fs.last_run) }
      : null,
    coordinator: fc && typeof fc === 'object' ? { pending: num(fc.pending), asks: num(fc.asks), lastEpoch: num(fc.last_epoch) } : null,
    recentDenies: num(d?.alarms?.recent_denies),
    review: rv && typeof rv === 'object'
      ? {
          lastMarker: text(rv.last_marker),
          debriefsSince: num(rv.debriefs_since),
          drift: {
            hookAsk: num(rv.drift_since?.['hook-ask']), hookBlock: num(rv.drift_since?.['hook-block']),
            classifierDeny: num(rv.drift_since?.['classifier-deny']), waived: num(rv.drift_since?.waived),
          },
          gates: clean(text(rv.gates)),
          golden: rv.golden && typeof rv.golden === 'object' ? { caught: num(rv.golden.caught), total: num(rv.golden.total), ts: text(rv.golden.ts) } : null,
        } satisfies Review
      : null,
    topics: list(d?.topics).filter((x: any) => x && typeof x === 'object').map((x: any): Topic => ({
      color: text(x.color ?? x.colour), topic: clean(text(x.topic)), ids: list(x.ids).map(text),
    })),
  }
}

// agents.json → Agents. A running subagent is "working" (spinner), "quiet" when its parent row has been idle QUIET_MIN
// minutes, and a recent error outcome of the same parent (finished ≤ QUIET_MIN ago) is "blocked" (✖).
export const distilAgents = (d: any): Agents | null => {
  if (!d || typeof d !== 'object' || !Array.isArray(d.working)) return null
  const epoch = num(d.generated_epoch)
  const errs = list(d.subagents).filter((x: any) => x?.outcome === 'error')
  const t = d.today?.by_role ?? {}
  const u = (k: string): number => num(t[k]?.usd)
  return {
    epoch,
    who: list(d.working).map((w: any): Who => {
      const idleMin = num(w.idle_min)
      const subs: Sub[] = list(w.subagents).map((s: any): Sub => ({
        type: clean(text(s.type)), label: clean(text(s.label)), min: num(s.running_min),
        state: idleMin >= QUIET_MIN ? 'quiet' : 'working',
      }))
      for (const e of errs) {
        const fin = Date.parse(text(e.finished))
        if (text(e.parent_id) === text(w.id) && Number.isFinite(fin) && epoch * 1000 - fin <= QUIET_MIN * 60_000)
          subs.push({ type: clean(text(e.type)), label: clean(text(e.label)), min: 0, state: 'blocked' })
      }
      return {
        id: text(w.id).slice(0, 8), title: clean(text(w.title)), role: text(w.role), model: text(w.model), busy: w.state === 'busy',
        idleMin, ageMin: num(w.age_min), usd: num(w.usd), ctx: num(w.context), initiative: clean(text(w.initiative)), subs,
      }
    }),
    recent: list(d.subagents).slice(0, 12).map((x: any): Done => ({
      parent: clean(text(x.parent)), type: clean(text(x.type)), label: clean(text(x.label)), outcome: text(x.outcome),
      usd: num(x.usd), finished: text(x.finished),
    })),
    usd: { attended: u('attended'), subagents: u('subagents'), coordinator: u('coordinator'), strategist: u('strategist'), total: num(d.today?.total?.usd) },
  }
}

// pipelines.json → groups of items, each a sub-heading with text-bar rows (`rows` stays the flat list of every row)
const pipeRow = (r: any): PipeRow => ({ text: clean(text(r.text)), pct: num(r.pct), tone: text(r.tone), bare: r?.pct == null })
export const distilPipes = (d: any): PipeGroup[] =>
  list(d?.groups).map((g: any): PipeGroup => {
    const items = list(g.items).filter((i: any) => i && typeof i === 'object').map((i: any): PipeItem => ({
      kind: text(i.kind), title: clean(text(i.title)), error: i.status === 'unavailable' ? clean(text(i.error)) || 'unavailable' : '', rows: list(i.rows).map(pipeRow),
    }))
    return { title: clean(text(g.title)), items, rows: items.flatMap(i => i.rows) }
  }).filter(g => g.rows.length || g.items.some(i => i.error))

const age = (ms: number): string => {
  const m = Math.max(0, Math.round(ms / 60_000))
  if (m < 60) return `${m}m`
  const h = Math.floor(m / 60)
  if (h < 48) return `${h}h${String(m % 60).padStart(2, '0')}m`
  return `${Math.floor(h / 24)}d`
}
const bar = (p: number): string => {
  const n = Math.max(0, Math.min(5, Math.round(p / 20)))
  return '▇'.repeat(n) + '▁'.repeat(5 - n)
}

// alarm rows: [style, text]; the kit's ✖ blocking / ▲ warning convention
export const alarms = (b: Board, now: number): Array<['block' | 'warn', string]> => {
  const out: Array<['block' | 'warn', string]> = []
  const renderedAge = now - b.renderedEpoch * 1000
  if (b.renderedEpoch && renderedAge > STALE_MS) out.push(['block', `✖ board stale ${age(renderedAge)} — the render timer on node1 is not running`])
  if (b.errors) out.push(['warn', `▲ board could not parse ${b.errors} row(s) of overlord.md`])
  if (b.open > WIP_INITIATIVES || b.asksOpen > WIP_ASKS) out.push(['warn', `▲ WIP ${b.open}/${WIP_INITIATIVES} initiatives · ${b.asksOpen}/${WIP_ASKS} asks`])
  if (b.arcAlarms.length) out.push(['warn', `▲ arc · ${b.arcAlarms.join(' · ')}`])
  if (b.nextAgeHours > 36) out.push(['warn', `▲ next.md is ${Math.round(b.nextAgeHours)} h old`])
  if (b.recentDenies) out.push(['warn', `▲ ${b.recentDenies} guard deny(s) on attended sessions in the last 15 min — see drift.log`])
  return out
}

// ---- composition: a Line is [style, text][] plus the uncut text (set when the row was cut to the width) ----
export type Seg = [string, string]
export type Line = { segs: Seg[]; full?: string; center?: boolean; spin?: boolean; link?: string }
const BOARD_PAGE = 'https://board.infra.example'
const L = (...segs: Seg[]): Line => ({ segs })

export type Role = 'adjutant' | 'overmind' | 'other' | 'unknown'
export const roleOf = (who: Who[], sid: string): { role: Role; row?: Who } => {
  const row = sid ? who.find(w => w.id === sid.slice(0, 8)) : undefined
  if (!row) return { role: 'unknown' }
  const r = /^\W*(ADJ|LORD|MIND)\b/i.exec(row.title)?.[1]?.toUpperCase() ?? row.role
  return { role: r === 'ADJ' || r === 'LORD' ? 'adjutant' : r === 'MIND' ? 'overmind' : 'other', row }
}

const isCoord = (w: Who): boolean => /^\W*COORD\b/i.test(w.title) // the live coordinator tab (80-coordinator-live, M1) titles itself `* COORD`
const wrongModel = (model: string, want: RegExp): boolean => model !== '' && model !== '?' && !want.test(model)

const subLines = (rows: Who[], pre: string): Line[] => {
  const subs = rows.flatMap(w => w.subs)
  if (!subs.length) return []
  const segs: Seg[] = [['dim', pre]]
  subs.slice(0, 4).forEach((s, i) => {
    if (i) segs.push(['dim', ' · '])
    if (s.state === 'blocked') segs.push(['blocked', `✖ blocked: ${s.type} ${s.label}`])
    else if (s.state === 'quiet') segs.push(['quiet', `◌ ${s.type} ${s.label} quiet ${s.min}m`])
    else segs.push(['agent', '⠿ '], ['agent', `${s.type} `], ['plain', `${s.label} ${s.min}m`])
  })
  if (subs.length > 4) segs.push(['dim', ` · +${subs.length - 4}`])
  return [{ segs }]
}

const stratLines = (b: Board, who: Who[], frameGlyph: string): Line[] => {
  const s = b.strategist
  const live = who.find(w => w.role === 'STRATEGIST' && w.busy)
  const head: Seg[] = [['strategist', (live ? frameGlyph + ' ' : '  ') + 'strategist']]
  if (s) {
    head.push(['dim', ' · '], ['plain', s.mode || '?'], ['plain', ' '])
    head.push(s.rc === 0 ? ['ok', 'ok'] : ['bad', `✖ rc ${s.rc ?? '?'}`])
    head.push(['dim', ` · ${hhmm(s.lastRun)}`])
  } else head.push(['dim', ' · no run recorded'])
  if (b.nextAgeHours > 4) head.push(['warn', `  next.md ${Math.round(b.nextAgeHours)}h old`])
  const out: Line[] = [{ segs: head, spin: !!live }]
  if (b.deck || b.week) out.push(L(['stratsub', '    on deck: '], ['plain', b.deck || '—'], ['stratsub', '  week: '], ['plain', b.week || '—']))
  return out
}

const coordLines = (b: Board, who: Who[], glyph: string, now: number): { lines: Line[]; warn: Line[] } => {
  const live = who.find(isCoord)
  const headless = who.find(w => w.role === 'COORDINATOR' && w.busy)
  const warn: Line[] = []
  if (live) {
    const sp = live.busy
    if (wrongModel(live.model, /sonnet/i)) warn.push({ segs: [['warn', `▲ the Coordinator is on ${live.model} — it is meant to be Sonnet`]], center: true })
    return {
      lines: [
        { segs: [['coordinator', (sp ? glyph : ' ') + ' coordinator'], ['dim', ' · '], ['plain', topicOf(live.title) || '—'], ['dim', ` · ${tasks(live.subs.length)} · `],
          ['plain', `${Math.round(live.ctx / 1000)}K`], ['dim', ` · ${age(live.ageMin * 60_000)}`]], spin: sp },
        ...subLines([live], '    '),
      ],
      warn,
    }
  }
  // TODO(80-coordinator-live, M1): once the coordinator has a role folder and the adjutant opens it, a missing `* COORD`
  // row becomes a warn row here ("Coordinator not open — the adjutant opens it"). Until then it is headless by design:
  // coordinate-* runs, so no block row.
  const c = b.coordinator
  const last = c && c.lastEpoch ? hhmm(new Date(c.lastEpoch * 1000).toISOString().slice(0, 19)) : '—'
  void now
  return {
    lines: [{ segs: [['coordinator', (headless ? glyph : ' ') + ' coordinator'], ['dim', ` · headless · ${c ? c.pending : 0} awaiting a view · last ${last}`]], spin: !!headless }],
    warn,
  }
}

// board.json `topics` (80-work-alignment M3) not yet published => no squares. A topic square is a coloured ■ before the row.
const topicSeg = (topics: Map<string, string>, hay: string): Seg[] => {
  for (const [id, color] of topics) if (hay.includes(id)) return [[`topic:${color}`, '■ ']]
  return []
}
const threeLines = (b: Board, topics: Map<string, string>): Line[] =>
  b.priorities.slice(0, 3).map(r => ({
    segs: [['dim', `${r.n} `], [`slot:${r.slot}`, r.slot], ['dim', ' · '], ...topicSeg(topics, `${r.what} ${r.next}`), ['plain', r.what]],
  }))

// ---- blocks: a heading row, then one item per line; the band collapses each block to its heading + the most important lines ----
export type Block = { head: Line; lines: Line[] }
const rule = (title: string, style: string, width: number): Line => ({
  segs: [['dim', '── '], [style, title], ['dim', ` ${'─'.repeat(Math.max(2, Math.min(width, 72) - title.length - 4))}`]],
})
const KIND_LABEL: Record<string, string> = { downloads: 'Downloads', convert: 'Conversion', library: 'Library', scan: 'Scan', jobs: 'Jobs' }
const KIND_ORDER = ['convert', 'downloads', 'scan', 'library']          // band importance: conversion beats downloads at 100%
const idleRow = (r: PipeRow): boolean => /^(scan: idle|no )/.test(r.text)
const rowSegs = (r: PipeRow, lead: string): Seg[] => [['dim', lead], ...(r.bare ? [] : [[r.tone === 'warn' ? 'warn' : r.tone === 'ok' ? 'ok' : 'dim', `${bar(r.pct)} ${String(Math.round(r.pct)).padStart(3)}% `] as Seg]), ['plain', r.text]]

const pipeBlocks = (g: PipeGroup[], width: number): Block[] =>
  g.map(grp => {
    const lines: Line[] = []
    for (const kind of KIND_ORDER) {
      for (const it of grp.items.filter(x => x.kind === kind)) {
        const lead = `  ${(KIND_LABEL[kind] ?? kind).padEnd(11)}`
        if (it.error) { lines.push({ segs: [['dim', lead], ['warn', `▲ ${it.title || kind} unavailable (${it.error})`]] }); continue }
        // a row is worth a band line while it is moving or wrong; 100% ok rows and idle placeholders stay in /board
        const live = it.rows.filter(r => !idleRow(r) && (r.bare || r.pct < 100 || r.tone === 'warn') && !(kind === 'library' && r.tone === 'ok'))
        live.forEach((r, k) => lines.push({ segs: rowSegs(r, k ? ' '.repeat(lead.length) : lead) }))
      }
    }
    if (!lines.length) lines.push({ segs: [['dim', `  nothing in flight · ${grp.rows.length} row(s) on /board`]] })
    return { head: rule(`Pipelines · ${grp.title}`, 'h:pipes', width), lines }
  })

// blocks → band lines within `budget` rows: whole if they fit, else every block keeps its heading + the first N lines (largest N that fits)
export const flatten = (blocks: Block[], budget: number): Line[] => {
  const size = (n: number): number => blocks.reduce((s, b) => s + 1 + Math.min(b.lines.length, n), 0)
  let n = Math.max(...blocks.map(b => b.lines.length), 0)
  while (n > 1 && size(n) > budget) n--
  return blocks.flatMap(b => [b.head, ...b.lines.slice(0, n)])
}

const cut = (line: Line, width: number): Line => {
  const plain = line.segs.map(s => s[1]).join('')
  if (plain.length <= width) return line
  const segs: Seg[] = []
  let left = Math.max(1, width - 1)
  for (const [st, t] of line.segs) {
    if (left <= 0) break
    segs.push([st, t.slice(0, left)])
    left -= t.length
  }
  segs.push(['dim', '…'])
  return { ...line, segs, full: line.full ?? plain }
}

export type Inputs = { rows?: number; b: Board; a: Agents | null; p: PipeGroup[]; sid: string; now: number; ctxK: number | null; sinceMs: number; fr: number; width: number }

// the whole band as lines, in the earlier mod's order: role rows, your three, pipelines, then centred alerts, then the foot
export const compose = (i: Inputs): { body: Line[]; alerts: Line[]; foot: Line } => {
  const { b, a, p, sid, now, ctxK } = i
  const g = FRAMES[i.fr % FRAMES.length] as string
  const who = a?.who ?? []
  const { role, row } = roleOf(who, sid)
  const topics = new Map<string, string>()
  for (const t of b.topics) for (const id of t.ids) topics.set(id, t.color)
  const body: Line[] = []
  let three: Line[] = []
  let pblocks: Block[] = []
  let head: [string, string] | null = null
  const w0 = Math.max(30, i.width)
  const alerts: Line[] = alarms(b, now).map(([st, t]) => ({ segs: [[st, t]] as Seg[], center: true }))
  const ctx = ctxK == null ? 'ctx ?' : `ctx ${ctxK}K/${ROTATE_K}K`
  const ctxSeg: Seg = [ctxK != null && ctxK >= ROTATE_K ? 'warn' : 'dim', ctx]
  const today = a ? `today ≈${usd(a.usd.attended)}` : ''
  // agents.json unreachable (a == null): the role is unknowable, so degrade to the adjutant board without its own row rather than blank the band
  if ((role === 'adjutant' && row) || !a) {
    const r0: Who = row ?? { id: '', title: '', role: '', model: '', busy: false, idleMin: 0, ageMin: 0, usd: 0, ctx: 0, initiative: '', subs: [] }
    const link = r0.initiative && b.openIds.includes(r0.initiative)
    body.push({
      segs: [['adjutant', (r0.busy ? g : ' ') + ' ADJUTANT'], ['dim', ' · '], ['plain', topicOf(r0.title) || '—'], ['dim', ` · ${tasks(r0.subs.length)} · `], ctxSeg,
        ['dim', ` · ${age(i.sinceMs)}${today ? ' · ' + today : ''}`], ...(link ? [['dim', ` · #${r0.initiative}`] as Seg] : [])],
      spin: r0.busy, link: link ? `${BOARD_PAGE}/#card-${r0.initiative.replace(/[^A-Za-z0-9_-]/g, '_')}` : undefined,
    })
    body.push(L(['adjsub', '    now · '], ['plain', b.now || '—']))
    if (wrongModel(r0.model, /opus|fable/i)) alerts.push({ segs: [['warn', `▲ the Adjutant is on ${r0.model} — meant for Opus or Fable`]], center: true })
    body.push(...subLines([r0], '    '))
    const co = coordLines(b, who, g, now)
    body.push(...co.lines)
    alerts.push(...co.warn)
    body.push(...stratLines(b, who, g))
    head = ['Agents', 'h:agents']
    three = threeLines(b, topics)
    pblocks = pipeBlocks(p, w0)
  } else if (role === 'overmind' && row) {
    head = ['Overmind', 'h:overmind']
    const state = (rows: Who[]): string => (rows.some(w => w.busy) ? 'busy' : rows.length ? 'idle' : '—')
    const adj = who.filter(w => /^\W*(ADJ|LORD)\b/i.test(w.title) || w.role === 'ADJ')
    const crd = who.filter(w => isCoord(w) || w.role === 'COORDINATOR')
    const str = who.filter(w => w.role === 'STRATEGIST')
    const r = b.review
    body.push(L(['overseer', (row.busy ? g : ' ') + ' OVERMIND'], ['dim', ' · '], ['plain', topicOf(row.title) || '—'], ['dim', ' · '], ctxSeg, ['dim', ` · ${age(i.sinceMs)}${today ? ' · ' + today : ''}`]))
    body.push(L(['dim', '    '], ['adjutant', 'adjutant '], ['plain', `${state(adj)} ${usd(adj.reduce((s, w) => s + w.usd, 0))}`], ['dim', ' · '],
      ['coordinator', 'coordinator '], ['plain', `${state(crd)} ${usd(a?.usd.coordinator ?? 0)}`], ['dim', ' · '],
      ['strategist', 'strategist '], ['plain', `${state(str)} ${usd(a?.usd.strategist ?? 0)}`]))
    body.push(L(['dim', '    '], ['plain', `gates ${r?.gates || '—'}`], ['dim', ' · '],
      ['plain', r?.golden ? `golden ${r.golden.caught}/${r.golden.total} at ${hhmm(r.golden.ts)}` : 'golden —']))
    body.push(L(['dim', '    review: '], ['plain', `last ${r?.lastMarker || '—'} · debriefs since ${r?.debriefsSince ?? 0}`],
      ['dim', ' · drift since: '], ['plain', r ? `hook-ask ${r.drift.hookAsk} · hook-block ${r.drift.hookBlock} · classifier-deny ${r.drift.classifierDeny} · waived ${r.drift.waived}` : '—']))
    // "another MIND session live": a second MIND row that is not stale (idle under two hours)
    if (who.some(w => w.id !== row.id && /^\W*MIND\b/i.test(w.title) && w.idleMin < 120)) alerts.push({ segs: [['warn', '▲ another MIND session is live — two overminds editing agents/** will collide']], center: true })
  } else {
    body.push(L(['dim', role === 'other' && row ? `adjutant board · this is a ${row.role.toLowerCase()} session — the board is drawn in ADJ and MIND sessions` : 'adjutant board · this session is not in the agents list yet']))
  }
  const foot = L(['dim', `tick · ${b.tick} · ran ${b.acts.length} · asks ${b.asksOpen} · open ${b.open} · ${b.ceiling} · ${b.plan}${a ? ` · subagents ${usd(a.usd.subagents)} · all ${usd(a.usd.total)}` : ''} `])
  const w = Math.max(30, i.width)
  if (alerts.length) alerts.unshift({ segs: [['h:alarms', 'Alarms']], center: true })
  const blocks: Block[] = []
  if (head) blocks.push({ head: rule(head[0], head[1], w), lines: body })
  if (three.length) blocks.push({ head: rule('Your three', 'h:three', w), lines: three })
  blocks.push(...pblocks)
  const lines = head ? flatten(blocks, (i.rows ?? 99) - 1 - alerts.length) : body
  return { body: lines.map(l => cut(l, w)), alerts, foot: cut(foot, w - 8) }
}

let tick: { cancel: () => void } | undefined
let fast: { cancel: () => void } | undefined
let spin: { cancel: () => void } | undefined
let poll: (() => Promise<void>) | undefined
let pollFast: (() => Promise<void>) | undefined
let url = BOARD_URL

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    url = (await $.env.get('ADJUTANT_BOARD_URL')) || BOARD_URL
    const sibling = (f: string): string => url.replace(/[^/]*$/, f)
    const sid = await $.session.id().catch(() => '')
    await update($, me, () => text(sid).slice(0, 8))
    const get = async (u: string): Promise<any> => {
      const r = await $.http.fetch(u).catch(() => null)
      try { return r && r.ok ? JSON.parse(r.text) : null } catch { return null }
    }
    poll = async () => {
      const d = await get(url)
      const got = d ? distil(d) : null
      const now = await $.clock.now()
      await update($, board, prev => (JSON.stringify(prev) === JSON.stringify(got) ? prev : got))
      await update($, fetchedAt, () => now)
    }
    pollFast = async () => {
      const [ag, pl] = await Promise.all([get(sibling('agents.json')), get(sibling('pipelines.json'))])
      const a = distilAgents(ag)
      const g = distilPipes(pl)
      await update($, agentsAtom, prev => (JSON.stringify(prev) === JSON.stringify(a) ? prev : a))
      await update($, pipes, prev => (JSON.stringify(prev) === JSON.stringify(g) ? prev : g))
    }
    await $.command.register({ name: 'board', description: 'Open the adjutant board pane (board.infra.example, live)' }).catch(() => null)
    tick?.cancel(); fast?.cancel(); spin?.cancel()
    await Promise.all([poll(), pollFast()])
    tick = $.clock.every(POLL_MS, () => { void poll?.() })
    fast = $.clock.every(FAST_MS, () => { void pollFast?.() })
    // the spinner turns only while some row is working, so an idle board costs no redraws
    spin = $.clock.every(SPIN_MS, async () => {
      const a = await read($, agentsAtom)
      if (a?.who.some(w => w.busy)) await update($, frame, f => (f + 1) % FRAMES.length)
    })
    return next(e)
  })

  on('command.run', { command: 'board' }, async $ => {
    void poll?.(); void pollFast?.()
    const opened = await $.ui.open({ id: PANE, title: 'Adjutant' })
    return { text: opened.isPlaced ? 'Adjutant board pane opened.' : `Adjutant board pane is open but not drawn: ${opened.reason}` }
  })

  // a turn may have changed state the next render will pick up; refetch once the turn ends if the last fetch is old
  on('turn.complete', async ($, e, next) => {
    const now = await $.clock.now()
    if (now - (await read($, fetchedAt)) > 20_000) { void poll?.(); void pollFast?.() }
    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const b = await read($, board)
    if (!b || e.props.hasSurvey) return next(e)
    const now = await $.clock.now()
    const u = await $.session.usage().catch(() => null)
    const ctxK = u?.context.tokens != null ? Math.round(u.context.tokens / 1000) : null
    const w = Math.max(30, e.props.bodyColumns)
    const { body, alerts, foot } = compose({
      b, a: await read($, agentsAtom), p: await read($, pipes), sid: await read($, me), now, ctxK,
      sinceMs: u ? now - u.startedAt : 0, fr: await read($, frame), width: w, rows: e.props.maxRows,
    })
    if (!body.length && !alerts.length) return next(e)
    const { Box, Text, Link, Button } = $.ui.resolve(e)
    const open = () => { void $.ui.open({ id: PANE, title: 'Adjutant' }) }
    const f = FRAMES[(await read($, frame)) % FRAMES.length] as string
    const rows = Math.max(1, e.props.maxRows - 1 - alerts.length)
    const total = Math.min(body.length, rows) + alerts.length + 1
    // Hover (earlier kit, 2026-10-09): a row cut to the width keeps its uncut text; the row becomes a keyed Box whose hidden
    // absolute card shows that text while the pointer is on the row — no hook runs, nothing redraws. Rows in the top half
    // grow the card down, the rest up.
    const draw = (base: number) => (l: Line, i: number) => {
      const row = (
        <Text key={String(i)} wrap="truncate">
          {l.segs.map(([st, t], j) => {
            const style = STYLE[st] ?? (st.startsWith('slot:') ? { color: SLOT_COLOR[st.slice(5)] } : st.startsWith('topic:') && /^(#[0-9a-f]{6}|[a-zA-Z]+)$/.test(st.slice(6)) ? { color: st.slice(6) } : {})
            const isSpin = l.spin && j === 0 && SPIN_STYLE[st]
            const shown = isSpin ? t.replace(/^\S/, f) : t
            return j === 0 && l.link
              ? <Text key={String(j)} {...style}><Link href={l.link}>{shown}</Link></Text>
              : <Text key={String(j)} {...style}>{shown}</Text>
          })}
        </Text>
      )
      if (!l.full) return row
      const down = base + i < total / 2
      return (
        <Box key={`r${i}`} flexDirection="row">
          {row}
          <Box position="absolute" display="none" hover={{ display: 'flex' }} backgroundColor="subtle" paddingX={1}
            width={Math.min(l.full.length + 2, w)} {...(down ? { top: 0 } : { bottom: 0 })} left={0}>
            <Text wrap="wrap">{l.full}</Text>
          </Box>
        </Box>
      )
    }
    return (
      <Box flexDirection="column">
        <Box flexDirection="column">{body.slice(0, rows).map(draw(0))}</Box>
        {alerts.length ? <Box flexDirection="column" alignItems="center">{alerts.map(draw(total))}</Box> : null}
        <Box flexDirection="row">
          <Text wrap="truncate" dimColor>{foot.segs.map(s => s[1]).join('')}</Text>
          <Button key="board" label="board" plain onPress={open} />
        </Box>
      </Box>
    )
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Link } = $.ui.resolve(e)
    const b = await read($, board)
    const a = await read($, agentsAtom)
    const now = await $.clock.now()
    if (!b) {
      return (
        <Box paddingX={1}>
          <Text dimColor>The board is not reachable from here ({url}) — LAN or WireGuard only.</Text>
        </Box>
      )
    }
    const H = (t: string, st = 'h:agents') => (
      <Box marginTop={1}>
        <Text dimColor>── </Text><Text {...(STYLE[st] ?? {})}>{t}</Text>
      </Box>
    )
    const groups = await read($, pipes)
    const warn = alarms(b, now)
    return (
      <Box flexDirection="column" paddingX={1}>
        <Text wrap="wrap">
          <Text color="claude" bold>ADJUTANT</Text>
          <Text dimColor> · rendered {age(now - b.renderedEpoch * 1000)} ago · </Text>
          <Link href={BOARD_PAGE}>{BOARD_PAGE}</Link>
        </Text>
        <Text wrap="wrap"><Text dimColor>now · </Text>{b.now || '—'}</Text>
        <Text wrap="wrap"><Text dimColor>on deck · </Text>{b.deck || '—'}</Text>
        <Text wrap="wrap"><Text dimColor>week · </Text>{b.week || '—'}</Text>
        <Text wrap="wrap" dimColor>last wake · {b.lastWake || '—'}</Text>
        {H('Your three, then the rest · by slot', 'h:three')}
        {b.priorities.map((r, i) => (
          <Box key={`p${i}`} flexDirection="column">
            <Text wrap="wrap">
              <Text dimColor>{r.n} </Text><Text color={SLOT_COLOR[r.slot]}>{r.slot}</Text><Text dimColor> · </Text>{r.what}
            </Text>
            <Text wrap="wrap" dimColor>    {r.next}</Text>
          </Box>
        ))}
        {H(`Waiting on you (${b.threads.length})`)}
        {b.threads.length === 0 && <Text dimColor>nothing</Text>}
        {b.threads.map((t, i) => (
          <Box key={`t${i}`}>
            <Text wrap="wrap">{t.thread}<Text dimColor> · {t.on} · since {t.since}</Text></Text>
          </Box>
        ))}
        {H(`Ask the owner · ${b.asksOpen} open of ${b.waiting.length}`)}
        {b.waiting.map((w, i) => (
          <Box key={`a${i}`}>
            <Text wrap="wrap">{w}</Text>
          </Box>
        ))}
        {groups.map((g, gi) => (
          <Box key={`pg${gi}`} flexDirection="column">
            {H(`Pipelines · ${g.title}`, 'h:pipes')}
            {g.items.map((it, ii) => (
              <Box key={`pi${ii}`} flexDirection="column">
                <Text bold>{KIND_LABEL[it.kind] ?? it.kind}<Text dimColor bold={false}> · {it.title}</Text></Text>
                {it.error ? <Text color="warning">  ▲ unavailable ({it.error})</Text> : null}
                {it.rows.map((r, ri) => (
                  <Text key={`pr${ri}`} wrap="wrap">
                    {'  '}
                    {r.bare ? null : <Text color={r.tone === 'warn' ? 'warning' : r.tone === 'ok' ? 'success' : undefined} dimColor={r.tone === 'k'}>{bar(r.pct)} {String(Math.round(r.pct)).padStart(3)}% </Text>}
                    <Text dimColor={r.bare && r.tone === 'k'}>{r.text}</Text>
                  </Text>
                ))}
              </Box>
            ))}
          </Box>
        ))}
        {H(`Alarms (${warn.length})`, 'h:alarms')}
        {warn.length === 0 && <Text color="success">none</Text>}
        {warn.map(([c, t], i) => (
          <Box key={`w${i}`}>
            <Text wrap="wrap" {...(STYLE[c] ?? {})}>{t}</Text>
          </Box>
        ))}
        {H(`Agents (24 h) · ${a ? a.who.filter(w => w.busy).length : 0} working`)}
        {(!a || a.recent.length === 0) && <Text dimColor>no subagents in the last 24 h</Text>}
        {a?.recent.map((s, i) => (
          <Box key={`g${i}`}>
            <Text wrap="wrap">
              <Text color={s.outcome === 'error' ? 'error' : s.outcome === 'running' ? 'merged' : undefined} dimColor={s.outcome === 'done'}>{s.outcome === 'error' ? '✖' : s.outcome === 'running' ? '⠿' : '·'} {s.type}</Text>
              <Text> {s.label}</Text><Text dimColor> · {s.parent} · {usd(s.usd)} · {hhmm(s.finished)}</Text>
            </Text>
          </Box>
        ))}
        {H(`Autonomous · last 24 h (${b.acts.length}) · watching ${b.watching}`)}
        {b.acts.length === 0 && <Text dimColor>nothing ran</Text>}
        {b.acts.map((x, i) => (
          <Box key={`x${i}`}>
            <Text wrap="wrap">· {x}</Text>
          </Box>
        ))}
        {H('Morning brief')}
        <Text wrap="wrap" dimColor>{b.brief || 'no brief on the board'}</Text>
        {H('Spend', 'h:spend')}
        <Text wrap="wrap"><Text dimColor>tick · </Text>{b.tick}<Text dimColor> · ceiling · </Text>{b.ceiling || '—'}<Text dimColor> · plan · </Text>{b.plan || '—'}{a ? <Text dimColor> · subagents {usd(a.usd.subagents)} · all {usd(a.usd.total)}</Text> : null}</Text>
      </Box>
    )
  })
}
