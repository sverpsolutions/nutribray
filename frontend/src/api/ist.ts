// The server stores and returns times as UTC without a zone ("2026-12-23T03:16:00"), which the browser reads as local time.
// Rewrite them to Indian Standard Time in the raw JSON, so every screen (including ones that slice the string) shows IST.
// Skipped: eta (typed by the user) and planned_end (already IST). Values with a zone or date-only values are left alone.
const NAIVE = /"(?!(?:eta|planned_end)")(\w+)":\s*"(\d{4}-\d\d-\d\d)([T ])(\d\d:\d\d:\d\d)(?:\.\d+)?"/g

export const toIST = (json: unknown) =>
  typeof json !== 'string' ? json : json.replace(NAIVE, (_, key, day, sep, time) =>
    `"${key}":"${new Date(Date.parse(`${day}T${time}Z`) + 5.5 * 3600_000).toISOString().slice(0, 19).replace('T', sep)}"`)
