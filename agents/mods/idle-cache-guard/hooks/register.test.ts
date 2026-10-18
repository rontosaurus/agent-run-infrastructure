import { test, expect, mock } from 'claude-code/testing'

const MIN = 60_000

// the world beneath the plugin: record submitted prompts and notifications, answer nothing else
const world = (on: any) => {
  const clock = mock.clock(on)
  const sent: string[] = []
  const toasts: string[] = []
  on('prompt.submit', (_$: any, e: any) => { sent.push(e.text); return { text: e.text } })
  on('ui.toast', (_$: any, e: any) => { toasts.push(String(e.text ?? e)); return {} })
  on('ui.status', () => ({}))
  on('process.run', () => ({ exitCode: 0, stdout: '', stderr: '' }))
  on('classic.Stop', () => ({}))
  return { clock, sent, toasts }
}
const task = { id: 't1', type: 'subagent', status: 'running', description: 'worker' }

test('idle with nothing in flight: warn at 45, close out at 50, once', async ($, on) => {
  const w = world(on)
  await $.classic.Stop({ stop_hook_active: false, background_tasks: [], session_crons: [] } as any)
  await w.clock.advance(44 * MIN); expect(w.toasts.length).toBe(0)
  await w.clock.advance(1 * MIN); expect(w.toasts[0]).toContain('auto close-out')
  await w.clock.advance(5 * MIN); expect(w.sent.length).toBe(1); expect(w.sent[0]).toContain('Close out now')
  // the close-out turn's own Stop must not arm a second close-out
  await $.classic.Stop({ stop_hook_active: false, background_tasks: [], session_crons: [] } as any)
  await w.clock.advance(60 * MIN); expect(w.sent.length).toBe(1)
})

test('a prompt before 50 cancels the timer', async ($, on) => {
  const w = world(on)
  await $.classic.Stop({ stop_hook_active: false, background_tasks: [], session_crons: [] } as any)
  await w.clock.advance(30 * MIN)
  await $.prompt.submit({ text: 'hi' })
  await w.clock.advance(30 * MIN)
  expect(w.sent).toEqual(['hi'])
})

test('worker in flight: keep-alive pings, capped at 3', async ($, on) => {
  const w = world(on)
  for (let i = 0; i < 5; i++) {
    await $.classic.Stop({ stop_hook_active: false, background_tasks: [task], session_crons: [] } as any)
    await w.clock.advance(50 * MIN)
  }
  const pings = w.sent.filter(s => s.includes('Keep-alive'))
  expect(pings.length).toBe(3)
  expect(w.sent.some(s => s.includes('Close out'))).toBe(false)
})
