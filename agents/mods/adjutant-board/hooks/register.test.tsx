import { test, expect, mock } from 'claude-code/testing'

import { alarms, compose as composeRaw, distil, distilAgents, distilPipes, roleOf } from './register'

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

test('the band draws now, your three, the alarms and the foot from board.json, on terminal and desktop', async ($, on) => {
  const w = world(on)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  expect(w.fetched[0]).toBe('https://board.infra.example/board.json')
  for (const surface of ['terminal', 'desktop'] as const) {
    // headings take a row each, so the band needs a few more rows than r1 to keep three priorities (it collapses blocks when short)
    const ui = await $.ui.mount({ plugin: 'adjutant-board', surface, ...BAND, props: { ...BAND.props, maxRows: 14 } })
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
  on('session.id', () => ({ value: 'x' }))
  on('http.fetch', () => ({ value: body == null ? { status: 503, ok: false, headers: {}, text: 'x · y' } : { status: 200, ok: true, headers: {}, text: body } }))
  on('ui.render', ($: any, e: any) => { const { Box } = $.ui.resolve(e); return <Box /> })
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  let ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'terminal', ...BAND })
  expect(await ui.find({ type: 'Text', text: /x · y|tick ·/ })).toBeUndefined()
  await ui.unmount()
  body = sample()
  await clock.advance(61_000)
  ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'terminal', ...BAND })
  expect(await ui.find({ type: 'Text', text: /go #51/ })).toBeDefined()
  await ui.unmount()
})

test('a stale board and WIP over the limits are alarm rows; a survey hides the band', async ($, on) => {
  const many = Array.from({ length: 6 }, (_, i) => ({ col: 'open', id: `i${i}`, title: `i${i}`, status: 'x' }))
  const w = world(on, sample({ rendered_epoch: 1, asks_open: 5, cards: many }))
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await w.clock.advance(11 * 60_000)
  let ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'terminal', ...BAND })
  expect(await ui.find({ type: 'Text', text: /^✖ board stale/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /WIP 6\/5 initiatives · 5\/4 asks/ })).toBeDefined()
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

test('distilAgents maps subagents to working / quiet / blocked, and rejects what is not an agents document', () => {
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

test('compose, adjutant session: header, now, subagent states, coordinator, strategist, your three, pipelines, foot', () => {
  const { body, alerts, foot } = compose(inputs('c8e08fa2', undefined, { width: 170 }))
  const t = body.map(flat)
  expect(t[0]).toBe('⠋ ADJUTANT · tidy the media stack · 2 tasks · ctx 169K/150K · 28m · today ≈$3.79 · #40-drop-share')
  expect(body[0]?.link).toBe('https://board.infra.example/#card-40-drop-share')
  expect(t[1]).toContain('now · Jellyfin purge')
  expect(t.some(l => /⠿ worker Guard rollout ns media 4m · ✖ blocked: verifier Recheck mounts/.test(l))).toBe(true)
  expect(t.some(l => /coordinator · \* COORD|coordinator · 2026-10-26 · 1 task · 61K · 2h00m/.test(l))).toBe(true)
  expect(t.some(l => /strategist · reconcile ok · 22:32/.test(l))).toBe(true)
  expect(t.some(l => /on deck: door cellular test/.test(l))).toBe(true)
  expect(t.some(l => /^1 reply · ■ Jellyfin: purge/.test(l))).toBe(true)
  expect(body.some(l => l.segs.some(s => s[0] === 'topic:#3fb950'))).toBe(true)
  expect(t.some(l => /Downloads\s+▇▇▇▁▁\s+61% HH1 set/.test(l))).toBe(true)
  expect(alerts.map(flat).some(l => /2 guard deny\(s\)/.test(l))).toBe(true)
  expect(flat(foot)).toContain('subagents $32.90 · all $167')
  expect(t.some(l => /overmind|OVERMIND/.test(l))).toBe(false)
})

test('compose: model warnings, a strategist failure, headless coordinator, a quiet spinner-free idle adjutant', () => {
  const a = distilAgents(agentsDoc({ working: [
    row({ id: 'c8e08fa2', title: '* ADJ - t', role: 'ADJ', model: 'sonnet-5-5', state: 'idle' }),
    row({ id: 'bbbbbbbb', title: '* COORD - x', model: 'opus-5-5' }),
  ] }))!
  const i = inputs('c8e08fa2', a)
  i.b.strategist = { mode: 'reconcile', ok: false, rc: 3, lastRun: '2026-10-25T22:32:00-05:00' }
  const out = compose(i)
  expect(out.alerts.map(flat).join('\n')).toMatch(/Adjutant is on sonnet-5-5/)
  expect(out.alerts.map(flat).join('\n')).toMatch(/Coordinator is on opus-5-5/)
  expect(out.body.map(flat).join('\n')).toContain('✖ rc 3')
  expect(flat(out.body[0]!).startsWith('  ADJUTANT')).toBe(true)
  const headless = compose(inputs('c8e08fa2', distilAgents(agentsDoc({ working: [row({ id: 'c8e08fa2', title: '* ADJ - t', role: 'ADJ' })] }))))
  expect(headless.body.map(flat).join('\n')).toMatch(/coordinator · headless · 1 awaiting a view · last \d\d:\d\d/)
  const quiet = compose(inputs('c8e08fa2', distilAgents(agentsDoc({ working: [row({ id: 'c8e08fa2', title: '* ADJ - t', role: 'ADJ', idle_min: 15, subagents: [{ type: 'scout', label: 'S', running_min: 15 }] })] }))))
  expect(quiet.body.map(flat).join('\n')).toContain('◌ scout S quiet 15m')
})

test('compose, overmind session: roles row, gates and golden, review counters, another MIND live', () => {
  const a = distilAgents(agentsDoc({ working: [
    row({ id: 'dddddddd', title: '* MIND - kit alignment', role: 'MIND', state: 'busy' }),
    row({ id: 'ffffffff', title: '* MIND - other', role: 'MIND', idle_min: 5 }),
    row({ id: 'c8e08fa2', title: '* ADJ - t', role: 'ADJ', usd: 2 }),
  ] }))!
  const { body, alerts } = compose(inputs('dddddddd', a))
  const t = body.map(flat)
  expect(t[0]).toContain('OVERMIND · work alignment · ctx 169K/150K')
  expect(t[1]).toContain('adjutant idle $2.00 · coordinator — $0.56 · strategist — $5.11')
  expect(t[2]).toContain('gates 230/230 gate cases match · golden 16/16 at 23:01')
  expect(t[3]).toContain('last 2026-10-25 · debriefs since 2 · drift since: hook-ask 22 · hook-block 10 · classifier-deny 1 · waived 1')
  expect(alerts.map(flat).join('\n')).toContain('another MIND session is live')
  expect(t.some(l => /ADJUTANT|pipelines|your three/.test(l))).toBe(false)
  const alone = compose(inputs('dddddddd', distilAgents(agentsDoc({ working: [row({ id: 'dddddddd', title: '* MIND - x', role: 'MIND' })] }))))
  expect(alone.alerts.map(flat).join('\n')).not.toContain('another MIND')
  const noReview = compose({ ...inputs('dddddddd', a), b: { ...full(), review: null } })
  expect(noReview.body.map(flat)[2]).toBe('    gates — · golden —')
})

test('compose: other role and unknown sid draw one dim line; no agents.json degrades to the adjutant board', () => {
  const other = compose(inputs('eeeeeeee'))
  expect(other.body.length).toBe(1)
  expect(flat(other.body[0]!)).toContain('this is a session session')
  const unknown = compose(inputs('99999999'))
  expect(unknown.body.length).toBe(1)
  expect(flat(unknown.body[0]!)).toContain('not in the agents list yet')
  const noAgents = compose(inputs('c8e08fa2', null))
  expect(flat(noAgents.body[0]!)).toContain('ADJUTANT · — · 0 tasks · ctx 169K/150K')
  expect(flat(noAgents.foot)).not.toContain('subagents $')
})

test('compose: a row wider than the band is cut with an ellipsis and keeps the uncut text for the hover card', () => {
  const { body } = compose(inputs('c8e08fa2', undefined, { width: 60 }))
  expect(flat(body[0]!).length).toBeLessThanOrEqual(61)
  expect(flat(body[0]!).endsWith('…')).toBe(true)
  expect(body[0]?.full).toContain('today ≈$3.79')
  expect(body[1]?.full).toBeUndefined() // a short row has no hover card
})

test('alarms: a guard deny count is a warn row', () => {
  const b = full()
  expect(alarms(b, 4_000_000_000_000).map(a => a[1]).join()).toContain('2 guard deny(s)')
  expect(alarms({ ...b, recentDenies: 0 }, 4_000_000_000_000).map(a => a[1]).join()).not.toContain('guard deny')
})

test('mounted: an ADJ session draws the adjutant board with the hover card on a cut row, a MIND session the overmind board', async ($, on) => {
  const w = world(on, sample({ review: reviewDoc, alarms: { recent_denies: 0 } }))
  extra.agents = JSON.stringify(agentsDoc())
  extra.pipes = JSON.stringify(pipesDoc)
  extra.sid = 'c8e08fa2-1111'
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  expect(w.fetched.some(u => u.endsWith('/agents.json'))).toBe(true)
  expect(w.fetched.some(u => u.endsWith('/pipelines.json'))).toBe(true)
  let ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'terminal', ...BAND, props: { ...BAND.props, bodyColumns: 50 } })
  expect(await ui.find({ type: 'Text', text: /ADJUTANT/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /today ≈\$3\.79/ })).toBeDefined() // the hover card holds the uncut row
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

// ---- 80-adjutant-mod r2: separate blocks, the live conversion rows ----
const convDoc = { groups: [{ id: 'romm', title: 'RomM', items: [
  { kind: 'downloads', title: 'Downloads · qBittorrent (manual)', status: 'ok', rows: [{ text: 'GDI done', pct: 100, tone: 'ok' }, { text: 'Sony HH1 set', pct: 61, tone: 'ok' }] },
  { kind: 'convert', title: 'Conversion · romm-convert-20261026', status: 'ok', rows: [
    { text: 'HH1 · 459/627 · 420 new · 38 had · 1 dup · 1 fail · 42 demos skipped · last: Rocky Balboa · ETA 13:50', pct: 73.2, tone: 'warn' },
    { text: 'C1 · queued (after HH1)', pct: 0, tone: 'k' }] },
  { kind: 'library', title: 'Library · RomM', status: 'ok', rows: [{ text: 'hh2 2534/2534 files · matched 2534 (100%)', pct: 100, tone: 'ok' }, { text: 'hh1 2/461 in RomM · converting, scan after', pct: 0.4, tone: 'k' }, { text: 'C1 · not in RomM yet · queued', pct: 0, tone: 'k' }] },
  { kind: 'scan', title: 'Scan · RomM', status: 'ok', rows: [{ text: 'scan: idle', pct: null, tone: 'k' }] },
  { kind: 'jobs', title: 'Jobs in flight · 40-romm*', status: 'ok', rows: [{ text: '40-romm · REOPENED', pct: null, tone: 'ok' }] },
] }] }

test('compose: every block has its own heading row and one item per line; conversion leads the pipelines and outranks a finished download', () => {
  const { body } = composeRaw(inputs('c8e08fa2', undefined, { width: 170, p: distilPipes(convDoc) }))
  const t = body.map(flat)
  const heads = t.filter(l => l.startsWith('── ')).map(l => l.replace(/[ ─]+$/, ''))
  expect(heads).toEqual(['── Agents', '── Your three', '── Pipelines · RomM'])
  expect(body.filter(l => flat(l).startsWith('── ')).map(l => l.segs[1]![0])).toEqual(['h:agents', 'h:three', 'h:pipes'])
  const at = t.findIndex(l => l.startsWith('── Pipelines'))
  const pipe = t.slice(at + 1)
  expect(pipe[0]).toMatch(/^ {2}Conversion ▇▇▇▇▁ {2}73% HH1 · 459\/627 .* ETA 13:50$/)
  expect(pipe[1]).toMatch(/^ {13}▁▁▁▁▁ {3}0% C1 · queued \(after HH1\)$/)
  expect(pipe[2]).toMatch(/^ {2}Downloads {2}▇▇▇▁▁ {2}61% Sony HH1 set$/)          // the 100% download is not a band line
  expect(pipe.some(l => /Library\s+.*hh1 2\/461 in RomM · converting, scan after/.test(l))).toBe(true)
  expect(pipe.some(l => /scan: idle|Jobs|40-romm/.test(l))).toBe(false)
  expect(t.every(l => !/ · .* · .* · .* · .* · .*Conversion/.test(l))).toBe(true)  // no run-on line mixing blocks
})

test('compose: a short band collapses each block to its heading and the most important lines, conversion first', () => {
  const { body } = composeRaw(inputs('c8e08fa2', undefined, { width: 170, p: distilPipes(convDoc), rows: 12 }))
  const t = body.map(flat)
  expect(body.length).toBeLessThanOrEqual(10)                                          // 12 rows - alerts heading/rows - foot
  expect(t.filter(l => l.startsWith('── ')).length).toBe(3)                           // all three headings survive
  expect(t.some(l => /Conversion .*HH1 · 459\/627/.test(l))).toBe(true)
  expect(t.some(l => /Downloads/.test(l))).toBe(false)
})

test('compose: an unavailable pipeline item is one warn line; alarms get a heading of their own', () => {
  const doc = { groups: [{ id: 'romm', title: 'RomM', items: [{ kind: 'scan', title: 'Scan · RomM', status: 'unavailable', error: 'timeout', rows: [] }] }] }
  const { body, alerts } = composeRaw(inputs('c8e08fa2', undefined, { width: 170, p: distilPipes(doc) }))
  expect(body.map(flat).some(l => /Scan\s+▲ Scan · RomM unavailable \(timeout\)/.test(l))).toBe(true)
  expect(flat(alerts[0]!)).toBe('Alarms')
})

test('the /board pane draws pipelines as headed blocks with one sub-heading per item and the conversion rows', async ($, on) => {
  world(on)
  extra.pipes = JSON.stringify(convDoc)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'desktop', ...PANE })
  expect(await ui.find({ type: 'Text', text: /Pipelines · RomM/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /Conversion/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /C1 · queued \(after HH1\)/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /40-romm · REOPENED/ })).toBeDefined()   // the pane shows everything the band collapses
  expect(await ui.find({ type: 'Text', text: /Alarms/ })).toBeDefined()
  await ui.unmount()
  extra.pipes = null
})

test('the mounted band shows the conversion row under its own Pipelines heading', async ($, on) => {
  world(on, sample({ review: reviewDoc, alarms: { recent_denies: 0 } }))
  extra.agents = JSON.stringify(agentsDoc())
  extra.pipes = JSON.stringify(convDoc)
  extra.sid = 'c8e08fa2-1111'
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ plugin: 'adjutant-board', surface: 'terminal', ...BAND })
  expect(await ui.find({ type: 'Text', text: /Pipelines · RomM/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /HH1 · 459\/627/ })).toBeDefined()
  await ui.unmount()
  extra.agents = null; extra.pipes = null; extra.sid = 'c8e08fa2-0000'
})
