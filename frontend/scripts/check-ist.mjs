// node --experimental-strip-types scripts/check-ist.mjs
import assert from 'node:assert/strict'
import { toIST } from '../src/api/ist.ts'
const out = JSON.parse(toIST(JSON.stringify({ created_at: '2026-12-23T03:16:00.123456', late: '2026-12-31T20:00:00', po_date: '2026-12-23',
  aware: '2026-12-23T03:16:00+00:00', eta: '2026-12-23T03:16:00', planned_end: '2026-12-23T08:00:00', note: 'x', spaced: '2026-12-23 03:16:00.598699' })))
assert.deepEqual(out, { created_at: '2026-12-23T08:46:00', late: '2027-01-01T01:30:00', po_date: '2026-12-23',
  aware: '2026-12-23T03:16:00+00:00', eta: '2026-12-23T03:16:00', planned_end: '2026-12-23T08:00:00', note: 'x', spaced: '2026-12-23 08:46:00' })
console.log('ist OK')
