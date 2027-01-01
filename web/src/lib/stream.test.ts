import { describe, expect, it, vi } from 'vitest'
import { stepLabel, streamAnswer } from './stream'

/** The server's bytes, cut into pieces of the given size as a network would. */
function streamOf(text: string, size: number) {
  const bytes = new TextEncoder().encode(text)
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      for (let i = 0; i < bytes.length; i += size) c.enqueue(bytes.slice(i, i + size))
      c.close()
    },
  })
  vi.stubGlobal('fetch', async () => new Response(body))
}
const event = (name: string, data: unknown) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`

describe('streamAnswer', () => {
  it.each([1, 7, 10_000])('reads steps and the answer in pieces of %i bytes', async (size) => {
    streamOf(event('step', { agent: 'router' }) + event('step', { agent: 'retriever' })
      + event('result', { outcome: 'answered', answer: '₹40 lakh [1]' }), size)
    const steps: string[] = []
    const end = await streamAnswer({}, { onStep: (s) => steps.push(s) })
    expect(steps).toEqual(['router', 'retriever'])
    expect(end).toEqual({ ok: true, reply: { outcome: 'answered', answer: '₹40 lakh [1]' } })
  })

  it('reports an error event, a refused request and a dropped connection', async () => {
    const quiet = { onStep: () => undefined }
    streamOf(event('error', { status: 503, detail: 'model down' }), 50)
    expect(await streamAnswer({}, quiet)).toEqual({ ok: false, status: 503, detail: 'model down' })
    vi.stubGlobal('fetch', async () => new Response('', { status: 429 }))
    expect(await streamAnswer({}, quiet)).toMatchObject({ ok: false, status: 429 })
    streamOf(event('step', { agent: 'router' }), 50)
    expect(await streamAnswer({}, quiet)).toMatchObject({ ok: false, status: 0 })
  })

  it('names unknown steps as they are', () => {
    expect(stepLabel('router')).toBe('Checking it is about the company')
    expect(stepLabel('new-step')).toBe('new-step')
  })
})
