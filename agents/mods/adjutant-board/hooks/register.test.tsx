import { test, expect, mock } from 'claude-code/testing'

import { alarms, compose as composeRaw, distil, distilAgents, distilPipes, pickRole, roleOf, shortAlarm, styleOf } from './register'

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
const PANE = { component: 'Pane', requestId: 'adjutant-board', props: { title: 'Adjutant', isFocused: false, bodyColumns: 80, placement: 'dock', scroll: { offset: 0, bodyRows: 40 }, view: {} } } as any

// beneath the plugin: the engine answers fetches with the sample, usage with a 34K context, and draws an empty band itself
const extra = { agents: null as string | null, pipes: null as string | null, sid: 'c8e08fa2-0000' }
const world = (on: any, body: string | null = sample()) => {
  extra.agents = null; extra.pipes = null; extra.sid = 'c8e08fa2-0000' // a test that failed half-way must not leak its roster into the next
  const clock = mock.clock(on)
  mock.env(on, {})
  const fetched: string[] = []
  const opened: string[] = []
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  on('command.register', (_: any, e: any) => ({ value: { command: e.name } }))
  on('ui.open', (_: any, e: any) => { opened.push(e.id); return { value: { isPlaced: true } } })
  on('session.usage', () => ({ value: { startedAt: 0, context: { tokens: 34_000, window: 200_000 }, rateLimits: [] } }))
  on('http.fetch', (_: any, e: any) => {
    fetched.push(e.url)
    const text = e.url.endsWith('agents.json') ? extra.agents : e.url.endsWith('pipelines.json') ? extra.pipes : body
    return { value: text == null ? { status: 500, ok: false, headers: {}, text: 'boom' } : { status: 200, ok: true, headers: {}, text } }
  })
  on('session.id', () => ({ value: extra.sid }))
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

test('the band draws your three (the next column), the alarms and the foot from board.json, on terminal and desktop', async ($, on) => {
  const w = world(on)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  expect(w.fetched[0]).toBe('https://board.infra.example/board.json')
  for (const surface of ['terminal', 'desktop'] as const) {
    // headings take a row each, so the band needs a few more rows than r1 to keep three priorities (it drops them when short)
    const ui = await $.ui.mount({ plugin: 'adjutant-board', surface, ...BAND, props: { ...BAND.props, maxRows: 14 } })
    expect(await ui.find({ type: 'Text', text: /go #51/ })).toBeDefined()                  // priority 1's next (who) column
    expect(await ui.find({ type: 'Text', text: /on the phone with wifi off/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /ctx 34K\/150K/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /reply "clear the failed units"/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /arc · 00 STALE · 30 DEAD STALE/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /could not parse 1 row/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /asks 2\/4/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /open 2\/5/ })).toBeDefined()
    // a fresh board, WIP under the limits: no stale row, no WIP row; the 4th priority is not in the band
    expect(await ui.find({ type: 'Text', text: /board stale/ })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: /WIP/ })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: /Pocket ID restarts/ })).toBeUndefined()
    await ui.unmount()
  }
})

test('the ceiling cell is the binding one: red with the held count when SPENT, a red alarm row when SPENT, none when not, plain when uncapped or no live seats', () => {
  const base = JSON.parse(sample())
  const spent = distil({ ...base, ceiling_binding: { which: 'live', usd_used: 11.11, usd_ceiling: 10, spent: true }, held_handoffs: 3 })
  expect(spent.ceilingCell).toEqual({ spent: true, text: 'live $11.11/$10 SPENT · 3 held' })
  expect(alarms(spent, 0).map(a => a.join(' ')).join('\n')).toContain('✖ ceiling live $11.11/$10 SPENT · 3 held')
  const spentBoard = { ...spent, renderedEpoch: FRESH }
  expect(composeRaw(live(ADJ, { b: spentBoard, rows: 20 })).alerts.some((l: any) => l.segs.some(([st, t]: [string, string]) => st === 'block' && t.includes('SPENT · 3 held')))).toBe(true)
  const uncapped = distil({ ...base, ceiling_binding: { which: 'unattended', usd_used: 2.2, usd_ceiling: 1000, spent: false }, held_handoffs: 0 })
  expect(uncapped.ceilingCell).toEqual({ spent: false, text: '$2.20/$1000' })
  expect(alarms(uncapped, 0).join()).not.toContain('ceiling')
  expect(flat(composeRaw(live(ADJ, { b: { ...uncapped, renderedEpoch: FRESH } })).foot)).not.toContain('SPENT')
  // no live seats / older renderer: falls back to the unattended `ceiling`; neither => null
  expect(distil(base).ceilingCell?.text).toBe('$1.07/$25')
  expect(distil({ ...base, ceiling: null }).ceilingCell).toBeNull()
  expect(distil({ ...base, oldest_ask: { n: '64', age_days: 3, reply: '"stage them" / "keep"' } }).oldestAsk).toEqual({ n: '64', ageDays: 3, reply: '"stage them" / "keep"' })
  expect(distil(base).oldestAsk).toBeNull()
})

test('a failing fetch draws one dim line, "board unreachable (VPN?)", and a later good poll fills the band', async ($, on) => {
  let body: string | null = null
  const clock = mock.clock(on)
  mock.env(on, {})
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  on('command.register', (_: any, e: any) => ({ value: { command: e.name } }))
  on('session.usage', () => ({ value: { startedAt: 0, context: { tokens: 1000, window: 200_000 }, rateLimits: [] } }))
  on('session.id', () => ({ value: 'x' }))
  on('http.fetch', () => ({ value: body == null ? { status: 503, ok: false, headers: {}, text: 'x · y' } : { status: 200, ok: true, headers: {}, text: body } }))
  on('ui.render', ($: any, e: any) => { const { Box } = $.ui.resolve(e); return <Box /> })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  let ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'terminal', ...BAND })
  expect(await ui.find({ type: 'Text', text: /x · y|tick ·/ })).toBeUndefined()
  expect(await ui.find({ type: 'Text', text: 'board unreachable (VPN?)' })).toBeDefined()   // one dim line, not a blank band
  await ui.unmount()
  body = sample()
  await clock.advance(61_000)
  ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'terminal', ...BAND })
  expect(await ui.find({ type: 'Text', text: /go #51/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: 'board unreachable (VPN?)' })).toBeUndefined()   // the line goes when the board answers
  await ui.unmount()
})

test('a stale board is an alarm — whole rows with no heading in a tall band, one line in a short one; WIP over the limits is the foot, never an alarm; a survey hides the band', async ($, on) => {
  const many = Array.from({ length: 6 }, (_, i) => ({ col: 'open', id: `i${i}`, title: `i${i}`, status: 'x' }))
  const w = world(on, sample({ rendered_epoch: 1, asks_open: 5, cards: many }))
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await w.clock.advance(11 * 60_000)
  let ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'terminal', ...BAND, props: { ...BAND.props, maxRows: 14 } })
  expect(await ui.find({ type: 'Text', text: /^✖ board stale/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /WIP/ })).toBeUndefined()
  expect(await ui.find({ type: 'Text', text: /^Alarms$/ })).toBeUndefined()
  await ui.unmount()
  ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'terminal', ...BAND }) // 10 rows: the three alarms become one line
  expect(await ui.find({ type: 'Text', text: /^✖ 3 alarms: board stale \S+ · 1 parse error\(s\) · arc ×2$/ })).toBeDefined()
  await ui.unmount()
  ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'terminal', ...BAND, props: { ...BAND.props, hasSurvey: true } })
  expect(await ui.find({ type: 'Text', text: /ADJUTANT|WIP/ })).toBeUndefined()
  await ui.unmount()
})

test('/board opens the pane, which lists every priority, the threads waiting on the owner and the autonomous actions', async ($, on) => {
  const w = world(on)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const r = await $.command.run({ command: 'board', args: '', origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 120 } } as any)
  expect(r.text).toBe('Adjutant board pane opened.')
  expect(w.opened).toEqual(['adjutant-board'])
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ plugin: 'adjutant-board', surface, ...PANE })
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

// ---- 80-adjutant-mod: roles, agents, review, pipelines ----
const row = (o: Record<string, unknown>) => ({
  id: 'aaaaaaaa', title: 'x', role: 'SESSION', initiative: '', kind: 'session', model: 'opus-5-5', state: 'idle', idle_min: 0, age_min: 28,
  usd: 1, context: 169_000, subagents: [], ...o,
})
const agentsDoc = (over: Record<string, unknown> = {}) => ({
  generated_epoch: 1_792_988_040,
  working: [
    row({ id: 'c8e08fa2', title: '* ADJ - tidy the media stack', role: 'ADJ', state: 'busy', initiative: '40-drop-share', subagents: [{ type: 'worker', label: 'Guard rollout ns media', running_min: 4 }] }),
    row({ id: 'bbbbbbbb', title: '* COORD - 2026-10-26', role: 'SESSION', model: 'sonnet-5-5', state: 'busy', context: 61_000, age_min: 120, subagents: [{ type: 'scout', label: 'Mount sweep', running_min: 12 }] }),
    row({ id: 'cccccccc', title: 'strategist reconcile', role: 'STRATEGIST', state: 'busy' }),
    row({ id: 'dddddddd', title: '* MIND - kit alignment', role: 'MIND', usd: 23, idle_min: 3 }),
    row({ id: 'eeeeeeee', title: 'sessions-20', role: 'SESSION' }),
  ],
  subagents: [
    { parent_id: 'c8e08fa2', parent: '* ADJ - tidy', type: 'verifier', label: 'Recheck mounts', outcome: 'error', finished: '2026-10-25T23:12:00', usd: 0.4 },
    { parent_id: 'c8e08fa2', parent: '* ADJ - tidy', type: 'scout', label: 'Old sweep', outcome: 'done', finished: '2026-10-25T22:00:00', usd: 0.1 },
  ],
  today: { by_role: { attended: { usd: 3.79 }, subagents: { usd: 32.9 }, coordinator: { usd: 0.56 }, strategist: { usd: 5.11 } }, total: { usd: 167.4 } },
  ...over,
})
const pipesDoc = { groups: [{ id: 'romm', title: 'RomM', items: [{ kind: 'downloads', rows: [{ text: 'HH1 set', pct: 61, tone: 'ok' }, { text: 'GDI done', pct: 100, tone: 'ok' }] }, { kind: 'scan', rows: [] }] }] }
const reviewDoc = { last_marker: '2026-10-25', debriefs_since: 2, drift_since: { 'hook-ask': 22, 'hook-block': 10, 'classifier-deny': 1, waived: 1 }, gates: '230/230 gate cases match', golden: { caught: 16, total: 16, ts: '2026-10-25T23:01:40-05:00' } }
const full = () => distil(JSON.parse(sample({
  review: reviewDoc, alarms: { recent_denies: 2 },
  framework: { strategist: { last_run: '2026-10-25T22:32:00-05:00', last_ok: '', rc: 0, mode: 'reconcile' }, coordinator: { pending: 1, asks: 4, last_epoch: 1_792_980_000 } },
  topics: [{ color: '#3fb950', topic: 'media', ids: ['Jellyfin'] }],
})))
const inputs = (sid: string, a: any = distilAgents(agentsDoc()), over: Record<string, unknown> = {}) =>
  ({ b: full(), a, p: distilPipes(pipesDoc), sid, now: 1_792_988_100_000, ctxK: 169, sinceMs: 28 * 60_000, fr: 0, width: 140, ...over }) as any
const flat = (l: any) => l.segs.map((s: any) => s[1]).join('')
// the older tests read rows by position; headings are tested on their own below
const compose = (i: any) => { const o = composeRaw(i); return { ...o, body: o.body.filter((l: any) => !flat(l).startsWith('── ')) } }

test('distil: the new keys are read when present, null / empty when absent, and a malformed one never throws', () => {
  const b = full()
  expect(b.review?.lastMarker).toBe('2026-10-25')
  expect(b.review?.drift).toEqual({ hookAsk: 22, hookBlock: 10, classifierDeny: 1, waived: 1 })
  expect(b.review?.golden).toEqual({ caught: 16, total: 16, ts: '2026-10-25T23:01:40-05:00' })
  expect(b.recentDenies).toBe(2)
  expect(b.strategist).toEqual({ mode: 'reconcile', ok: true, rc: 0, lastRun: '2026-10-25T22:32:00-05:00' })
  expect(b.coordinator?.pending).toBe(1)
  expect(b.topics[0]?.ids).toEqual(['Jellyfin'])
  expect(b.openIds).toEqual(['40-drop-share', '80-strategist', '#51', '#48'])
  const none = distil(JSON.parse(sample()))
  expect([none.review, none.strategist, none.coordinator, none.recentDenies, none.topics]).toEqual([null, null, null, 0, []])
  const bad = distil(JSON.parse(sample({ review: 'junk', alarms: [], framework: { strategist: 7, coordinator: 'x' }, topics: [1, null, 'a'] })))
  expect([bad.review, bad.strategist, bad.coordinator, bad.recentDenies, bad.topics]).toEqual([null, null, null, 0, []])
  expect(distil(null).priorities).toEqual([])
})

test('distilAgents maps subagents to working / quiet / blocked, keeps the title mark, and rejects what is not an agents document', () => {
  const a = distilAgents(agentsDoc())!
  const adj = a.who.find(w => w.id === 'c8e08fa2')!
  expect(adj.subs.map(s => [s.type, s.state])).toEqual([['worker', 'working'], ['verifier', 'blocked']]) // the error ended ≤10 min ago; the old 'done' one is not shown
  expect(a.who.find(w => w.id === 'bbbbbbbb')!.subs[0]?.state).toBe('working')
  const idle = distilAgents(agentsDoc({ working: [row({ id: 'c8e08fa2', idle_min: 12, subagents: [{ type: 'scout', label: 's', running_min: 12 }] })] }))!
  expect(idle.who[0]?.subs[0]?.state).toBe('quiet')
  expect(a.usd.subagents).toBe(32.9)
  expect(distilAgents(null)).toBeNull()
  expect(distilAgents({ working: 'x' })).toBeNull()
  expect(distilAgents({ working: [{}], subagents: 5 })!.who.length).toBe(1)
  expect(distilPipes(pipesDoc)[0]?.rows.length).toBe(2)
  expect(distilPipes({ groups: 'x' })).toEqual([])
  // `* ` (live) and `✓ ` (closed) are read off the raw title; clean() drops the asterisk from the title itself
  const m = distilAgents(agentsDoc({ working: [row({ title: '* COORD - a' }), row({ title: '✓ COORD - b' }), row({ title: 'sessions-1' })] }))!.who
  expect(m.map(w => [w.title, w.mark])).toEqual([['COORD - a', '*'], ['✓ COORD - b', '✓'], ['sessions-1', '']])
})

test('roleOf: ADJ and LORD draw the adjutant board, MIND the overmind board, other roles and an unknown sid neither', () => {
  const who = distilAgents(agentsDoc({ working: [
    row({ id: 'c8e08fa2', title: '* ADJ - a', role: 'ADJ' }), row({ id: '1a1a1a1a', title: '* LORD - b', role: 'SESSION' }),
    row({ id: 'dddddddd', title: '* MIND - c', role: 'MIND' }), row({ id: 'eeeeeeee', title: 'sessions-20', role: 'SESSION' }),
  ] }))!.who
  expect(roleOf(who, 'c8e08fa2-ffff').role).toBe('adjutant')
  expect(roleOf(who, '1a1a1a1a').role).toBe('adjutant')
  expect(roleOf(who, 'dddddddd').role).toBe('overmind')
  expect(roleOf(who, 'eeeeeeee').role).toBe('other')
  expect(roleOf(who, '99999999').role).toBe('unknown')
  expect(roleOf(who, '').role).toBe('unknown')
})

test('compose, adjutant session: your three, the three role lines, subagent states, the foot', () => {
  const { body, alerts, foot } = compose(inputs('c8e08fa2', undefined, { width: 170 }))
  const t = body.map(flat)
  expect(t[0]).toBe('1 reply · ■ reply "go #51" in a daytime slot (the owner)')       // the next column, with the topic square
  expect(t[1]).toBe('2 tap · reply "clear the failed units" (framework)')
  expect(t[2]).toBe('3 tap · on the phone with wifi off (the owner)')
  const adj = t.findIndex(l => l.includes('ADJUTANT'))
  expect(t[adj]).toBe('⠋ ADJUTANT · tidy the media stack · 2 tasks · ctx 169K/150K · 28m · #40-drop-share')
  expect(body[adj]?.link).toBe('https://board.infra.example/#card-40-drop-share')
  expect(t[adj + 1]).toContain('now · Jellyfin purge')
  expect(t.some(l => /⠿ worker Guard rollout ns media 4m · ✖ blocked: verifier Recheck mounts/.test(l))).toBe(true)
  expect(t).toContain('⠋ coordinator · busy · 2026-10-26 · 1 task · 61K · 2h00m')
  expect(t).toContain('⠋ strategist · busy · reconcile ok · last 22:32 · on deck: door cellular test: RomM + drop off-wifi · next.md 13h old')
  expect(body.some(l => l.segs.some(s => s[0] === 'topic:#3fb950'))).toBe(true)
  expect(t.some(l => /Downloads|HH1 set/.test(l))).toBe(false)                     // pipelines are on /board; none is in trouble here
  expect(alerts.map(flat).some(l => /2 guard deny\(s\)/.test(l))).toBe(true)
  expect(flat(foot)).toBe('asks 2/4 · open 2/5 · today ≈$3.79 · tick 06:04 ')
  expect(t.some(l => /overmind|OVERMIND/.test(l))).toBe(false)
})

test('compose: model warnings, a strategist failure, no coordinator row, a quiet spinner-free idle adjutant', () => {
  const a = distilAgents(agentsDoc({ working: [
    row({ id: 'c8e08fa2', title: '* ADJ - t', role: 'ADJ', model: 'sonnet-5-5', state: 'idle' }),
    row({ id: 'bbbbbbbb', title: '* COORD - x', model: 'opus-5-5' }),
  ] }))!
  const i = inputs('c8e08fa2', a)
  i.b.strategist = { mode: 'reconcile', ok: false, rc: 3, lastRun: '2026-10-25T22:32:00-05:00' }
  const out = compose(i)
  expect(out.alerts.map(flat).join('\n')).toMatch(/Adjutant is on sonnet-5-5/)
  expect(out.alerts.map(flat).join('\n')).toMatch(/Coordinator is on opus-5-5/)
  expect(out.body.map(flat).join('\n')).toContain('strategist · absent · reconcile ✖ rc 3 · last 22:32')
  expect(flat(out.body.find((l: any) => flat(l).includes('ADJUTANT'))!).startsWith('  ADJUTANT')).toBe(true)
  const headless = compose(inputs('c8e08fa2', distilAgents(agentsDoc({ working: [row({ id: 'c8e08fa2', title: '* ADJ - t', role: 'ADJ' })] }))))
  expect(headless.body.map(flat)).toContain('  coordinator · absent · open it on the first handoff')
  const quiet = compose(inputs('c8e08fa2', distilAgents(agentsDoc({ working: [row({ id: 'c8e08fa2', title: '* ADJ - t', role: 'ADJ', idle_min: 15, subagents: [{ type: 'scout', label: 'S', running_min: 15 }] })] }))))
  expect(quiet.body.map(flat).join('\n')).toContain('◌ scout S quiet 15m')
})

test('compose, overmind session: roles row, golden, review counters, another MIND live; no dead gates column', () => {
  const a = distilAgents(agentsDoc({ working: [
    row({ id: 'dddddddd', title: '* MIND - kit alignment', role: 'MIND', state: 'busy' }),
    row({ id: 'ffffffff', title: '* MIND - other', role: 'MIND', idle_min: 5 }),
    row({ id: 'c8e08fa2', title: '* ADJ - t', role: 'ADJ', usd: 2 }),
  ] }))!
  const { body, alerts } = compose(inputs('dddddddd', a))
  const t = body.map(flat)
  expect(t[0]).toContain('OVERMIND · work alignment · 0 tasks · ctx 169K/150K')
  expect(t[1]).toContain('adjutant idle 0m $2.00 · coordinator absent $0.56 · strategist absent $5.11')
  expect(t[2]).toContain('gates 230/230 gate cases match · golden 16/16 at 23:01')     // shown only when something wrote it
  expect(t[3]).toContain('last 2026-10-25 · debriefs since 2 · drift since: hook-ask 22 · hook-block 10 · classifier-deny 1 · waived 1')
  expect(alerts.map(flat).join('\n')).toContain('another MIND session is live')
  expect(t.some(l => /ADJUTANT|pipelines|your three/.test(l))).toBe(false)
  const alone = compose(inputs('dddddddd', distilAgents(agentsDoc({ working: [row({ id: 'dddddddd', title: '* MIND - x', role: 'MIND' })] }))))
  expect(alone.alerts.map(flat).join('\n')).not.toContain('another MIND')
  const noReview = compose({ ...inputs('dddddddd', a), b: { ...full(), review: null } })
  expect(noReview.body.map(flat)[2]).toBe('    golden —')
  const noGates = compose({ ...inputs('dddddddd', a), b: { ...full(), review: { ...full().review!, gates: '' } } })
  expect(noGates.body.map(flat)[2]).toBe('    golden 16/16 at 23:01')
})

test('compose: other role and unknown sid draw one dim line; no agents.json degrades to the adjutant board', () => {
  const other = compose(inputs('eeeeeeee'))
  expect(other.body.length).toBe(1)
  expect(flat(other.body[0]!)).toContain('this is a session session')
  const unknown = compose(inputs('99999999'))
  expect(unknown.body.length).toBe(1)
  expect(flat(unknown.body[0]!)).toContain('not in the agents list yet')
  const noAgents = compose(inputs('c8e08fa2', null))
  expect(noAgents.body.map(flat).some(l => l.includes('ADJUTANT · — · 0 tasks · ctx 169K/150K'))).toBe(true)
  expect(noAgents.body.map(flat)).toContain('  coordinator · state ? (agents.json unreachable)')   // not "absent": nothing is known
  expect(flat(noAgents.foot)).toBe('asks 2/4 · open 2/5 · tick 06:04 ')
})

test('compose: a row wider than the band is cut with an ellipsis and carries no hover text', () => {
  const { body } = compose(inputs('c8e08fa2', undefined, { width: 60, rows: 8 }))     // a short band folds `now ·` into the ADJUTANT line
  const adj = body.find((l: any) => flat(l).includes('ADJUTANT'))!
  expect(flat(adj).length).toBeLessThanOrEqual(61)
  expect(flat(adj).endsWith('…')).toBe(true)
  expect('full' in adj).toBe(false)
  const co = body.find((l: any) => flat(l).includes('coordinator'))!
  expect('full' in co).toBe(false) // no row carries a hover card (removed 2026-11-04: tooltips never cleared)
  expect('full' in body[0]!).toBe(false)
})

test('alarms: a guard deny count is a warn row', () => {
  const b = full()
  expect(alarms(b, 4_000_000_000_000).map(a => a[1]).join()).toContain('2 guard deny(s)')
  expect(alarms({ ...b, recentDenies: 0 }, 4_000_000_000_000).map(a => a[1]).join()).not.toContain('guard deny')
})

test('mounted: an ADJ session draws the adjutant board with a cut row, a MIND session the overmind board', async ($, on) => {
  const w = world(on, sample({ review: reviewDoc, alarms: { recent_denies: 0 } }))
  extra.agents = JSON.stringify(agentsDoc())
  extra.pipes = JSON.stringify(pipesDoc)
  extra.sid = 'c8e08fa2-1111'
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  expect(w.fetched.some(u => u.endsWith('/agents.json'))).toBe(true)
  expect(w.fetched.some(u => u.endsWith('/pipelines.json'))).toBe(true)
  let ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'terminal', ...BAND, props: { ...BAND.props, bodyColumns: 50 } })
  expect(await ui.find({ type: 'Text', text: /ADJUTANT/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /now · Jellyfin purge/ })).toBeUndefined() // the cut row is not repeated anywhere: no hover card
  expect(await ui.find({ type: 'Text', text: /OVERMIND/ })).toBeUndefined()
  await ui.unmount()
  extra.sid = 'dddddddd-1'
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'terminal', ...BAND })
  expect(await ui.find({ type: 'Text', text: /OVERMIND/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /golden 16\/16/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /your three/ })).toBeUndefined()
  await ui.unmount()
  extra.agents = null; extra.pipes = null; extra.sid = 'c8e08fa2-0000'
})

test('the /board pane lists the last 24 h of subagents', async ($, on) => {
  world(on)
  extra.agents = JSON.stringify(agentsDoc())
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'desktop', ...PANE })
  expect(await ui.find({ type: 'Text', text: /Agents \(24 h\)/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /Recheck mounts/ })).toBeDefined()
  await ui.unmount()
  extra.agents = null
})

// ---- 80-adjutant-mod r2: the pipelines. 80-review13: they live on /board; the band shows one only when one is in trouble ----
const convDoc = { groups: [{ id: 'romm', title: 'RomM', items: [
  { kind: 'downloads', title: 'Downloads · qBittorrent (manual)', status: 'ok', rows: [{ text: 'GDI done', pct: 100, tone: 'ok' }, { text: 'Sony HH1 set', pct: 61, tone: 'ok' }] },
  { kind: 'convert', title: 'Conversion · romm-convert-20261026', status: 'ok', rows: [
    { text: 'HH1 · 459/627 · 420 new · 38 had · 1 dup · 1 fail · 42 demos skipped · last: Rocky Balboa · ETA 13:50', pct: 73.2, tone: 'warn' },
    { text: 'C1 · queued (after HH1)', pct: 0, tone: 'k' }] },
  { kind: 'library', title: 'Library · RomM', status: 'ok', rows: [{ text: 'hh2 2534/2534 files · matched 2534 (100%)', pct: 100, tone: 'ok' }, { text: 'hh1 2/461 in RomM · converting, scan after', pct: 0.4, tone: 'k' }, { text: 'C1 · not in RomM yet · queued', pct: 0, tone: 'k' }] },
  { kind: 'scan', title: 'Scan · RomM', status: 'ok', rows: [{ text: 'scan: idle', pct: null, tone: 'k' }] },
  { kind: 'jobs', title: 'Jobs in flight · 40-romm*', status: 'ok', rows: [{ text: '40-romm · REOPENED', pct: null, tone: 'ok' }] },
] }] }

test('compose: pipelines are not in the band while they are healthy; a warn-toned row is one row per group, conversion first', () => {
  const calm = composeRaw(inputs('c8e08fa2', undefined, { width: 170, p: distilPipes(pipesDoc) })).body.map(flat)
  expect(calm.some(l => /^▲ RomM|HH1 set|Pipelines/.test(l))).toBe(false)
  const { body } = composeRaw(inputs('c8e08fa2', undefined, { width: 170, p: distilPipes(convDoc) }))
  const t = body.map(flat)
  const hit = t.filter(l => l.startsWith('▲ RomM'))
  expect(hit).toEqual(['▲ RomM · 1 warn · Conversion HH1 · 459/627 · 420 new · 38 had · 1 dup · 1 fail · 42 demos skipped · last: Rocky Balboa · ETA 13:50'])
  expect(t.some(l => /Pipelines|scan: idle|Jobs|40-romm|Library/.test(l))).toBe(false)
})

test('compose: an unavailable pipeline item is one warn row; whole alarm rows carry no heading', () => {
  const doc = { groups: [{ id: 'romm', title: 'RomM', items: [{ kind: 'scan', title: 'Scan · RomM', status: 'unavailable', error: 'timeout', rows: [] }] }] }
  const { body, alerts } = composeRaw(inputs('c8e08fa2', undefined, { width: 170, p: distilPipes(doc) }))
  expect(body.map(flat).some(l => /^▲ RomM · 1 warn · Scan Scan · RomM unavailable \(timeout\)$/.test(l))).toBe(true)
  expect(alerts.map(flat)).not.toContain('Alarms')
})

test('the /board pane draws pipelines as headed blocks with one sub-heading per item and the conversion rows', async ($, on) => {
  world(on)
  extra.pipes = JSON.stringify(convDoc)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'desktop', ...PANE })
  expect(await ui.find({ type: 'Text', text: /Pipelines · RomM/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /Conversion/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /C1 · queued \(after HH1\)/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /40-romm · REOPENED/ })).toBeDefined()   // the pane shows everything the band leaves out
  expect(await ui.find({ type: 'Text', text: /Alarms/ })).toBeDefined()
  await ui.unmount()
  extra.pipes = null
})

test('the mounted band shows a pipeline in trouble as one warn row, with no Pipelines heading', async ($, on) => {
  world(on, sample({ review: reviewDoc, alarms: { recent_denies: 0 } }))
  extra.agents = JSON.stringify(agentsDoc())
  extra.pipes = JSON.stringify(convDoc)
  extra.sid = 'c8e08fa2-1111'
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'terminal', ...BAND, props: { ...BAND.props, maxRows: 20 } }) // it is the first thing to give way when rows are short
  expect(await ui.find({ type: 'Text', text: /RomM · 1 warn · Conversion HH1 · 459\/627/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /Pipelines · RomM/ })).toBeUndefined()
  await ui.unmount()
  extra.agents = null; extra.pipes = null; extra.sid = 'c8e08fa2-0000'
})

// ---- 80-review13 (mod 0.3.0): fixtures cut from the live files fetched 2026-10-28 20:16 CDT — the same roles (STRAT / COORD, not
// STRATEGIST / COORDINATOR), the same `✓` closed rows next to the live `*` ones, the same text. Nothing here is a secret. ----
const lr = (id: string, title: string, role: string, model: string, state: string, idle: number, ageMin: number, usd: number, context: number, subs: Array<[string, string, number]> = []) =>
  row({ id, title, role, model, state, idle_min: idle, age_min: ageMin, usd, context, subagents: subs.map(([type, label, running_min]) => ({ type, label, running_min })) })
const LIVE_ROWS = [
  lr('c782b4ae', '* MIND - review + public release', 'MIND', 'fable-5-1', 'busy', 0, 44, 12.3794, 358441, [['worker', 'W1: fold guard + session-start fixes into kit', 28]]),
  lr('34fa6559', '✓ COORD - 2026-10-28', 'COORD', 'sonnet-5-5', 'idle', 12, 190, 4.0083, 209434),
  lr('030d3ebc', '✓ ADJ - recipe site card fetch', 'ADJ', 'fable-5-1', 'idle', 12, 195, 9.078, 210007),
  lr('59260046', '* ADJ - open coord + strat', 'ADJ', 'fable-5-1', 'idle', 2, 28, 7.5654, 199817),
  lr('7b3788bf', '* STRAT - 2026-10-28 (eve)', 'STRAT', 'opus-5-5', 'idle', 3, 22, 4.3892, 195419),
  lr('4ec0d2a6', 'sessions-11', 'SESSION', 'opus-5-5', 'idle', 1346, 1441, 3.1105, 143561),
  lr('9988d0d2', '* COORD - 2026-10-27', 'COORD', 'sonnet-5-5', 'idle', 1345, 2101, 2.1749, 123466),
  lr('47828cd6', '* COORD - 2026-10-27 (eve)', 'COORD', 'sonnet-5-5', 'idle', 1317, 1424, 1.8154, 130507),
  lr('4102a884', '✓ MIND - docs pass', 'MIND', 'fable-5-1', 'idle', 13, 153, 2.8502, 123909),
  lr('3ee444fe', '* STRAT - 2026-10-27', 'STRAT', 'opus-5-5', 'idle', 1345, 2101, 1.8821, 101933),
  lr('159cfdb6', '* COORD - 2026-10-28 (eve)', 'COORD', 'sonnet-5-5', 'idle', 3, 22, 0.887, 124341),
  lr('223b4573', 'sessions-e1', 'SESSION', 'opus-5-5', 'idle', 166, 283, 0.9143, 88902),
  lr('7bf3f232', '✓ STRAT - 2026-10-28', 'STRAT', 'opus-5-5', 'idle', 12, 190, 1.6519, 106303),
  lr('f668885b', 'sessions-3c', 'SESSION', '?', 'idle', 3288, 3342, 0, 0),
]
const liveAgents = (over: Record<string, unknown> = {}) => agentsDoc({
  generated_epoch: 1_793_236_564, working: LIVE_ROWS, subagents: [],
  today: { by_role: { attended: { usd: 33.9099 }, subagents: { usd: 14.2981 }, coordinator: { usd: 4.8954 }, strategist: { usd: 7.4029 } }, total: { usd: 61.3019 } },
  ...over,
})
const liveBoard = (over: Record<string, unknown> = {}) => ({
  rendered: '2026-10-28T20:15:44', rendered_epoch: 1_793_236_544, last_wake: '2026-10-28 06:04 CDT (tick propose: success).', asks_open: 9,
  tick: { finished: '2026-10-28T06:04:47-05:00', mode: 'propose', subtype: 'success' },
  ceiling: { date: '2026-10-28', usd_used: 1.6507, usd_ceiling: 25, spent: false }, plan: { five_hour: 0.0, seven_day: 0.22 }, errors: [],
  cards: [
    ...['20-direct-door', '20-power-recovery', '50-notify-tap-targets', '40-romm-c1-hh1', '40-romm-fix-matches', '40-romm-psx-early-mount', '40-restore-check', '40-drop-mac-uploads']
      .map(id => ({ col: 'open', id, title: id, status: 'x' })),
    ...['#64', '#63', '#61', '#28', '#46', '#48', '#49', '#51', '#57'].map(id => ({ col: 'waiting', id, title: id, status: 'x' })),
  ],
  strategist: {
    next: { updated: '2026-10-28 20:05', age_days: 0, now: 'power recovery R3 DSM standby + M5 HA NUT', deck: 'answer: kubectl verifies by hand, then merge three branches', week: 'power recovery: R3 DSM + M5 NUT + guard rollout', age_hours: 0 },
    priorities: [
      { '#': '1', slot: 'at-pc', what: 'power recovery: R2 merged 10-25 (guard, mount-heal timer, HA mains-back alarm), nothing installed; R3 DSM standby + M5 HA NUT slipped twice', 'next (who)': 'the owner picks the day this week for R3 + M5 and does them (the owner)' },
      { '#': '2', slot: 'decide', what: '3 PARTIAL branches unmerged (init/40-drop-mac-uploads, init/40-restore-check, init/40-romm-psx-early-mount) + RomM ds-cleanup; coordinator-side verifies refused (no kubectl)', 'next (who)': "the owner answers: the adjutant runs the kubectl verifies by hand, or waits for the overmind's allow-list fix (the owner)" },
      { '#': '3', slot: 'at-pc', what: 'restore check 10-27 EVICTED: scratch emptyDir 16Gi exceeded; last real result 10-25 FAILED', 'next (who)': 'worker fixes k8s/media/backup-restore-test.yaml scratch, daytime re-run, collector reads PASS/FAIL, once the live-role ceiling clears (framework)' },
      { '#': '4', slot: 'evening', what: 'records briefs for 2026-09 and 2026-10 missing', 'next (who)': 'the owner picks the evening and sits the October session (the owner)' },
    ],
    threads: [],
    arc: [{ spec: '00', alarms: 'DEAD STALE' }, { spec: '10', alarms: 'STALE' }, { spec: '20', alarms: '—' }, { spec: '50', alarms: 'STALE' }, { spec: '60', alarms: 'DEAD STALE' }, { spec: '70', alarms: 'STALE' }, { spec: '80', alarms: '—' }],
  },
  framework: { strategist: { last_run: '2026-10-28T20:06:02-05:00', last_ok: '2026-10-28T20:06:02-05:00', rc: 0, mode: 'reconcile' }, coordinator: { pending: 0, asks: 11, last_epoch: 1_793_232_735 } },
  review: { last_marker: '2026-10-26', debriefs_since: 23, drift_since: { 'hook-ask': 9, 'hook-block': 26, 'classifier-deny': 15, waived: 6 }, gates: null, golden: { caught: 29, total: 29, ts: '2026-10-28T19:32:40-05:00' } },
  alarms: { recent_denies: 2 },
  topics: [{ color: '🟦', topic: '80 coordinator live', ids: ['80-coordinator-live'] }, { color: '🟥', topic: 'roms', ids: ['40-romm', '40-romm-c1-hh1', '40-romm-psx-early-mount'] }, { color: '🟨', topic: '40 restore check', ids: ['40-restore-check'] }],
  ...over,
})
// RomM as live: downloads with three warn rows (stopped), C1 conversion warn at 100%, library rows warn, scan idle
const livePipes = { groups: [{ id: 'romm', title: 'RomM', items: [
  { kind: 'downloads', title: 'Downloads · qBittorrent (manual)', status: 'ok', error: '', rows: [
    { text: 'PSX (America) 2014-12-21 · 100% · 455.2 GB · stalledUP · 0 seeds / 6 peers', pct: 100, tone: 'ok' },
    { text: 'Loader Console Three GDI Jap · 15% · 0.0 MB/s · 345.6 GB · stoppedDL · 0 seeds / 0 peers', pct: 14.7, tone: 'warn' },
    { text: 'Sony Console Two (USA) (20131025) [Set-B] · 0.1% · 0.0 MB/s · 1.4 TB · stoppedDL · 0 seeds / 0 peers', pct: 0.1, tone: 'warn' }] },
  { kind: 'convert', title: 'Conversion · romm-convert-20261026', status: 'ok', error: '', rows: [
    { text: 'HH1 · 627/627 · 588 new · 38 had · 1 dup · 0 fail · 42 demos skipped · done', pct: 100, tone: 'ok' },
    { text: 'C1 · 1612/1597 · 1593 new · 0 had · 0 dup · 19 fail · 117 demos skipped · done', pct: 100, tone: 'warn' }] },
  { kind: 'library', title: 'Library · RomM', status: 'ok', error: '', rows: [
    { text: 'gb 1191/1191 files · matched 1191 (100%)', pct: 100, tone: 'ok' }, { text: 'c4 264/425 files · matched 264 (100%)', pct: 100, tone: 'warn' }, { text: 'psx 999/1482 files · matched 994 (99%)', pct: 99.5, tone: 'warn' }] },
  { kind: 'scan', title: 'Scan · RomM', status: 'ok', error: '', rows: [{ text: 'scan: idle', pct: null, tone: 'k' }] },
] }] }
const NOW = 1_793_236_590_000 // board.json's fetch time: 46 s after it rendered, so fresh
const ELEVEN_LATER = 1_793_236_544_000 + 11 * 60_000 // exactly eleven minutes after the render: stale
const live = (sid: string, over: Record<string, unknown> = {}) => ({
  b: distil(liveBoard()), a: distilAgents(liveAgents()), p: distilPipes(livePipes), sid, now: NOW,
  ctxK: sid.startsWith('c782') ? 358 : 200, sinceMs: (sid.startsWith('c782') ? 44 : 28) * 60_000, fr: 0, width: 60, rows: 8, ...over,
}) as any
const ADJ = '59260046-0000'
const MIND = 'c782b4ae-0000'
// the band as it prints: body, then alerts, then the foot with its button
const shown = (o: any): string[] => [...o.body.map(flat), ...o.alerts.map(flat), `${flat(o.foot)}[board]`]

test('live roster: the coordinator is the live `* COORD` row, never a `✓` one or an older `*` one; same for the strategist', () => {
  const who = distilAgents(liveAgents())!.who
  const c = pickRole(who, w => /^\W*COORD\b/i.test(w.title))
  expect([c.row?.id, c.state, c.label]).toEqual(['159cfdb6', 'idle', 'idle 3m'])      // not 34fa6559 (✓, listed first), not the 10-27 rows (idle 22 h)
  const s = pickRole(who, w => /^\W*STRAT\b/i.test(w.title))
  expect([s.row?.id, s.state, s.label]).toEqual(['7b3788bf', 'idle', 'idle 3m'])      // not 7bf3f232 (✓), not 3ee444fe (10-27)
  const lines = shown(composeRaw(live(ADJ, { rows: undefined, width: 170 })))
  expect(lines).toContain('  coordinator · idle 3m · 2026-10-28 (eve) · 0 tasks · 124K · 22m')
  expect(lines.some(l => l.startsWith('  strategist · idle 3m · reconcile ok · last 20:06 · on deck: answer: kubectl'))).toBe(true)
})

test('roster selection: a closed row is never chosen while a live one exists, a busy one beats a fresher idle one, `closed` / `absent` / `unknown` are named', () => {
  const rows = (...r: any[]) => distilAgents(agentsDoc({ working: r }))!.who
  const is = (w: any) => /^\W*COORD(INATOR)?\b/i.test(w.title) || /^COORD(INATOR)?$/i.test(w.role)
  // a closed row that is busy and fresher still loses to a live idle one
  const a = pickRole(rows(row({ id: '11111111', title: '✓ COORD - done', role: 'COORD', state: 'busy' }), row({ id: '22222222', title: '* COORD - live', role: 'COORD', idle_min: 90 })), is)
  expect([a.row?.id, a.state, a.label]).toEqual(['22222222', 'idle', 'idle 1h30m'])
  // busy beats a fresher idle live tab
  const b = pickRole(rows(row({ id: '33333333', title: '* COORD - fresh', role: 'COORD', idle_min: 1 }), row({ id: '44444444', title: '* COORD - working', role: 'COORD', state: 'busy', idle_min: 30 })), is)
  expect([b.row?.id, b.state, b.label]).toEqual(['44444444', 'busy', 'busy'])
  // a `* ` title beats an unmarked one of the same role at equal busy-ness; role spellings and title prefixes are both read
  const c = pickRole(rows(row({ id: '55555555', title: 'COORD - unmarked', role: 'COORDINATOR', idle_min: 1 }), row({ id: '66666666', title: '* COORD - marked', role: 'SESSION', idle_min: 20 })), is)
  expect(c.row?.id).toBe('66666666')
  expect(pickRole(rows(row({ id: '77777777', title: 'x', role: 'COORDINATOR', state: 'busy' })), is).state).toBe('busy')   // a headless run: role only
  const strat = (w: any) => /^\W*STRAT(EGIST)?\b/i.test(w.title) || /^STRAT(EGIST)?$/i.test(w.role)
  expect(pickRole(rows(row({ id: '88888888', title: 'strategist reconcile', role: 'STRATEGIST', state: 'busy' })), strat).state).toBe('busy')
  expect(pickRole(rows(row({ id: '99999999', title: '* STRAT - x', role: 'STRAT' })), strat).state).toBe('idle')
  // only closed rows → closed (the most recent of them is kept for display); none → absent; agents.json unreadable → unknown
  const d = pickRole(rows(row({ id: 'aaaa0001', title: '✓ COORD - old', role: 'COORD', idle_min: 500 }), row({ id: 'aaaa0002', title: '✓ COORD - newer', role: 'COORD', idle_min: 12 })), is)
  expect([d.row?.id, d.state, d.label]).toEqual(['aaaa0002', 'closed', 'closed'])
  expect(pickRole(rows(row({ id: 'bbbb0001', title: 'sessions-1' })), is)).toEqual({ state: 'absent', label: 'absent' })
  expect(pickRole(null, is)).toEqual({ state: 'unknown', label: '?' })
})

test('the coordinator and strategist lines: busy turns the spinner (STRAT as the live roster spells it), closed and absent say so', () => {
  const only = (...r: any[]) => live(ADJ, { a: distilAgents(liveAgents({ working: [LIVE_ROWS[3], ...r] })), rows: undefined, width: 170 })
  const busy = composeRaw(only(lr('7b3788bf', '* STRAT - 2026-10-28 (eve)', 'STRAT', 'opus-5-5', 'busy', 0, 22, 4, 195419, [['scout', 'x', 3]]),
    lr('159cfdb6', '* COORD - 2026-10-28 (eve)', 'COORD', 'sonnet-5-5', 'busy', 0, 22, 1, 124341, [['scout', 'a', 3], ['scout', 'b', 4]])))
  const sl = busy.body.find((l: any) => flat(l).includes('strategist ·'))!
  expect([sl.spin, flat(sl).startsWith('⠋ strategist · busy · reconcile ok')]).toEqual([true, true])
  const cl = busy.body.find((l: any) => flat(l).includes('coordinator ·'))!
  expect([cl.spin, flat(cl)]).toEqual([true, '⠋ coordinator · busy · 2026-10-28 (eve) · 2 tasks · 124K · 22m'])
  const closed = shown(composeRaw(only(LIVE_ROWS[1]!, LIVE_ROWS[12]!)))
  expect(closed).toContain('  coordinator · closed · 2026-10-28 · 0 tasks · 209K · 3h10m')
  expect(closed.some(l => l.startsWith('  strategist · closed · reconcile ok'))).toBe(true)
  const none = shown(composeRaw(only()))
  expect(none).toContain('  coordinator · absent · open it on the first handoff')
  expect(none.some(l => l.startsWith('  strategist · absent · reconcile ok'))).toBe(true)
  const idle = composeRaw(live(ADJ, { rows: undefined, width: 170 })).body.find((l: any) => flat(l).includes('strategist ·'))!
  expect(idle.spin).toBe(false)
})

test('ADJ band at 8 rows, 60 columns, from the live data: your three, ADJUTANT with now, coordinator, strategist, one alarms line, the foot', () => {
  const o = composeRaw(live(ADJ))
  expect(o.body.length).toBe(6)
  expect(o.alerts.length).toBe(1)
  expect(shown(o)).toEqual([
    '1 at-pc · the owner picks the day this week for R3 + M5 and do…',
    '2 decide · ■ the owner answers: the adjutant runs the kubectl …',
    '3 at-pc · worker fixes k8s/media/backup-restore-test.yaml s…',
    '  ADJUTANT · open coord + strat · 0 tasks · ctx 200K/150K ·…',
    '  coordinator · idle 3m · 2026-10-28 (eve) · 0 tasks · 124K…',
    '  strategist · idle 3m · reconcile ok · last 20:06 · on dec…',
    '▲ 2 alarms: arc ×5 · 2 guard deny(s)',
    'asks 9/4 · open 8/5 · today ≈$33.91 · tick 06:04 [board]',
  ])                                                                          // no headings, no whole alarm rows, no pipeline row: it did not fit
  expect('full' in o.alerts[0]!).toBe(false)
  // at 40 columns the state of both roles is still on screen
  const narrow = shown(composeRaw(live(ADJ, { width: 40 })))
  expect(narrow[4]).toBe('  coordinator · idle 3m · 2026-10-28 (e…')
  expect(narrow[5]).toBe('  strategist · idle 3m · reconcile ok ·…')
})

test('ADJ band at 14 rows, 100 columns, from the live data: headings, the now line, whole alarm rows, the foot', () => {
  const t = shown(composeRaw(live(ADJ, { width: 100, rows: 14 })))
  const rules = (s: string) => s.replace(/ ─+$/, '')
  expect(t.length).toBe(13)
  expect(rules(t[0]!)).toBe('── Your three')
  expect(t.slice(1, 4)).toEqual([
    '1 at-pc · the owner picks the day this week for R3 + M5 and does them (the owner)',
    "2 decide · ■ the owner answers: the adjutant runs the kubectl verifies by hand, or waits for the overm…",
    '3 at-pc · worker fixes k8s/media/backup-restore-test.yaml scratch, daytime re-run, collector reads …',
  ])
  expect(rules(t[4]!)).toBe('── Agents')
  expect(t.slice(5, 9)).toEqual([
    '  ADJUTANT · open coord + strat · 0 tasks · ctx 200K/150K · 28m',
    '    now · power recovery R3 DSM standby + M5 HA NUT',
    '  coordinator · idle 3m · 2026-10-28 (eve) · 0 tasks · 124K · 22m',
    '  strategist · idle 3m · reconcile ok · last 20:06 · on deck: answer: kubectl verifies by hand, the…',
  ])
  expect(t[9]).toMatch(/^▲ RomM · 5 warn /)                        // no alarm heading or WIP row any more: the pipeline row fits
  expect(t.slice(10)).toEqual([
    '▲ arc · 00 DEAD STALE · 10 STALE · 50 STALE · 60 DEAD STALE · 70 STALE',
    '▲ 2 guard deny(s) on attended sessions in the last 15 min — see drift.log', 'asks 9/4 · open 8/5 · today ≈$33.91 · tick 06:04 [board]',
  ])
})

test('the row budget: the role lines are never cut; extras go in order — pipeline row, headings, subagent line, the separate now line', () => {
  const withSub = (rows: number, width = 100) => shown(composeRaw(live(ADJ, {
    rows, width, b: { ...distil(liveBoard()), errors: 2, nextAgeHours: 40 }, a: distilAgents(liveAgents({ working: [{ ...LIVE_ROWS[3], subagents: [{ type: 'worker', label: 'Guard rollout', running_min: 4 }] }, ...LIVE_ROWS.slice(4)] })),
  })))
  const has = (t: string[], ...re: RegExp[]) => re.every(r => t.some(l => r.test(l)))
  const none = (t: string[], ...re: RegExp[]) => re.every(r => !t.some(l => r.test(l)))
  const HEAD = /^── (Your three|Agents)/, NOW = /^ {4}now · /, SUB = /^ {4}⠿ worker Guard rollout 4m/, PIPE = /^▲ RomM · 5 warn · Conversion C1/, ALARMS = /^▲ arc · 00 /
  // 16 rows: everything — both headings, the now line, the subagent line, the pipeline row
  const r16 = withSub(16)
  expect(r16.length).toBe(16)
  expect(has(r16, /^── Your three/, /^── Agents/, NOW, SUB, PIPE, ALARMS)).toBe(true)
  // 14 rows: the pipeline row is first to go, then the headings (all of them), the subagent line and now stay
  const r14 = withSub(14)
  expect(none(r14, PIPE, HEAD)).toBe(true)
  expect(has(r14, NOW, SUB, ALARMS)).toBe(true)
  // 12 rows (the tall threshold): the subagent line goes too; now stays on its own line, alarms are still whole rows
  const r12 = withSub(12)
  expect(r12.length).toBe(12)
  expect(none(r12, SUB, HEAD, PIPE)).toBe(true)
  expect(has(r12, NOW, ALARMS)).toBe(true)
  // 11 rows: no heading rules, `now ·` folded into the ADJUTANT line, one alarms line; the spare rows hold the subagent line and the pipeline row
  const r11 = withSub(11)
  expect(r11.length).toBe(10)                       // 3 + ADJUTANT + subagent + coordinator + strategist + pipeline + alarms line + foot: one row to spare
  expect(has(r11, /^ {2}ADJUTANT .* · now · power recovery/, /^▲ 4 alarms: /, SUB, PIPE)).toBe(true)
  expect(none(r11, ALARMS, HEAD, NOW)).toBe(true)
  // 4 rows: only the lines that may never be cut survive — the three role lines, the alarms line, the foot (your three give way from the bottom)
  const r4 = shown(composeRaw(live(ADJ, { rows: 4, width: 100 })))
  expect(has(r4, /^ {2}ADJUTANT /, /^ {2}coordinator · idle 3m/, /^ {2}strategist · idle 3m/, /^▲ 2 alarms/, /^asks 9\/4 /)).toBe(true)
  expect(none(r4, /^1 at-pc/)).toBe(true)
  // no row count at all (an engine that gives none): the whole band, nothing cut
  expect(has(shown(composeRaw(live(ADJ, { rows: undefined, width: 100 }))), PIPE, HEAD, NOW, ALARMS)).toBe(true)
})

test('the alarms line: ▲ N alarm(s) with the first words of each, a block marker when one blocks', () => {
  const one = composeRaw(live(ADJ, { b: { ...distil(liveBoard()), recentDenies: 0, arcAlarms: [], open: 2, asksOpen: 1 }, rows: 8 }))
  expect(one.alerts.length).toBe(0)
  const wip = composeRaw(live(ADJ, { b: { ...distil(liveBoard()), recentDenies: 0, arcAlarms: [] }, rows: 8 }))
  expect(wip.alerts).toEqual([])   // over the WIP limits is the foot's warn colour, never an alarm
  const stale = composeRaw(live(ADJ, { now: ELEVEN_LATER, rows: 8, width: 100 }))
  expect(flat(stale.alerts[0]!)).toBe('✖ 3 alarms: board stale 11m · arc ×5 · 2 guard deny(s)')
  expect(stale.alerts[0]?.segs[0]?.[0]).toBe('block')
  expect(stale.alerts[0]?.center).toBe(true)
  // the MIND band takes the same line, with its own extra alarm
  expect(flat(composeRaw(live(MIND, { rows: 8, width: 100 })).alerts[0]!)).toBe('▲ 2 alarms: arc ×5 · 2 guard deny(s)')
  // shortAlarm: the known rows by name, anything else by its first three words
  expect(['▲ the Adjutant is on sonnet-5-5 — meant for Opus or Fable', '▲ the Coordinator is on opus-5-5 — it is meant to be Sonnet', '▲ board could not parse 2 row(s) of overlord.md',
    '▲ next.md is 40 h old', '▲ another MIND session is live — two overminds editing agents/** will collide', '▲ something new happened here — and more'].map(shortAlarm))
    .toEqual(['Adjutant on sonnet-5-5', 'Coordinator on opus-5-5', '2 parse error(s)', 'next.md 40h old', 'another MIND live', 'something new happened'])
  // whole rows need room for the core lines: at 12 rows with six alarms the band falls back to the one line
  const six = composeRaw(live(ADJ, { rows: 12, width: 100, b: { ...distil(liveBoard()), errors: 2, nextAgeHours: 40, staleGuard: ['x'] }, now: ELEVEN_LATER }))
  expect(six.alerts.length).toBe(1)
  expect(flat(six.alerts[0]!)).toMatch(/^✖ 6 alarms: board stale 11m · 2 parse error\(s\) · arc/)
})

test('the foot: asks · open · today · tick, nothing else; the board button stays', async ($, on) => {
  const o = composeRaw(live(ADJ, { width: 100 }))
  expect(flat(o.foot)).toMatch(/^asks \d+\/\d+ · open \d+\/\d+ · today ≈\$\d+\.\d\d · tick \d\d:\d\d $/)
  expect(o.foot.segs.slice(0, 3).map((x: any) => x[0])).toEqual(['warn', 'dim', 'warn'])   // over both WIP limits
  expect(composeRaw(live(ADJ, { b: { ...distil(liveBoard()), open: 2, asksOpen: 1 } })).foot.segs.every((x: any) => x[0] === 'dim')).toBe(true)
  expect(flat(o.foot)).not.toMatch(/ran |5h |7d |subagents|all \$|\$1\.65/)
  expect(flat(composeRaw(live(ADJ, { a: null })).foot)).toBe('asks 9/4 · open 8/5 · tick 06:04 ')
  expect(flat(composeRaw(live(ADJ, { b: { ...distil(liveBoard()), tick: 'none' } })).foot)).toBe('asks 9/4 · open 8/5 · today ≈$33.91 · tick — ')
  world(on, JSON.stringify(liveBoard({ rendered_epoch: FRESH })))
  extra.agents = JSON.stringify(liveAgents())
  extra.pipes = JSON.stringify(livePipes)
  extra.sid = ADJ
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'terminal', ...BAND })
  expect(await ui.find({ type: 'Button', label: 'board' })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /asks 9\/4/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /open 8\/5/ })).toBeDefined()
  await ui.unmount()
  extra.agents = null; extra.pipes = null; extra.sid = 'c8e08fa2-0000'
})

test('compose, overmind session: its own workers draw under the OVERMIND line and outlast the review counters on a short band', () => {
  const subs = [{ type: 'worker', label: 'build strategist active', age_min: 4 }, { type: 'scout', label: 'read the ledger', age_min: 1 }]
  const a = distilAgents(agentsDoc({ working: [row({ id: 'dddddddd', title: '* MIND - strategist active', role: 'MIND', state: 'busy', subagents: subs })] }))
  const t = compose(inputs('dddddddd', a)).body.map(flat)
  expect(t[0]).toContain('OVERMIND · strategist active · 2 tasks · ctx')
  expect(t[1]).toContain('build strategist active')
  expect(t[1]).toContain('read the ledger')
  const short = compose({ ...inputs('dddddddd', a), rows: 5 }).body.map(flat)
  expect(short.some(l => l.includes('build strategist active'))).toBe(true)
  expect(short.some(l => l.includes('review:'))).toBe(false)
  const none = compose(inputs('dddddddd', distilAgents(agentsDoc({ working: [row({ id: 'dddddddd', title: '* MIND - x', role: 'MIND' })] })))).body.map(flat)
  expect(none[0]).toContain('0 tasks')
})

test('MIND band from the live data: a closed MIND row is not "another MIND", the adjutant $ leaves out the closed row, the roles use the same pick, no gates column', () => {
  const o = composeRaw(live(MIND, { rows: 14, width: 140 }))
  const t = shown(o)
  expect(t.some(l => /another MIND/.test(l))).toBe(false)                     // ✓ MIND - docs pass (idle 13 m) is closed
  expect(t).toContain('⠋ OVERMIND · review + public release · 1 task · ctx 358K/150K · 44m')
  expect(t).toContain('    adjutant idle 2m $7.57 · coordinator idle 3m $4.90 · strategist idle 3m $7.40')   // 7.57 = the live `* ADJ` only (the ✓ ADJ was 9.08)
  expect(t).toContain('    golden 29/29 at 19:32')
  expect(t.some(l => /gates/.test(l))).toBe(false)
  expect(t.some(l => /^ {4}review: last 2026-10-26 · debriefs since 23 · drift since: hook-ask 9 · hook-block 26 · classifier-deny 15 · waived 6/.test(l))).toBe(true)
  expect(t.some(l => /^── Overmind/.test(l))).toBe(true)
  expect(t[t.length - 1]).toBe('asks 9/4 · open 8/5 · today ≈$33.91 · tick 06:04 [board]')
  // a second live MIND row still raises it; a closed one does not
  const live2 = distilAgents(liveAgents({ working: [LIVE_ROWS[0], lr('d0d0d0d0', '* MIND - second', 'MIND', 'fable-5-1', 'idle', 5, 10, 1, 1000)] }))
  expect(shown(composeRaw(live(MIND, { a: live2, rows: 14, width: 140 }))).some(l => /another MIND session is live/.test(l))).toBe(true)
  // at 8 rows: the 5-line overmind body (its worker included) fits whole beside the alarms line and the foot, no heading
  const eight = shown(composeRaw(live(MIND, { rows: 8, width: 100 })))
  expect(eight.length).toBe(7)
  expect([eight[0], eight[5]]).toEqual(['⠋ OVERMIND · review + public release · 1 task · ctx 358K/150K · 44m', '▲ 2 alarms: arc ×5 · 2 guard deny(s)'])
})

test('a slot word that is an inherited name (`__proto__`, `constructor`) draws plain, in the band and in the pane', async ($, on) => {
  const odd = liveBoard({ rendered_epoch: FRESH })
  odd.strategist.priorities = [
    { '#': '1', slot: '__proto__', what: 'w1', 'next (who)': 'next one' }, { '#': '2', slot: 'constructor', what: 'w2', 'next (who)': 'next two' }, { '#': '3', slot: 'tap', what: 'w3', 'next (who)': 'next three' },
  ] as any
  const o = composeRaw(live(ADJ, { b: distil(odd) }))
  expect(o.body.slice(0, 3).map((l: any) => [l.segs[1][0], l.segs[1][1]])).toEqual([['plain', '__proto__'], ['plain', 'constructor'], ['slot:tap', 'tap']])
  expect(styleOf('slot:constructor')).toEqual({})
  expect(styleOf('slot:__proto__')).toEqual({})
  expect(styleOf('constructor')).toEqual({})
  expect(styleOf('slot:tap')).toEqual({ color: 'success' })
  world(on, JSON.stringify(odd))
  extra.agents = JSON.stringify(liveAgents())
  extra.sid = ADJ
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  for (const m of [{ component: 'AbovePrompt' as const, ...BAND }, { ...PANE }]) {
    const ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'terminal', ...m })
    for (const slot of ['__proto__', 'constructor']) {
      const n: any = await ui.find({ type: 'Text', text: new RegExp(`^${slot}$`) })
      expect(n).toBeDefined()
      expect(n.props.color).toBeUndefined()
    }
    expect(((await ui.find({ type: 'Text', text: /^tap$/ })) as any).props.color).toBe('success')
    await ui.unmount()
  }
  extra.agents = null; extra.sid = 'c8e08fa2-0000'
})

test('mounted at 8 rows, 60 columns: the band that is drawn is the band compose returns — your three, three role lines, one alarms line, the foot', async ($, on) => {
  world(on, JSON.stringify(liveBoard({ rendered_epoch: FRESH })))
  extra.agents = JSON.stringify(liveAgents())
  extra.pipes = JSON.stringify(livePipes)
  extra.sid = ADJ
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'terminal', component: 'AbovePrompt', props: { ...BAND.props, maxRows: 8, bodyColumns: 60 } })
  const rows = ((await ui.findAll({ type: 'Text' })) as any[]).filter(n => n.props?.wrap === 'truncate').map(n => n.text as string)
  expect(rows.length).toBe(8)
  expect(rows[0]).toMatch(/^1 at-pc · the owner picks the day/)
  expect(rows[3]).toMatch(/^ {2}ADJUTANT · open coord \+ strat · 0 tasks · ctx 34K\/150K/)
  expect(rows[4]).toBe('  coordinator · idle 3m · 2026-10-28 (eve) · 0 tasks · 124K…')
  expect(rows[5]).toMatch(/^ {2}strategist · idle 3m · reconcile ok · last 20:06/)
  expect(rows[6]).toMatch(/^▲ 2 alarms: arc ×5 · 2 guard deny\(s\)$/)
  expect(rows[7]).toBe('asks 9/4 · open 8/5 · today ≈$33.91 · tick 06:04 ')
  expect(rows.some(r => /Pipelines|RomM|^── /.test(r))).toBe(false)
  await ui.unmount()
  extra.agents = null; extra.pipes = null; extra.sid = 'c8e08fa2-0000'
})
