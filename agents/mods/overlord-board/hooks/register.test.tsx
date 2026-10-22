import { test, expect, mock } from 'claude-code/testing'

import { distil } from './register'

// a cut of the real board.json shape (agents/bin/board --json, 2026-10-21); rendered_epoch far in the future = fresh
const FRESH = 4_000_000_000
const sample = (over: Record<string, unknown> = {}) => JSON.stringify({
  rendered: '2026-10-21T19:59:44', rendered_epoch: FRESH,
  last_wake: '2026-10-21 06:1x CDT (tick propose: noop senses, Jellyfin 18th fail).',
  asks_open: 2,
  tick: { finished: '2026-10-21T06:04:14-05:00', mode: 'propose', subtype: 'success' },
  ceiling: { usd_used: 1.0665, usd_ceiling: 25, spent: false },
  plan: { five_hour: 0.0, seven_day: 0.27, pro_eq: 5.4 },
  errors: [{ section: 'Open initiatives', line: 27, msg: 'row has 4 cells' }],
  cards: [
    { col: 'open', id: '40-drop-share', title: '40-drop-share', status: '**LIVE BY NAME**' },
    { col: 'open', id: '80-strategist', title: '80-strategist', status: 'MERGED' },
    { col: 'waiting', id: '#51', title: '#51 · 40 (Jellyfin purge)', status: 'x' },
    { col: 'waiting', id: '#48', title: '#48 · 20 (power recovery)', status: 'x' },
    { col: 'watching', id: 'w1', title: 'Plex podcast refresh', status: 'x' },
    { col: 'autonomous', kind: 'act', id: 'act:122', status: 'Sonarr auth reset: Forms->None (owner: reset the sonarr login)' },
    { col: 'autonomous', kind: 'brief', id: 'brief', excerpt: '# Morning brief — 2026-10-21\n**Bottom line:** Nothing new broke overnight.' },
    { col: 'history', id: 'log:1', title: 'old' },
  ],
  strategist: {
    next: { updated: '2026-10-21 06:12', age_hours: 13, now: 'Jellyfin purge: reply "go #51", daytime', deck: 'door cellular test: RomM + drop off-wifi', week: 'unset' },
    priorities: [
      { '#': '1', slot: 'reply', what: 'Jellyfin: purge four dangling nas1 roots (ask #51)', 'next (who)': 'reply "go #51" in a daytime slot (the owner)' },
      { '#': '2', slot: 'tap', what: 'two failed systemd units', 'next (who)': 'reply "clear the failed units" (framework)' },
      { '#': '3', slot: 'tap', what: 'door cellular test', 'next (who)': 'on the phone with wifi off (the owner)' },
      { '#': '4', slot: 'decide', what: 'Pocket ID restarts', 'next (who)': 'read the io sampler (framework)' },
    ],
    threads: [
      { thread: 'Door cellular test', 'waiting on': 'the owner on the phone off-wifi', since: '10-19', tag: 'the owner' },
      { thread: 'Proton apply', 'waiting on': 'the vendor', since: '10-01', tag: 'world' },
    ],
    arc: [
      { spec: '00', alarms: 'STALE' }, { spec: '20', alarms: '—' }, { spec: '30', alarms: 'DEAD STALE' },
    ],
  },
  ...over,
})

const BAND = { component: 'AbovePrompt', props: { hasSurvey: false, isWorking: false, maxRows: 10, bodyColumns: 120, scroll: { offset: 0, bodyRows: 10 }, view: {} } } as any
const PANE = { component: 'Pane', requestId: 'overlord-board', props: { title: 'Overlord', isFocused: false, bodyColumns: 80, placement: 'dock', scroll: { offset: 0, bodyRows: 40 }, view: {} } } as any

// beneath the plugin: the engine answers fetches with the sample, usage with a 34K context, and draws an empty band itself
const world = (on: any, body: string | null = sample()) => {
  const clock = mock.clock(on)
  mock.env(on, {})
  const fetched: string[] = []
  const opened: string[] = []
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  on('command.register', (_: any, e: any) => ({ value: { command: e.name } }))
  on('ui.open', (_: any, e: any) => { opened.push(e.id); return { value: { isPlaced: true } } })
  on('session.usage', () => ({ value: { startedAt: 0, context: { tokens: 34_000, window: 200_000 }, rateLimits: [] } }))
  on('http.fetch', (_: any, e: any) => { fetched.push(e.url); return { value: body == null ? { status: 500, ok: false, headers: {}, text: 'boom' } : { status: 200, ok: true, headers: {}, text: body } } })
  on('ui.render', ($: any, e: any) => { const { Box } = $.ui.resolve(e); return <Box /> })
  return { clock, fetched, opened }
}

test('distil keeps the few fields the band draws', () => {
  const b = distil(JSON.parse(sample()))
  expect(b.now).toBe('Jellyfin purge: reply "go #51", daytime')
  expect(b.priorities.length).toBe(4)
  expect(b.priorities[0]?.slot).toBe('reply')
  expect(b.open).toBe(2)
  expect(b.waiting.length).toBe(2)
  expect(b.acts.length).toBe(1)
  expect(b.tick).toBe('10-21 06:04 propose success')
  expect(b.ceiling).toBe('$1.07/$25')
  expect(b.plan).toBe('5h 0% · 7d 27%')
  expect(b.arcAlarms).toEqual(['00 STALE', '30 DEAD STALE'])
  expect(b.threads.length).toBe(1)
  expect(b.errors).toBe(1)
  expect(b.brief).toContain('Nothing new broke overnight')
})

test('the band draws now, your three, the alarms and the foot from board.json, on terminal and desktop', async ($, on) => {
  const w = world(on)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  expect(w.fetched[0]).toBe('https://board.infra.example/board.json')
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ plugin: 'overlord-board', surface, ...BAND })
    expect(await ui.find({ type: 'Text', text: /go #51/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /door cellular test/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /ctx 34K\/150K/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /two failed systemd units/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /arc · 00 STALE · 30 DEAD STALE/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /could not parse 1 row/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /tick · 10-21 06:04 propose success · ran 1 · asks 2 · open 2/ })).toBeDefined()
    // a fresh board, WIP under the limits: no stale row, no WIP row; the 4th priority is not in the band
    expect(await ui.find({ type: 'Text', text: /board stale/ })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: /WIP/ })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: /Pocket ID restarts/ })).toBeUndefined()
    await ui.unmount()
  }
})

test('a failing fetch draws nothing, and a later good poll fills the band', async ($, on) => {
  let body: string | null = null
  const clock = mock.clock(on)
  mock.env(on, {})
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  on('command.register', (_: any, e: any) => ({ value: { command: e.name } }))
  on('session.usage', () => ({ value: { startedAt: 0, context: { tokens: 1000, window: 200_000 }, rateLimits: [] } }))
  on('http.fetch', () => ({ value: body == null ? { status: 503, ok: false, headers: {}, text: 'x · y' } : { status: 200, ok: true, headers: {}, text: body } }))
  on('ui.render', ($: any, e: any) => { const { Box } = $.ui.resolve(e); return <Box /> })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  let ui = await $.ui.mount({ plugin: 'overlord-board', surface: 'terminal', ...BAND })
  expect(await ui.find({ type: 'Text', text: /x · y|tick ·/ })).toBeUndefined()
  await ui.unmount()
  body = sample()
  await clock.advance(61_000)
  ui = await $.ui.mount({ plugin: 'overlord-board', surface: 'terminal', ...BAND })
  expect(await ui.find({ type: 'Text', text: /go #51/ })).toBeDefined()
  await ui.unmount()
})

test('a stale board and WIP over the limits are alarm rows; a survey hides the band', async ($, on) => {
  const many = Array.from({ length: 6 }, (_, i) => ({ col: 'open', id: `i${i}`, title: `i${i}`, status: 'x' }))
  const w = world(on, sample({ rendered_epoch: 1, asks_open: 5, cards: many }))
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await w.clock.advance(11 * 60_000)
  let ui = await $.ui.mount({ plugin: 'overlord-board', surface: 'terminal', ...BAND })
  expect(await ui.find({ type: 'Text', text: /^✖ board stale/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /WIP 6\/5 initiatives · 5\/4 asks/ })).toBeDefined()
  await ui.unmount()
  ui = await $.ui.mount({ plugin: 'overlord-board', surface: 'terminal', ...BAND, props: { ...BAND.props, hasSurvey: true } })
  expect(await ui.find({ type: 'Text', text: /OVERLORD|WIP/ })).toBeUndefined()
  await ui.unmount()
})

test('/board opens the pane, which lists every priority, the threads waiting on the owner and the autonomous actions', async ($, on) => {
  const w = world(on)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const r = await $.command.run({ command: 'board', args: '', origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 120 } } as any)
  expect(r.text).toBe('Overlord board pane opened.')
  expect(w.opened).toEqual(['overlord-board'])
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ plugin: 'overlord-board', surface, ...PANE })
    expect(await ui.find({ type: 'Text', text: /Pocket ID restarts/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /read the io sampler/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /Door cellular test/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /Proton apply/ })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: /Sonarr auth reset/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /Ask the owner · 2 open of 2/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /Nothing new broke overnight/ })).toBeDefined()
    await ui.unmount()
  }
})
