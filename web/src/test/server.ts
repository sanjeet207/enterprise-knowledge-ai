import { vi } from 'vitest'

export interface Call { method: string; path: string; body: unknown; auth: string | null }
type Answer = unknown | ((call: Call) => Response)

export const reply = (status: number, body: unknown): Response => new Response(JSON.stringify(body), { status })

/** Stands in for the server: "METHOD /path" to a JSON answer, or a function for anything else. Unknown paths give 404. */
export function fakeServer(routes: Record<string, Answer>): Call[] {
  const calls: Call[] = []
  vi.stubGlobal('fetch', async (path: string, opts: RequestInit = {}) => {
    const body = typeof opts.body === 'string' ? JSON.parse(opts.body) as unknown : opts.body
    const call = { method: opts.method ?? 'GET', path, body, auth: new Headers(opts.headers).get('Authorization') }
    calls.push(call)
    const answer = routes[`${call.method} ${path}`]
    if (answer === undefined) return reply(404, { detail: 'Not found' })
    return typeof answer === 'function' ? (answer as (c: Call) => Response)(call) : reply(200, answer)
  })
  return calls
}
