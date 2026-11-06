import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { Agents, Board, Done, PipeGroup, PipeItem, PipeRow, Review, Row, Sub, Topic, Who } from '../types'

// The adjutant board above the prompt, plus a /board pane (spec 80, ROUTING §10; 80-adjutant-mod) — the home counterpart
// of an earlier kit's activity board. Same shape: it draws per role (the Adjutant board in an ADJ / LORD session, the
// Overmind board in a MIND session, one dim line elsewhere). The Adjutant board (80-review13, 0.3.0): your three first
// (the `next (who)` column), then the Adjutant, Coordinator and Strategist lines — always drawn, never cut by the row budget —
// then alarms (centred, no heading; one line `▲ N alarms: …` under 12 rows) and a foot carrying the WIP limits. Pipelines are on /board; the band shows a pipeline
// row only when one is in a warn / failed state. Unlike the earlier kit there is ONE data path
// on every host, all of it files agents/bin/board renders on node1 (docs/work-board.md): board.json every 60 s,
// agents.json and pipelines.json every 30 s, fetched over the LAN by the engine ($.http.fetch — the mod has no network of
// its own). All parsing of the state files lives in that script and its tests; this mod only distils the JSON into plain
// data, composes rows (`compose`, pure, tested on fixtures) and draws them. Drawn in the terminal, Desktop and VS Code
// surfaces and — observed on the owner's phone 2026-10-28, this Claude Code version — in Remote Control sessions too (the /band
// page stays as a fallback). It reads and writes nothing else. Away from the LAN the fetches fail and the band is one dim line, "board unreachable (VPN?)".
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
const own = (o: object, k: string): boolean => Object.prototype.hasOwnProperty.call(o, k) // never an inherited key (`__proto__`, `constructor`)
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
// a seg's style token → Text props; only OWN keys count, so a slot or style word that is an inherited name draws plain
export const styleOf = (st: string): { color?: string; dimColor?: boolean; bold?: boolean } => {
  if (own(STYLE, st)) return STYLE[st] ?? {}
  if (st.startsWith('slot:')) return own(SLOT_COLOR, st.slice(5)) ? { color: SLOT_COLOR[st.slice(5)] as string } : {}
  if (st.startsWith('topic:') && /^(#[0-9a-f]{6}|[a-zA-Z]+)$/.test(st.slice(6))) return { color: st.slice(6) }
  return {}
}

const board = atom({ plugin: 'adjutant-board', key: 'board' } as const, null as Board | null)
const agentsAtom = atom({ plugin: 'adjutant-board', key: 'agents' } as const, null as Agents | null)
const pipes = atom({ plugin: 'adjutant-board', key: 'pipes' } as const, [] as PipeGroup[])
const me = atom({ plugin: 'adjutant-board', key: 'me' } as const, '')
const polled = atom({ plugin: 'adjutant-board', key: 'polled' } as const, false) // a board fetch has run (answered or not)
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
const topicOf = (t: string): string => clean(t.replace(/^\W*(ADJ|LORD|MIND|COORD(?:INATOR)?|STRAT(?:EGIST)?)\b\W*/i, ''))

// The ceiling cell: board.json `ceiling_binding` (live when the live seats run, else unattended; the older `ceiling` if the renderer is behind).
const ceilingCell = (d: any): { text: string; spent: boolean } | null => {
  const bd = d?.ceiling_binding && typeof d.ceiling_binding === 'object' ? d.ceiling_binding : d?.ceiling
  if (!bd || typeof bd !== 'object') return null
  const held = num(d?.held_handoffs)
  const spent = !!bd.spent
  return { spent, text: `${bd.which === 'live' ? 'live ' : ''}$${num(bd.usd_used).toFixed(2)}/$${text(bd.usd_ceiling)}${spent ? ' SPENT' : ''}${held ? ` · ${held} held` : ''}` }
}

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
  const oa = d?.oldest_ask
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
    ceilingCell: ceilingCell(d),
    oldestAsk: oa && typeof oa === 'object' ? { n: text(oa.n), ageDays: num(oa.age_days), reply: clean(text(oa.reply)) } : null,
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
    staleGuard: list(d?.alarms?.stale_guard).map((x: any) => text(x)).filter(Boolean),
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
      const raw = text(w.title)
      return {
        id: text(w.id).slice(0, 8), title: clean(raw), mark: /^\s*\*/.test(raw) ? '*' : /^\s*✓/.test(raw) ? '✓' : '', role: text(w.role), model: text(w.model), busy: w.state === 'busy',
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
  if (b.ceilingCell?.spent) out.push(['block', `✖ ceiling ${b.ceilingCell.text} — dispatches are held`])
  if (b.errors) out.push(['warn', `▲ board could not parse ${b.errors} row(s) of overlord.md`])
  if (b.arcAlarms.length) out.push(['warn', `▲ arc · ${b.arcAlarms.join(' · ')}`])
  if (b.nextAgeHours > 36) out.push(['warn', `▲ next.md is ${Math.round(b.nextAgeHours)} h old`])
  if (b.staleGuard?.length) out.push(['block', `✖ installed guard differs from the repo (${b.staleGuard.join(', ')}) — agents/bin/install is the owner's hand`])
  if (b.recentDenies) out.push(['warn', `▲ ${b.recentDenies} guard deny(s) on attended sessions in the last 15 min — see drift.log`])
  return out
}

// ---- composition: a Line is [style, text][] plus the uncut text (set when the row was cut to the width) ----
export type Seg = [string, string]
export type Line = { segs: Seg[]; center?: boolean; spin?: boolean; link?: string }
const BOARD_PAGE = 'https://board.infra.example'
const L = (...segs: Seg[]): Line => ({ segs })

export type Role = 'adjutant' | 'overmind' | 'other' | 'unknown'
export const roleOf = (who: Who[], sid: string): { role: Role; row?: Who } => {
  const row = sid ? who.find(w => w.id === sid.slice(0, 8)) : undefined
  if (!row) return { role: 'unknown' }
  const r = /^\W*(ADJ|LORD|MIND)\b/i.exec(row.title)?.[1]?.toUpperCase() ?? row.role
  return { role: r === 'ADJ' || r === 'LORD' ? 'adjutant' : r === 'MIND' ? 'overmind' : 'other', row }
}

// ---- the roster: which agents.json row stands for the adjutant / coordinator / strategist ----
// agents.json spells the roles STRAT / COORD (the older STRATEGIST / COORDINATOR are accepted too) and its titles carry a
// state mark: `* ` a live tab, `✓ ` a closed one ("finished, do not reopen", ROUTING §9). A closed row never stands for a
// role while a live one exists, and no closed row counts toward a sum or the "another MIND" alarm.
const isAdj = (w: Who): boolean => /^\W*(ADJ|LORD)\b/i.test(w.title) || /^(ADJ|LORD)$/i.test(w.role)
const isCoord = (w: Who): boolean => /^\W*COORD(INATOR)?\b/i.test(w.title) || /^COORD(INATOR)?$/i.test(w.role)
const isStrat = (w: Who): boolean => /^\W*STRAT(EGIST)?\b/i.test(w.title) || /^STRAT(EGIST)?$/i.test(w.role)
const isMind = (w: Who): boolean => /^\W*MIND\b/i.test(w.title) || /^MIND$/i.test(w.role)
const isClosed = (w: Who): boolean => w.mark === '✓'
const wrongModel = (model: string, want: RegExp): boolean => model !== '' && model !== '?' && !want.test(model)

export type RolePick = { row?: Who; state: 'busy' | 'idle' | 'closed' | 'absent' | 'unknown'; label: string }
// busy beats idle, a `* ` title beats an untitled one, then the most recently active; `closed` = only `✓` rows exist (row = the most
// recent of them, for display only), `absent` = no row at all, `unknown` = agents.json could not be read
export const pickRole = (who: Who[] | null, is: (w: Who) => boolean): RolePick => {
  if (!who) return { state: 'unknown', label: '?' }
  const all = who.filter(is)
  const rank = (x: Who, y: Who): number => Number(y.busy) - Number(x.busy) || Number(y.mark === '*') - Number(x.mark === '*') || x.idleMin - y.idleMin
  const row = all.filter(w => !isClosed(w)).sort(rank)[0]
  if (row) return { row, state: row.busy ? 'busy' : 'idle', label: row.busy ? 'busy' : `idle ${age(row.idleMin * 60_000)}` }
  const last = [...all].sort((x, y) => x.idleMin - y.idleMin)[0]
  return last ? { row: last, state: 'closed', label: 'closed' } : { state: 'absent', label: 'absent' }
}
const stateSeg = (p: RolePick): Seg => [p.state === 'busy' ? 'ok' : p.state === 'idle' ? 'plain' : 'dim', p.label]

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

// strategist · <state> · <mode> ok|✖ rc N · last HH:MM · on deck: …   (the run is board.json's framework.strategist, the state the live STRAT row's)
const stratLine = (b: Board, s: RolePick, glyph: string): Line => {
  const st = b.strategist
  const segs: Seg[] = [['strategist', (s.state === 'busy' ? glyph : ' ') + ' strategist'], ['dim', ' · '], stateSeg(s), ['dim', ' · ']]
  if (st) segs.push(['plain', `${st.mode || '?'} `], st.rc === 0 ? ['ok', 'ok'] : ['bad', `✖ rc ${st.rc ?? '?'}`], ['dim', ` · last ${hhmm(st.lastRun)}`])
  else segs.push(['dim', 'no run recorded'])
  segs.push(['dim', ' · '], ['stratsub', 'on deck: '], ['plain', b.deck || '—'])
  if (b.nextAgeHours > 4) segs.push(['warn', ` · next.md ${Math.round(b.nextAgeHours)}h old`])
  return { segs, spin: s.state === 'busy' }
}

// coordinator · <state> · <topic or —> · <N tasks> · <ctx>K · <age>
const coordLine = (c: RolePick, glyph: string): Line => {
  const head: Seg = ['coordinator', (c.state === 'busy' ? glyph : ' ') + ' coordinator']
  if (c.state === 'unknown') return { segs: [head, ['dim', ' · state ? (agents.json unreachable)']] }
  const r = c.row
  if (!r) return { segs: [head, ['dim', ' · '], stateSeg(c), ['dim', ' · open it on the first handoff']] }
  return {
    segs: [head, ['dim', ' · '], stateSeg(c), ['dim', ' · '], ['plain', topicOf(r.title) || '—'], ['dim', ` · ${tasks(r.subs.length)} · `],
      ['plain', `${Math.round(r.ctx / 1000)}K`], ['dim', ` · ${age(r.ageMin * 60_000)}`]],
    spin: c.state === 'busy',
  }
}

// board.json `topics` (80-work-alignment M3) not yet published => no squares. A topic square is a coloured ■ before the row.
const topicSeg = (topics: Map<string, string>, hay: string): Seg[] => {
  for (const [id, color] of topics) if (hay.includes(id)) return [[`topic:${color}`, '■ ']]
  return []
}
// <#> <slot> · <next (who)> — the column that says what to do. A slot word that is not one of
// ours (`__proto__`, `constructor`, anything inherited) draws plain, never as a colour.
const slotStyle = (slot: string): string => (own(SLOT_COLOR, slot) ? `slot:${slot}` : 'plain')
const threeLines = (b: Board, topics: Map<string, string>): Line[] =>
  b.priorities.slice(0, 3).map(r => ({
    segs: [['dim', `${r.n} `], [slotStyle(r.slot), r.slot], ['dim', ' · '], ...topicSeg(topics, `${r.what} ${r.next}`), ['plain', r.next || r.what]],
  }))

const rule = (title: string, style: string, width: number): Line => ({
  segs: [['dim', '── '], [style, title], ['dim', ` ${'─'.repeat(Math.max(2, Math.min(width, 72) - title.length - 4))}`]],
})
const KIND_LABEL: Record<string, string> = { downloads: 'Downloads', convert: 'Conversion', library: 'Library', scan: 'Scan', jobs: 'Jobs' }
const KIND_ORDER = ['convert', 'downloads', 'scan', 'library']          // conversion beats downloads at 100%
const idleRow = (r: PipeRow): boolean => /^(scan: idle|no )/.test(r.text)

// Pipelines live on /board. The band draws one row per group only when something in it is wrong — a warn-toned row or an
// unavailable item — with the count and the most important one (conversion, downloads, scan, library).
const pipeWarn = (g: PipeGroup[]): Line[] =>
  g.flatMap((grp): Line[] => {
    const hits: Array<{ kind: string; text: string }> = []
    for (const kind of KIND_ORDER)
      for (const it of grp.items.filter(x => x.kind === kind)) {
        if (it.error) hits.push({ kind, text: `${it.title || kind} unavailable (${it.error})` })
        else for (const r of it.rows) if (r.tone === 'warn' && !idleRow(r)) hits.push({ kind, text: r.text })
      }
    const first = hits[0]
    if (!first) return []
    return [{ segs: [['warn', '▲ '], ['plain', `${grp.title} · ${hits.length} warn · `], ['dim', `${KIND_LABEL[first.kind] ?? first.kind} `], ['plain', first.text]] }]
  })

// alarm rows → the one-line form for a short band: ▲ N alarm(s): <first words of each>
const ALARM_SHORT: Array<[RegExp, (m: RegExpExecArray) => string]> = [
  [/^✖ board stale (\S+)/, m => `board stale ${m[1]}`],
  [/^▲ board could not parse (\d+)/, m => `${m[1]} parse error(s)`],
  [/^▲ arc · (.*)$/, m => `arc ×${(m[1] ?? '').split(' · ').length}`],
  [/^▲ next\.md is (\d+) h old/, m => `next.md ${m[1]}h old`],
  [/^✖ installed guard differs/, () => 'stale guard install'],
  [/^▲ (\d+) guard deny/, m => `${m[1]} guard deny(s)`],
  [/^▲ the Adjutant is on (\S+)/, m => `Adjutant on ${m[1]}`],
  [/^▲ the Coordinator is on (\S+)/, m => `Coordinator on ${m[1]}`],
  [/^▲ another MIND session is live/, () => 'another MIND live'],
]
export const shortAlarm = (t: string): string => {
  for (const [re, f] of ALARM_SHORT) {
    const m = re.exec(t)
    if (m) return f(m)
  }
  return (t.replace(/^[▲✖]\s*/, '').split(/\s+—\s+/)[0] ?? '').split(/\s+/).filter(x => x !== '·').slice(0, 3).join(' ')
}
type Alarm = ['block' | 'warn', string]
const alarmLine = (rows: Alarm[], width: number): Line => {
  const block = rows.some(r => r[0] === 'block')
  const text = `${block ? '✖' : '▲'} ${rows.length} alarm${rows.length === 1 ? '' : 's'}: ${rows.map(r => shortAlarm(r[1])).join(' · ')}`
  return cut({ segs: [[block ? 'block' : 'warn', text]], center: true }, width)
}

// a band item and its price: p0 is never cut (the three, the three role lines), p1 the separate `now ·` line, p2 running subagents,
// p3 heading rules (all or none), p4 pipeline rows. Over budget, the highest p goes first, last line first; `three` rows go only after every extra.
type Item = { line: Line; p: number; three?: boolean }
const trim = (items: Item[], budget: number): Line[] => {
  let keep = [...items]
  let over = keep.length - budget
  for (const p of [4, 3, 2, 1]) {
    if (p === 3 && over > 0) { const n = keep.length; keep = keep.filter(x => x.p !== 3); over -= n - keep.length; continue } // heading rules: all or none
    for (let k = keep.length - 1; k >= 0 && over > 0; k--) if (keep[k]?.p === p) { keep.splice(k, 1); over-- }
  }
  for (let k = keep.length - 1; k >= 0 && over > 0; k--) if (keep[k]?.three) { keep.splice(k, 1); over-- }
  return keep.map(x => x.line)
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
  return { ...line, segs }
}

export type Inputs = { rows?: number; b: Board; a: Agents | null; p: PipeGroup[]; sid: string; now: number; ctxK: number | null; sinceMs: number; fr: number; width: number }
const TALL = 12 // from this many rows the band draws heading rules, the separate `now ·` line and whole alarm rows

// The whole band as lines. ADJ: your three, the adjutant / coordinator / strategist lines, [pipelines in trouble], then centred alarms,
// then the foot. The three role lines are never cut by the row budget; under TALL rows the headings go, `now ·` folds into the
// ADJUTANT line and the alarms become one line.
export const compose = (i: Inputs): { body: Line[]; alerts: Line[]; foot: Line } => {
  const { b, a, p, sid, now, ctxK } = i
  const g = FRAMES[i.fr % FRAMES.length] as string
  const who = a?.who ?? []
  const roster = a ? who : null
  const { role, row } = roleOf(who, sid)
  const w = Math.max(30, i.width)
  const rows = Number.isFinite(i.rows) ? (i.rows as number) : 99
  const topics = new Map<string, string>()
  for (const t of b.topics) for (const id of t.ids) topics.set(id, t.color)
  const raw: Alarm[] = alarms(b, now)
  const ctx = ctxK == null ? 'ctx ?' : `ctx ${ctxK}K/${ROTATE_K}K`
  const ctxSeg: Seg = [ctxK != null && ctxK >= ROTATE_K ? 'warn' : 'dim', ctx]
  const items: Item[] = []
  const put = (line: Line, pr: number, three?: boolean): void => { items.push({ line, p: pr, ...(three ? { three } : {}) }) }
  // whole alarm rows only when the band is tall AND they leave room for the core lines; otherwise one alarms line
  const plan = (core: number): { whole: boolean; budget: number; tall: boolean } => {
    const whole = rows >= TALL && (raw.length === 0 || rows - 1 - raw.length >= core)
    return { whole, budget: rows - 1 - (raw.length ? (whole ? raw.length : 1) : 0), tall: rows >= TALL }
  }
  let budget = rows - 1
  let whole = false
  // agents.json unreachable (a == null): the role is unknowable, so degrade to the adjutant board without its own row rather than blank the band
  if ((role === 'adjutant' && row) || !a) {
    const r0: Who = row ?? { id: '', title: '', role: '', mark: '', model: '', busy: false, idleMin: 0, ageMin: 0, usd: 0, ctx: 0, initiative: '', subs: [] }
    const coord = pickRole(roster, isCoord)
    const strat = pickRole(roster, isStrat)
    if (wrongModel(r0.model, /opus|fable/i)) raw.push(['warn', `▲ the Adjutant is on ${r0.model} — meant for Opus or Fable`])
    if (coord.row && coord.state !== 'closed' && wrongModel(coord.row.model, /sonnet/i)) raw.push(['warn', `▲ the Coordinator is on ${coord.row.model} — it is meant to be Sonnet`])
    const three = threeLines(b, topics)
    const core = three.length + 3
    const pl = plan(core)
    budget = pl.budget; whole = pl.whole
    const fold = !(pl.tall && budget >= core + 1) // the `now ·` line is its own row only where there is room for it
    const link = r0.initiative && b.openIds.includes(r0.initiative)
    const nowSeg = (b.now || '—')
    if (pl.tall) put(rule('Your three', 'h:three', w), 3)
    three.forEach(l => put(l, 0, true))
    if (pl.tall) put(rule('Agents', 'h:agents', w), 3)
    put({
      segs: [['adjutant', (r0.busy ? g : ' ') + ' ADJUTANT'], ['dim', ' · '], ['plain', topicOf(r0.title) || '—'], ['dim', ` · ${tasks(r0.subs.length)} · `], ctxSeg,
        ['dim', ` · ${age(i.sinceMs)}`], ...(link ? [['dim', ` · #${r0.initiative}`] as Seg] : []), ...(fold ? [['adjsub', ' · now · '] as Seg, ['plain', nowSeg] as Seg] : [])],
      spin: r0.busy, link: link ? `${BOARD_PAGE}/#card-${r0.initiative.replace(/[^A-Za-z0-9_-]/g, '_')}` : undefined,
    }, 0)
    if (!fold) put(L(['adjsub', '    now · '], ['plain', nowSeg]), 1)
    subLines([r0], '    ').forEach(l => put(l, 2))
    put(coordLine(coord, g), 0)
    if (coord.row && coord.state !== 'closed') subLines([coord.row], '    ').forEach(l => put(l, 2))
    put(stratLine(b, strat, g), 0)
    pipeWarn(p).forEach(l => put(l, 4))
  } else if (role === 'overmind' && row) {
    const adjP = pickRole(roster, isAdj)
    const crd = pickRole(roster, isCoord)
    const str = pickRole(roster, isStrat)
    const adjUsd = who.filter(x => isAdj(x) && !isClosed(x)).reduce((s, x) => s + x.usd, 0)
    const r = b.review
    // "another MIND session live": a second MIND row that is not closed and not stale (idle under two hours)
    if (who.some(x => x.id !== row.id && isMind(x) && !isClosed(x) && x.idleMin < 120)) raw.push(['warn', '▲ another MIND session is live — two overminds editing agents/** will collide'])
    const pl = plan(2)
    budget = pl.budget; whole = pl.whole
    if (pl.tall) put(rule('Overmind', 'h:overmind', w), 3)
    put(L(['overseer', (row.busy ? g : ' ') + ' OVERMIND'], ['dim', ' · '], ['plain', topicOf(row.title) || '—'], ['dim', ` · ${tasks(row.subs.length)} · `], ctxSeg, ['dim', ` · ${age(i.sinceMs)}`]), 0)
    subLines([row], '    ').forEach(l => put(l, 1)) // the overmind's own workers, as on the adjutant band; live work outranks the review counters below, so they give way first
    put(L(['dim', '    '], ['adjutant', 'adjutant '], stateSeg(adjP), ['plain', ` ${usd(adjUsd)}`], ['dim', ' · '],
      ['coordinator', 'coordinator '], stateSeg(crd), ['plain', ` ${usd(a?.usd.coordinator ?? 0)}`], ['dim', ' · '],
      ['strategist', 'strategist '], stateSeg(str), ['plain', ` ${usd(a?.usd.strategist ?? 0)}`]), 0)
    // `gates` is shown only when something wrote it (agents/state/evals/gates.last); a standing `gates —` was a dead column
    put(L(['dim', '    '], ...(r?.gates ? [['plain', `gates ${r.gates}`] as Seg, ['dim', ' · '] as Seg] : []),
      ['plain', r?.golden ? `golden ${r.golden.caught}/${r.golden.total} at ${hhmm(r.golden.ts)}` : 'golden —']), 2)
    put(L(['dim', '    review: '], ['plain', `last ${r?.lastMarker || '—'} · debriefs since ${r?.debriefsSince ?? 0}`],
      ['dim', ' · drift since: '], ['plain', r ? `hook-ask ${r.drift.hookAsk} · hook-block ${r.drift.hookBlock} · classifier-deny ${r.drift.classifierDeny} · waived ${r.drift.waived}` : '—']), 2)
  } else {
    const pl = plan(1)
    budget = pl.budget; whole = pl.whole
    put(L(['dim', role === 'other' && row ? `adjutant board · this is a ${row.role.toLowerCase()} session — the board is drawn in ADJ and MIND sessions` : 'adjutant board · this session is not in the agents list yet']), 0)
  }
  // asks N/limit · open N/limit · today ≈$ · tick HH:MM — the spend and plan numbers live on /board; a SPENT ceiling is a red ✖ alarm row.
  // The WIP limits live here, not in an alarm row (the owner, 2026-11-04): the foot is dim, a count over its limit turns warn.
  const tickAt = /\d\d:\d\d/.exec(b.tick)?.[0] ?? '—'
  const wip = (label: string, n: number, cap: number): Seg => [n > cap ? 'warn' : 'dim', `${label} ${n}/${cap}`]
  const foot = L(wip('asks', b.asksOpen, WIP_ASKS), ['dim', ' · '], wip('open', b.open, WIP_INITIATIVES), ['dim', `${a ? ` · today ≈${usd(a.usd.attended)}` : ''} · tick ${tickAt} `])
  const alerts: Line[] = !raw.length ? []
    : whole ? raw.map(([st, t]): Line => ({ segs: [[st, t]], center: true }))
    : [alarmLine(raw, w)]
  return { body: trim(items, budget).map(l => cut(l, w)), alerts, foot: cut(foot, w - 8) }
}

let tick: { cancel: () => void } | undefined
let fast: { cancel: () => void } | undefined
let spin: { cancel: () => void } | undefined
let poll: (() => Promise<void>) | undefined
let pollFast: (() => Promise<void>) | undefined
let url = BOARD_URL

// TEMPORARY, 80-phone-mod step 0 (the owner's yes, 2026-11-05): record what each surface reports, so the phone band can be sized from real numbers.
// One git-ignored file per session under agents/state/sessions/, a line per new size, 40 lines at most. Remove once the numbers are in the brief.
const probeSeen = new Set<string>()
const probeLines: string[] = []
function surfaceProbe($: any, e: any) {
  const key = [e.surface, e.props?.maxRows, e.props?.bodyColumns, e.viewport?.columns, e.viewport?.rows].join('|')
  if (probeSeen.has(key) || probeLines.length >= 40) return
  probeSeen.add(key)
  $.clock.after(0, async () => {
    try {
      const sid = String(await $.session.id()).slice(0, 8)
      const version = await $.session.version().then((v: any) => v?.version).catch(() => null)
      const surfaces = await $.session.surfaces().catch(() => null)
      probeLines.push(JSON.stringify({ at: new Date(await $.clock.now()).toISOString(), sid, version, surface: e.surface, surfaces, maxRows: e.props?.maxRows, bodyColumns: e.props?.bodyColumns, viewport: e.viewport ?? null }))
      await $.fs.write(`${String($.plugin.root).replace(/\/mods\/adjutant-board\/?$/, '')}/state/sessions/surface-probe-${sid}.jsonl`, probeLines.join('\n') + '\n')
    } catch { /* a probe never touches the band */ }
  })
}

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
      await update($, polled, () => true)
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
    surfaceProbe($, e)
    const b = await read($, board)
    if (e.props.hasSurvey) return next(e)
    if (!b) {
      // the board fetch failed (a fetch has run, nothing came back): say so in one dim line rather than a blank band
      if (!(await read($, polled))) return next(e)
      const { Text } = $.ui.resolve(e)
      return <Text wrap="truncate" dimColor>board unreachable (VPN?)</Text>
    }
    const now = await $.clock.now()
    const u = await $.session.usage().catch(() => null)
    const ctxK = u?.context.tokens != null ? Math.round(u.context.tokens / 1000) : null
    const w = Math.max(30, Number.isFinite(e.props.bodyColumns) ? e.props.bodyColumns : 80)
    // compose fits the body to the rows it is given (maxRows less the alerts and the foot); it is drawn whole, so a role line is never cut
    const { body, alerts, foot } = compose({
      b, a: await read($, agentsAtom), p: await read($, pipes), sid: await read($, me), now, ctxK,
      sinceMs: u ? now - u.startedAt : 0, fr: await read($, frame), width: w, rows: Number.isFinite(e.props.maxRows) ? e.props.maxRows : undefined,
    })
    if (!body.length && !alerts.length) return next(e)
    const { Box, Text, Link, Button } = $.ui.resolve(e)
    const open = () => { void $.ui.open({ id: PANE, title: 'Adjutant' }) }
    const f = FRAMES[(await read($, frame)) % FRAMES.length] as string
    const draw = (l: Line, i: number) => {
      const row = (
        <Text key={String(i)} wrap="truncate">
          {l.segs.map(([st, t], j) => {
            const style = styleOf(st)
            const isSpin = l.spin && j === 0 && own(SPIN_STYLE, st)
            const shown = isSpin ? t.replace(/^\S/, f) : t
            return j === 0 && l.link
              ? <Text key={String(j)} {...style}><Link href={l.link}>{shown}</Link></Text>
              : <Text key={String(j)} {...style}>{shown}</Text>
          })}
        </Text>
      )
      return row
    }
    return (
      <Box flexDirection="column">
        <Box flexDirection="column">{body.map(draw)}</Box>
        {alerts.length ? <Box flexDirection="column" alignItems="center">{alerts.map(draw)}</Box> : null}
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
              <Text dimColor>{r.n} </Text><Text color={own(SLOT_COLOR, r.slot) ? SLOT_COLOR[r.slot] : undefined}>{r.slot}</Text><Text dimColor> · </Text>{r.what}
            </Text>
            <Text wrap="wrap" dimColor>    {r.next}</Text>
          </Box>
        ))}
        {H(`Waiting on you (${b.threads.length})`)}
        {b.threads.length === 0 && <Text dimColor>nothing</Text>}
        {b.oldestAsk && <Text wrap="wrap">oldest ask #{b.oldestAsk.n}<Text dimColor> · {b.oldestAsk.ageDays}d{b.oldestAsk.reply ? ` · ${b.oldestAsk.reply}` : ''}</Text></Text>}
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
        <Text wrap="wrap"><Text dimColor>tick · </Text>{b.tick}<Text dimColor> · ceiling · </Text>{b.ceilingCell ? <Text color={b.ceilingCell.spent ? 'red' : undefined}>{b.ceilingCell.text}</Text> : (b.ceiling || '—')}<Text dimColor> · plan · </Text>{b.plan || '—'}{a ? <Text dimColor> · subagents {usd(a.usd.subagents)} · all {usd(a.usd.total)}</Text> : null}</Text>
      </Box>
    )
  })
}
