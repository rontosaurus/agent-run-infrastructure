import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { Board, Row } from '../types'

// The overlord's board above the prompt, plus a /board pane (spec 80, ROUTING §10) — the home counterpart of the work
// kit's Adjutant board (framework/mods/underway-board, drawn only in the Adjutant tab). One data path on every host:
// board.json, which agents/bin/board renders every 2 min on node1 (docs/work-board.md), fetched over the LAN by the
// engine ($.http.fetch — the mod has no network of its own). All parsing of the state files lives in that script and its
// tests; this mod only distils the JSON into a few hundred bytes of plain data, draws rows, and opens a pane. Drawn in
// the terminal / Desktop / VS Code surfaces only, never in a Remote Control client (on the phone the board page is the
// loop). It reads the board; it writes nothing. Away from the LAN the fetch fails and the band stays empty.
const BOARD_URL = 'https://board.infra.example/board.json'
const BOARD_PAGE = 'https://board.infra.example'
const POLL_MS = 60_000 // the board re-renders every 2 min; a minute keeps the band within one render of it
const STALE_MS = 10 * 60_000 // older than this = the render timer on node1 is dead, which is itself a finding
const ROTATE_K = 150 // H6's WARN_AT (agents/hooks/context-watch.conf): the attended session's rotation point
const WIP_INITIATIVES = 5 // ROUTING §7 WIP limits (agents/eval/config.json wip_initiatives / ask_backpressure)
const WIP_ASKS = 4
const PANE = 'overlord-board'
const SLOT_COLOR: Record<string, 'success' | 'suggestion' | 'warning' | 'planMode' | 'claude'> = {
  tap: 'success', reply: 'suggestion', 'at-pc': 'warning', evening: 'planMode', decide: 'claude',
}

const board = atom({ plugin: 'overlord-board', key: 'board' } as const, null as Board | null)
const fetchedAt = atom({ plugin: 'overlord-board', key: 'fetchedAt' } as const, 0)

const text = (v: unknown): string => (typeof v === 'string' ? v : v == null ? '' : String(v))
const clean = (s: string): string => s.replace(/[*`]/g, '').replace(/\s+/g, ' ').trim()
const list = (v: unknown): any[] => (Array.isArray(v) ? v : [])
const pct = (v: unknown): string => `${Math.round((Number(v) || 0) * 100)}%`

// board.json → Board: the few fields the band and pane draw, nothing else kept in state
export const distil = (d: any): Board => {
  const cards = list(d?.cards)
  const s = d?.strategist ?? {}
  const n = s.next ?? {}
  const brief = cards.find(c => c.col === 'autonomous' && c.kind === 'brief')
  const t = d?.tick
  const c = d?.ceiling
  const p = d?.plan
  return {
    renderedEpoch: Number(d?.rendered_epoch) || 0,
    lastWake: clean(text(d?.last_wake)),
    now: clean(text(n.now)),
    deck: clean(text(n.deck)),
    week: clean(text(n.week)),
    nextAgeHours: Number(n.age_hours) || 0,
    priorities: list(s.priorities).map((r: any): Row => ({
      n: text(r['#']), slot: text(r.slot), what: clean(text(r.what)), next: clean(text(r['next (who)'])),
    })),
    asksOpen: Number(d?.asks_open) || 0,
    open: cards.filter(x => x.col === 'open').length,
    waiting: cards.filter(x => x.col === 'waiting').map(x => clean(text(x.title))),
    watching: cards.filter(x => x.col === 'watching').length,
    acts: cards.filter(x => x.col === 'autonomous' && x.kind === 'act').map(x => clean(text(x.status))),
    brief: brief ? clean(text(brief.excerpt)).slice(0, 600) : '',
    tick: t ? `${text(t.finished).slice(5, 16).replace('T', ' ')} ${text(t.mode)} ${text(t.subtype)}`.trim() : 'none',
    ceiling: c ? `$${(Number(c.usd_used) || 0).toFixed(2)}/$${text(c.usd_ceiling)}${c.spent ? ' SPENT' : ''}` : '',
    plan: p ? `5h ${pct(p.five_hour)} · 7d ${pct(p.seven_day)}` : '',
    arcAlarms: list(s.arc).filter((a: any) => a.alarms && a.alarms !== '—').map((a: any) => `${text(a.spec)} ${text(a.alarms)}`),
    threads: list(s.threads).filter((x: any) => text(x.tag) === 'the owner').map((x: any) => ({
      thread: clean(text(x.thread)), on: clean(text(x['waiting on'])), since: text(x.since),
    })),
    errors: list(d?.errors).length,
  }
}

const age = (ms: number): string => {
  const m = Math.max(0, Math.round(ms / 60_000))
  if (m < 60) return `${m}m`
  const h = Math.floor(m / 60)
  if (h < 48) return `${h}h${String(m % 60).padStart(2, '0')}m`
  return `${Math.floor(h / 24)}d`
}

// alarm rows: [glyph+color, text]; the kit's ✖ blocking / ▲ warning convention
const alarms = (b: Board, now: number): Array<['error' | 'warning', string]> => {
  const out: Array<['error' | 'warning', string]> = []
  const renderedAge = now - b.renderedEpoch * 1000
  if (b.renderedEpoch && renderedAge > STALE_MS) out.push(['error', `✖ board stale ${age(renderedAge)} — the render timer on node1 is not running`])
  if (b.errors) out.push(['warning', `▲ board could not parse ${b.errors} row(s) of overlord.md`])
  if (b.open > WIP_INITIATIVES || b.asksOpen > WIP_ASKS) out.push(['warning', `▲ WIP ${b.open}/${WIP_INITIATIVES} initiatives · ${b.asksOpen}/${WIP_ASKS} asks`])
  if (b.arcAlarms.length) out.push(['warning', `▲ arc · ${b.arcAlarms.join(' · ')}`])
  if (b.nextAgeHours > 36) out.push(['warning', `▲ next.md is ${Math.round(b.nextAgeHours)} h old`])
  return out
}

let tick: { cancel: () => void } | undefined
let poll: (() => Promise<void>) | undefined

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const url = (await $.env.get('OVERLORD_BOARD_URL')) || BOARD_URL
    poll = async () => {
      const r = await $.http.fetch(url).catch(() => null)
      let got: Board | null = null
      if (r && r.ok) {
        try { got = distil(JSON.parse(r.text)) } catch { got = null }
      }
      const now = await $.clock.now()
      await update($, board, prev => (JSON.stringify(prev) === JSON.stringify(got) ? prev : got))
      await update($, fetchedAt, () => now)
    }
    await $.command.register({ name: 'board', description: 'Open the overlord board pane (board.infra.example, live)' }).catch(() => null)
    tick?.cancel()
    await poll()
    tick = $.clock.every(POLL_MS, () => { void poll?.() })
    return next(e)
  })

  on('command.run', { command: 'board' }, async $ => {
    void poll?.()
    const opened = await $.ui.open({ id: PANE, title: 'Overlord' })
    return { text: opened.isPlaced ? 'Overlord board pane opened.' : `Overlord board pane is open but not drawn: ${opened.reason}` }
  })

  // a turn may have changed state the 2-minute render will pick up; refetch once the turn ends if the last fetch is old
  on('turn.complete', async ($, e, next) => {
    const now = await $.clock.now()
    if (now - (await read($, fetchedAt)) > 20_000) void poll?.()
    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const b = await read($, board)
    if (!b || e.props.hasSurvey) return next(e)
    const now = await $.clock.now()
    const u = await $.session.usage().catch(() => null)
    const k = u?.context.tokens != null ? Math.round(u.context.tokens / 1000) : null
    const ctx = k == null ? 'ctx ?' : `ctx ${k}K/${ROTATE_K}K`
    const since = u ? age(now - u.startedAt) : ''
    const { Box, Text, Link, Button } = $.ui.resolve(e)
    const three = b.priorities.slice(0, 3)
    const warn = alarms(b, now)
    const open = () => { void $.ui.open({ id: PANE, title: 'Overlord' }) }
    // header, on deck, your three, alarms; the foot is always the last row; rows past maxRows are cut from the middle
    const main = [
      <Text wrap="truncate">
        <Text color="claude" bold><Link href={BOARD_PAGE}>OVERLORD</Link></Text>
        <Text dimColor> · now · </Text><Text>{b.now || '—'}</Text>
        <Text dimColor> · </Text><Text color={k != null && k >= ROTATE_K ? 'warning' : undefined} dimColor={k == null || k < ROTATE_K}>{ctx}</Text>
        {since ? <Text dimColor> · {since}</Text> : null}
      </Text>,
      <Text wrap="truncate">
        <Text dimColor>on deck · </Text><Text>{b.deck || '—'}</Text>
        <Text dimColor> · week · </Text><Text>{b.week || '—'}</Text>
      </Text>,
      ...three.map(r => (
        <Text wrap="truncate">
          <Text dimColor>{r.n} </Text><Text color={SLOT_COLOR[r.slot]}>{r.slot}</Text><Text dimColor> · </Text><Text>{r.what}</Text>
        </Text>
      )),
      ...warn.map(([c, t]) => <Text wrap="truncate" color={c} bold={c === 'error'}>{t}</Text>),
    ]
    const room = Math.max(1, e.props.maxRows - 2)
    return (
      <Box flexDirection="column">
        {main.slice(0, room).map((row, i) => <Box key={`r${i}`}>{row}</Box>)}
        <Box flexDirection="row">
          <Text wrap="truncate" dimColor>
            tick · {b.tick} · ran {b.acts.length} · asks {b.asksOpen} · open {b.open} · {b.ceiling} · {b.plan}{' '}
          </Text>
          <Button key="board" label="board" plain onPress={open} />
        </Box>
      </Box>
    )
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Link } = $.ui.resolve(e)
    const b = await read($, board)
    const now = await $.clock.now()
    if (!b) {
      return (
        <Box paddingX={1}>
          <Text dimColor>The board is not reachable from here ({BOARD_URL}) — LAN or WireGuard only.</Text>
        </Box>
      )
    }
    const H = (t: string) => (
      <Box marginTop={1}>
        <Text bold dimColor>{t}</Text>
      </Box>
    )
    const warn = alarms(b, now)
    return (
      <Box flexDirection="column" paddingX={1}>
        <Text wrap="wrap">
          <Text color="claude" bold>OVERLORD</Text>
          <Text dimColor> · rendered {age(now - b.renderedEpoch * 1000)} ago · </Text>
          <Link href={BOARD_PAGE}>{BOARD_PAGE}</Link>
        </Text>
        <Text wrap="wrap"><Text dimColor>now · </Text>{b.now || '—'}</Text>
        <Text wrap="wrap"><Text dimColor>on deck · </Text>{b.deck || '—'}</Text>
        <Text wrap="wrap"><Text dimColor>week · </Text>{b.week || '—'}</Text>
        <Text wrap="wrap" dimColor>last wake · {b.lastWake || '—'}</Text>
        {H('Your three, then the rest · by slot')}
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
        {H(`Alarms (${warn.length})`)}
        {warn.length === 0 && <Text color="success">none</Text>}
        {warn.map(([c, t], i) => (
          <Box key={`w${i}`}>
            <Text wrap="wrap" color={c} bold={c === 'error'}>{t}</Text>
          </Box>
        ))}
        {H(`Autonomous · last 24 h (${b.acts.length}) · watching ${b.watching}`)}
        {b.acts.length === 0 && <Text dimColor>nothing ran</Text>}
        {b.acts.map((a, i) => (
          <Box key={`x${i}`}>
            <Text wrap="wrap">· {a}</Text>
          </Box>
        ))}
        {H('Morning brief')}
        <Text wrap="wrap" dimColor>{b.brief || 'no brief on the board'}</Text>
        {H('Spend')}
        <Text wrap="wrap"><Text dimColor>tick · </Text>{b.tick}<Text dimColor> · ceiling · </Text>{b.ceiling || '—'}<Text dimColor> · plan · </Text>{b.plan || '—'}</Text>
      </Box>
    )
  })
}
