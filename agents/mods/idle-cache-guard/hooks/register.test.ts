import { test, expect, mock } from 'claude-code/testing'

import { DEFAULT_EXEMPT, notice, parseCfg, roleFrom, stateFile } from './register'

const MIN = 60_000
const SID = '00000000-0000-4000-8000-8b12f94b2e95'
const task = { id: 't1', type: 'subagent', status: 'running', description: 'worker' }
const stop = { stop_hook_active: false, background_tasks: [], session_crons: [] } as any
const stopBusy = { stop_hook_active: false, background_tasks: [task], session_crons: [] } as any

// agents/state/idle-guard.json as shipped for the Pro period, and a roster (agents.json) with this session in it
const file = (over: Record<string, unknown> = {}) => JSON.stringify({
  mode: 'close', warn_after_min: 45, close_after_min: 50, exempt_title_prefixes: ['* COORD', '* STRAT', 'COORD', 'STRAT'], _comment: 'test', ...over,
})
const roster = (title: string) => JSON.stringify({
  working: [{ id: 'ffffffff', title: '* COORD - 2026-10-28 (eve)', role: 'COORD' }, { id: SID.slice(0, 8), title, role: 'SESSION' }],
})

type State = { file: string | null; roster: string | null | 'throw'; slowAt: number } // slowAt: the Nth roster fetch answers a minute late

// the world beneath the plugin: the switch file, the roster, the clock; record the prompts, toasts, status lines and logs
const world = (on: any, state: Partial<State> = {}, env: Record<string, string> = {}) => {
  const s: State = { file: file(), roster: roster('sessions-11'), slowAt: 0, ...state }
  const clock = mock.clock(on)
  mock.env(on, env)
  const sent: string[] = []
  const toasts: string[] = []
  const statuses: unknown[] = []
  const logs: string[] = []
  const reads: string[] = []
  const fetched: string[] = []
  on('prompt.submit', (_$: any, e: any) => { sent.push(e.text); return { text: e.text } })
  on('ui.toast', (_$: any, e: any) => { toasts.push(String(e.text)); return { value: undefined } })
  on('ui.status', (_$: any, e: any) => { statuses.push(e.text); return { value: undefined } })
  on('ui.log', (_$: any, e: any) => { logs.push(String(e.text)); return { value: undefined } })
  on('fs.read', (_$: any, e: any) => { reads.push(e.path); return s.file == null ? { deny: 'ENOENT' } : { value: s.file } })
  on('http.fetch', async (_$: any, e: any) => {
    fetched.push(e.url)
    if (fetched.length === s.slowAt) await clock.sleep(MIN)
    if (s.roster === 'throw') return { deny: 'network down' }
    if (s.roster == null) return { value: { status: 500, ok: false, headers: {}, text: 'boom' } }
    return { value: { status: 200, ok: true, headers: {}, text: s.roster } }
  })
  on('session.id', () => ({ value: SID }))
  on('session.start', (_$: any, e: any) => ({ cwd: e.cwd }))
  on('classic.Stop', () => ({}))
  return { clock, sent, toasts, statuses, logs, reads, fetched, s }
}

// ---- close: the behaviour 0.1.0 had, now behind the switch ----

test('close: warn at 45, close out at 50, once', async ($, on) => {
  const w = world(on)
  await $.classic.Stop(stop)
  await w.clock.advance(44 * MIN); expect(w.toasts.length).toBe(0)
  await w.clock.advance(1 * MIN); expect(w.toasts[0]).toContain('auto close-out')
  await w.clock.advance(5 * MIN); expect(w.sent.length).toBe(1); expect(w.sent[0]).toContain('Close out now')
  // the close-out turn's own Stop must not arm a second close-out
  await $.classic.Stop(stop)
  await w.clock.advance(60 * MIN); expect(w.sent.length).toBe(1)
})

test('close: a prompt before 50 cancels the timer', async ($, on) => {
  const w = world(on)
  await $.classic.Stop(stop)
  await w.clock.advance(30 * MIN)
  await $.prompt.submit({ text: 'hi' })
  await w.clock.advance(30 * MIN)
  expect(w.sent).toEqual(['hi'])
})

test('close: worker in flight gets keep-alive pings, capped at 3', async ($, on) => {
  const w = world(on)
  for (let i = 0; i < 5; i++) {
    await $.classic.Stop(stopBusy)
    await w.clock.advance(50 * MIN)
  }
  expect(w.sent.filter(s => s.includes('Keep-alive')).length).toBe(3)
  expect(w.sent.some(s => s.includes('Close out'))).toBe(false)
})

test('close: a prompt typed while the tick is looking up the role stands the close-out down', async ($, on) => {
  const w = world(on, { slowAt: 2 }) // the roster fetch of the 50-minute tick is slow
  await $.classic.Stop(stop)
  await w.clock.advance(45 * MIN)
  await w.clock.advance(5 * MIN) // the 50-minute tick is now waiting on the roster
  expect(w.fetched.length).toBe(2)
  await $.prompt.submit({ text: 'hi' })
  await w.clock.advance(5 * MIN)
  expect(w.sent).toEqual(['hi'])
})

// ---- off: ships off, and every failure of the file is off ----

test('off: nothing at any idle time — no timer, no notice, no prompt, no roster fetch', async ($, on) => {
  const w = world(on, { file: file({ mode: 'off' }) })
  await $.classic.Stop(stop)
  await $.classic.Stop(stopBusy)
  await w.clock.advance(24 * 60 * MIN)
  expect(w.toasts).toEqual([]); expect(w.sent).toEqual([]); expect(w.fetched).toEqual([]); expect(w.statuses.filter(x => x !== undefined)).toEqual([])
})

const BAD: [string, string | null][] = [
  ['missing file', null],
  ['empty file', ''],
  ['not JSON', '{mode: close'],
  ['a JSON array', '["close"]'],
  ['JSON null', 'null'],
  ['no mode key', JSON.stringify({ warn_after_min: 45 })],
  ['mode in the wrong case', JSON.stringify({ mode: 'Close' })],
  ['mode of the wrong type', JSON.stringify({ mode: true })],
  ['an unknown mode', JSON.stringify({ mode: 'always' })],
]
for (const [name, content] of BAD) {
  test(`invalid file (${name}) → off: nothing at any idle time`, async ($, on) => {
    const w = world(on, { file: content })
    await $.classic.Stop(stop)
    await $.classic.Stop(stopBusy)
    await w.clock.advance(24 * 60 * MIN)
    expect(w.toasts).toEqual([]); expect(w.sent).toEqual([]); expect(w.fetched).toEqual([])
  })
}

test('session start logs a bad file once and says the mode is off; a good file logs nothing', async ($, on) => {
  const w = world(on, { file: '{nope' })
  await $.session.start({ surface: 'terminal', isInteractive: true, cwd: '/work' })
  expect(w.logs.length).toBe(1); expect(w.logs[0]).toContain('not JSON'); expect(w.logs[0]).toContain('mode is off')
  w.s.file = file()
  await $.session.start({ surface: 'terminal', isInteractive: true, cwd: '/work' })
  expect(w.logs.length).toBe(1)
})

test('the switch is read live: flipped to off between arming and the 50-minute tick, the close-out does not come', async ($, on) => {
  const w = world(on)
  await $.classic.Stop(stop)
  await w.clock.advance(45 * MIN); expect(w.toasts.length).toBe(1)
  w.s.file = file({ mode: 'off' })
  await w.clock.advance(60 * MIN)
  expect(w.sent).toEqual([])
})

test('the switch is read when idle is armed: flipped to off before the Stop, no timer at all', async ($, on) => {
  const w = world(on)
  w.s.file = file({ mode: 'off' })
  await $.classic.Stop(stop)
  await w.clock.advance(60 * MIN)
  expect(w.toasts).toEqual([]); expect(w.sent).toEqual([])
})

test('the file read is <repo>/agents/state/idle-guard.json, beside agents/mods', async ($, on) => {
  const w = world(on)
  await $.classic.Stop(stop)
  expect(w.reads.length).toBeGreaterThan(0)
  expect(w.reads[0]).toMatch(/[\\/]agents[\\/]state[\\/]idle-guard\.json$/)
  expect(w.reads[0]).not.toContain('mods')
})

// ---- warn: the notice, never a prompt ----

test('warn: the notice at 45 and nothing sent, ever', async ($, on) => {
  const w = world(on, { file: file({ mode: 'warn' }) })
  await $.classic.Stop(stop)
  await w.clock.advance(44 * MIN); expect(w.toasts.length).toBe(0)
  await w.clock.advance(1 * MIN); expect(w.toasts.length).toBe(1); expect(w.toasts[0]).toContain('Idle 45 min'); expect(w.toasts[0]).toContain('No action is taken')
  expect(w.statuses.at(-1)).toContain('Idle 45 min')
  await w.clock.advance(6 * MIN); expect(w.statuses.at(-1)).toBeUndefined() // the notice comes off the status line again
  await w.clock.advance(24 * 60 * MIN)
  expect(w.sent).toEqual([])
})

test('warn: with a worker in flight there is no keep-alive ping either', async ($, on) => {
  const w = world(on, { file: file({ mode: 'warn' }) })
  for (let i = 0; i < 5; i++) {
    await $.classic.Stop(stopBusy)
    await w.clock.advance(50 * MIN)
  }
  expect(w.toasts.length).toBe(5)
  expect(w.sent).toEqual([])
})

// ---- seats are exempt ----

for (const title of ['* COORD - 2026-10-28 (eve)', 'COORD - 2026-10-28', '* STRAT - 2026-10-28 (late)', 'STRAT', '  * coord - lower case, leading space']) {
  for (const mode of ['close', 'warn']) {
    test(`seat "${title}" in ${mode}: never warned, never prompted`, async ($, on) => {
      const w = world(on, { file: file({ mode }), roster: roster(title) })
      await $.classic.Stop(stop)
      await $.classic.Stop(stopBusy)
      await w.clock.advance(24 * 60 * MIN)
      expect(w.toasts).toEqual([]); expect(w.sent).toEqual([]); expect(w.fetched.length).toBeGreaterThan(0)
    })
  }
}

test('an ordinary title is warned and closed out (the roster is consulted)', async ($, on) => {
  const w = world(on, { roster: roster('* ADJ - open coord + strat') })
  await $.classic.Stop(stop)
  await w.clock.advance(50 * MIN)
  expect(w.toasts.length).toBe(1); expect(w.sent.length).toBe(1)
  expect(w.fetched[0]).toBe('https://board.infra.example/agents.json')
})

test('exemption is by prefix only: a ✓ (closed) seat is an ordinary session unless the list names ✓', async ($, on) => {
  const closed = world(on, { roster: roster('✓ COORD - 2026-10-28') })
  await $.classic.Stop(stop)
  await closed.clock.advance(50 * MIN)
  expect(closed.sent.length).toBe(1)
})

test('a list that names ✓ exempts closed sessions', async ($, on) => {
  const w = world(on, { file: file({ exempt_title_prefixes: ['✓'] }), roster: roster('✓ COORD - 2026-10-28') })
  await $.classic.Stop(stop)
  await w.clock.advance(24 * 60 * MIN)
  expect(w.toasts).toEqual([]); expect(w.sent).toEqual([])
})

test('a list of your own replaces the seats: JOB is exempt (any case)', async ($, on) => {
  const w = world(on, { file: file({ exempt_title_prefixes: ['JOB'] }), roster: roster('job - one-off') })
  await $.classic.Stop(stop)
  await w.clock.advance(24 * 60 * MIN)
  expect(w.toasts).toEqual([]); expect(w.sent).toEqual([])
})

test('a list of your own replaces the seats: a COORD title is then an ordinary session', async ($, on) => {
  const w = world(on, { file: file({ exempt_title_prefixes: ['JOB'] }), roster: roster('* COORD - 2026-10-28') })
  await $.classic.Stop(stop)
  await w.clock.advance(50 * MIN)
  expect(w.sent.length).toBe(1)
})

test('an empty list exempts nobody', async ($, on) => {
  const w = world(on, { file: file({ exempt_title_prefixes: [] }), roster: roster('* COORD - 2026-10-28') })
  await $.classic.Stop(stop)
  await w.clock.advance(50 * MIN)
  expect(w.sent.length).toBe(1)
})

test('a list with a non-string in it is ignored for the default seats list', async ($, on) => {
  const w = world(on, { file: file({ exempt_title_prefixes: ['JOB', 7] }), roster: roster('* COORD - 2026-10-28') })
  await $.classic.Stop(stop)
  await w.clock.advance(24 * 60 * MIN)
  expect(w.toasts).toEqual([]); expect(w.sent).toEqual([])
})

test('a session the roster does not list is an ordinary session', async ($, on) => {
  const w = world(on, { roster: JSON.stringify({ working: [{ id: 'ffffffff', title: '* COORD - 2026-10-28' }] }) })
  await $.classic.Stop(stop)
  await w.clock.advance(50 * MIN)
  expect(w.sent.length).toBe(1)
})

const UNREADABLE: [string, State['roster']][] = [['HTTP 500', null], ['the fetch fails', 'throw'], ['not JSON', 'oops'], ['no working list', '{}']]
for (const [name, r] of UNREADABLE) {
  test(`roster unreadable (${name}): the role is unknown — the notice comes, no prompt is ever sent`, async ($, on) => {
    const w = world(on, { roster: r })
    await $.classic.Stop(stop)
    await $.classic.Stop(stopBusy)
    await w.clock.advance(60 * MIN)
    expect(w.toasts.length).toBe(1); expect(w.toasts[0]).toContain('role is unknown')
    expect(w.sent).toEqual([])
  })
}

test('ADJUTANT_BOARD_URL moves the roster fetch, as it does for adjutant-board', async ($, on) => {
  const w = world(on, {}, { ADJUTANT_BOARD_URL: 'http://192.0.2.10:8080/board.json' })
  await $.classic.Stop(stop)
  await w.clock.advance(50 * MIN)
  expect(w.fetched[0]).toBe('http://192.0.2.10:8080/agents.json')
})

// ---- minutes ----

const MINUTES: [string, Record<string, unknown>][] = [
  ['warn 4 (under 5)', { warn_after_min: 4 }],
  ['warn 721 (over 720)', { warn_after_min: 721 }],
  ['warn "45" (a string)', { warn_after_min: '45' }],
  ['warn null', { warn_after_min: null }],
  ['warn -10', { warn_after_min: -10 }],
  ['close 4', { close_after_min: 4 }],
  ['close 1000', { close_after_min: 1000 }],
  ['close true', { close_after_min: true }],
  ['close [50]', { close_after_min: [50] }],
]
for (const [name, over] of MINUTES) {
  test(`minutes out of range or mistyped (${name}) → the defaults 45/50`, async ($, on) => {
    const w = world(on, { file: file(over) })
    await $.classic.Stop(stop)
    await w.clock.advance(44 * MIN); expect(w.toasts.length).toBe(0)
    await w.clock.advance(1 * MIN); expect(w.toasts.length).toBe(1)
    await w.clock.advance(4 * MIN); expect(w.sent.length).toBe(0)
    await w.clock.advance(1 * MIN); expect(w.sent.length).toBe(1); expect(w.sent[0]).toContain('idle 50 min')
  })
}

test('minutes in range are used: warn 20, close 30', async ($, on) => {
  const w = world(on, { file: file({ warn_after_min: 20, close_after_min: 30 }) })
  await $.classic.Stop(stop)
  await w.clock.advance(19 * MIN); expect(w.toasts.length).toBe(0)
  await w.clock.advance(1 * MIN); expect(w.toasts[0]).toContain('Idle 20 min'); expect(w.toasts[0]).toContain('~40 min'); expect(w.toasts[0]).toContain('at 30')
  await w.clock.advance(10 * MIN); expect(w.sent.length).toBe(1); expect(w.sent[0]).toContain('idle 30 min')
})

test('close mode with warn not below close falls back to 45/50 for both', async ($, on) => {
  const w = world(on, { file: file({ warn_after_min: 60, close_after_min: 50 }) })
  await $.classic.Stop(stop)
  await w.clock.advance(45 * MIN); expect(w.toasts.length).toBe(1)
  await w.clock.advance(5 * MIN); expect(w.sent.length).toBe(1)
})

test('warn mode lets warn_after_min stand above 60, and says the cache has lapsed', async ($, on) => {
  const w = world(on, { file: file({ mode: 'warn', warn_after_min: 90, close_after_min: 50 }) })
  await $.classic.Stop(stop)
  await w.clock.advance(89 * MIN); expect(w.toasts.length).toBe(0)
  await w.clock.advance(1 * MIN); expect(w.toasts[0]).toContain('has lapsed')
})

// ---- the pure parts ----

test('parseCfg: the shipped file is off with the documented defaults and the seat prefixes', () => {
  const r = parseCfg(JSON.stringify({ mode: 'off', warn_after_min: 45, close_after_min: 50, exempt_title_prefixes: ['* COORD', '* STRAT', 'COORD', 'STRAT'], _comment: 'x' }))
  expect(r.cfg).toEqual({ mode: 'off', warnMin: 45, closeMin: 50, exempt: ['* COORD', '* STRAT', 'COORD', 'STRAT'] })
  expect(r.problems).toEqual([])
})

test('parseCfg: a missing key takes its default without a complaint; a bad one takes it with one', () => {
  const a = parseCfg('{"mode":"warn"}')
  expect(a.cfg).toEqual({ mode: 'warn', warnMin: 45, closeMin: 50, exempt: DEFAULT_EXEMPT }); expect(a.problems).toEqual([])
  const b = parseCfg('{"mode":"close","warn_after_min":3,"exempt_title_prefixes":"COORD"}')
  expect(b.cfg.warnMin).toBe(45); expect(b.cfg.exempt).toEqual(DEFAULT_EXEMPT); expect(b.problems.length).toBe(2)
  expect(parseCfg('{"mode":"close","warn_after_min":5,"close_after_min":720}').cfg).toMatchObject({ warnMin: 5, closeMin: 720 })
})

test('parseCfg: blank prefixes are dropped (an empty prefix would exempt everyone)', () => {
  expect(parseCfg('{"mode":"close","exempt_title_prefixes":["", "  ", " JOB "]}').cfg.exempt).toEqual(['JOB'])
})

test('parseCfg: anything that is not a usable file is off', () => {
  for (const raw of [undefined, 7, '', 'x', '[]', '"close"', '{"mode":"CLOSE"}', '{"mode":null}']) expect(parseCfg(raw).cfg.mode).toBe('off')
})

test('stateFile: two levels up from the plugin, then state/idle-guard.json — POSIX and Windows spellings', () => {
  expect(stateFile('/home/agent/framework/agents/mods/idle-cache-guard')).toBe('/home/agent/framework/agents/state/idle-guard.json')
  expect(stateFile('/x/agents/mods/idle-cache-guard/')).toBe('/x/agents/state/idle-guard.json')
  expect(stateFile('C:\\Users\\ronal\\Claude\\Code\\Projects\\infra\\agents\\mods\\idle-cache-guard')).toBe('C:\\Users\\ronal\\Claude\\Code\\Projects\\infra\\agents\\state\\idle-guard.json')
})

test('roleFrom: matches on the first 8 characters of the id, by title prefix', () => {
  const r = { working: [{ id: 'abcd1234', title: '* STRAT - x' }, { id: '11111111', title: 'sessions-11' }, null, { title: 'no id' }] }
  expect(roleFrom(r, SID, DEFAULT_EXEMPT)).toBe('seat')
  expect(roleFrom(r, '11111111-aaaa', DEFAULT_EXEMPT)).toBe('other')
  expect(roleFrom(r, '99999999-aaaa', DEFAULT_EXEMPT)).toBe('other')
  expect(roleFrom(null, SID, DEFAULT_EXEMPT)).toBe('unknown')
  expect(roleFrom({}, SID, DEFAULT_EXEMPT)).toBe('unknown')
  expect(roleFrom(r, '', DEFAULT_EXEMPT)).toBe('unknown')
  expect(roleFrom({ working: [{ id: 'abcd1234', title: 5 }] }, SID, DEFAULT_EXEMPT)).toBe('other')
})

test('roleFrom against a cut of the live agents.json (2026-10-28): the seats are seats, the rest are not', () => {
  const live = { working: [
    { id: 'c782b4ae', title: '* MIND - review + public release', role: 'MIND' },
    { id: '159cfdb6', title: '* COORD - 2026-10-28 (eve)', role: 'COORD' },
    { id: '9e5d9b0f', title: '60-records-pull-cronjob-82', role: 'OVERSEER' },
    { id: '59260046', title: '* ADJ - open coord + strat', role: 'ADJ' },
    { id: '7b3788bf', title: '✓ STRAT - 2026-10-28 (eve)', role: 'STRAT' },
    { id: '4ec0d2a6', title: 'sessions-11', role: 'SESSION' },
    { id: '9988d0d2', title: '* COORD - 2026-10-27', role: 'COORD' },
  ] }
  const role = (id: string) => roleFrom(live, `${id}-0000-4000-8000-000000000000`, DEFAULT_EXEMPT)
  expect(['159cfdb6', '9988d0d2'].map(role)).toEqual(['seat', 'seat'])
  expect(['c782b4ae', '9e5d9b0f', '59260046', '7b3788bf', '4ec0d2a6'].map(role)).toEqual(['other', 'other', 'other', 'other', 'other'])
})

test('notice: what the toast says in each mode and role', () => {
  const c = { mode: 'close' as const, warnMin: 45, closeMin: 50, exempt: DEFAULT_EXEMPT }
  expect(notice(c, 'other', false, 0)).toBe('Idle 45 min: prompt cache expires in ~15 min. auto close-out at 50.')
  expect(notice(c, 'other', true, 0)).toContain('keep-alive ping at 50')
  expect(notice(c, 'other', true, 3)).toContain('ping budget spent')
  expect(notice(c, 'unknown', false, 0)).toContain('role is unknown')
  expect(notice({ ...c, mode: 'warn' }, 'other', false, 0)).toContain('mode warn')
})
