import type { Register } from 'claude-code'

// Claude Code writes the main thread's prompt cache with the 1-hour TTL. The first request after it lapses
// rewrites the whole context at 2x input; a request while it is warm reads it at 0.025x (Fable) to 0.05x (Opus)
// and resets the clock. Closing a session costs nothing: the rewrite is paid by whatever turn comes next.
// So: warn at 45 min idle; at 50 min either close out (nothing will wake the session) or ping (a background
// task or session cron will wake it, and that wake would otherwise land on a cold cache).
const MIN = 60_000
const WARN_MS = 45 * MIN
const ACT_MS = 50 * MIN
const MAX_PINGS = 3 // a task that never finishes would otherwise be kept alive forever; 3 pings ≈ 3h

const CLOSE_OUT = [
  '[idle-cache guard] This session has been idle 50 min; its prompt cache expires at 60, after which the next turn',
  're-writes the whole context at 2x input. Close out now while the cache is warm: commit what is done, update the',
  'spec Status line and Log entry for anything you touched, name anything left in flight, and stop.',
  'Do not start new work.',
].join(' ')
const PING = '[idle-cache guard] Keep-alive while background work runs. Reply with the single word "waiting"; take no other action.'

let timers: { cancel: () => void }[] = []
let pings = 0
let closedOut = false

const clear = () => { timers.forEach(t => t.cancel()); timers = [] }

export const register: Register = on => {
  on('prompt.submit', ($, e, next) => {
    clear()
    if (e.origin?.kind !== 'plugin') { pings = 0; closedOut = false } // a real wake resets the budget
    $.ui.status(undefined)
    return next(e)
  })

  on('classic.Stop', ($, e, next) => {
    clear()
    const waking = (e.background_tasks ?? []).length + (e.session_crons ?? []).length
    if (closedOut && !waking) return next(e) // already closed out; only a real prompt re-arms

    timers.push($.clock.after(WARN_MS, () => {
      const what = waking ? (pings < MAX_PINGS ? 'keep-alive ping' : 'nothing (ping budget spent)') : 'auto close-out'
      const msg = `Idle 45 min: prompt cache expires in ~15 min. ${what} at 50.`
      $.ui.status(msg)
      $.ui.toast(msg, { timeoutMs: 60_000 })
    }))

    timers.push($.clock.after(ACT_MS, () => {
      $.ui.status(undefined)
      if (waking && pings >= MAX_PINGS) return
      if (waking) { pings++; $.prompt.submit({ text: PING }).catch(() => {}) }
      else { closedOut = true; $.prompt.submit({ text: CLOSE_OUT }).catch(() => {}) }
    }))
    return next(e)
  })
}
