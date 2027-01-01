import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, errText, getJson, login, logoutOnServer, send, setExpiredHandler, setToken } from './api'
import { fakeServer, reply } from '../test/server'

afterEach(() => setToken(null))

describe('api', () => {
  it('sends the session token and JSON', async () => {
    const calls = fakeServer({ 'POST /x': {} })
    setToken('t1')
    await send('/x', 'POST', { a: 1 })
    expect(calls[0]).toMatchObject({ auth: 'Bearer t1', body: { a: 1 } })
  })

  it('ends the session when the server no longer accepts it', async () => {
    fakeServer({ 'GET /x': () => reply(401, {}) })
    const expired = vi.fn()
    setExpiredHandler(expired)
    setToken('old')
    await expect(api('/x')).rejects.toThrow('Session expired')
    expect(expired).toHaveBeenCalledOnce()
  })

  it('shows the reason from the server, and a plain message when there is none', async () => {
    expect(await errText(reply(403, { detail: 'Not yours' }))).toBe('Not yours')
    expect(await errText(reply(422, { detail: [{ msg: 'x' }] }))).toBe('Request failed (422).')
    expect(await errText(new Response('<html>', { status: 502 }))).toBe('Request failed (502).')
    fakeServer({ 'GET /x': () => reply(409, { detail: 'Taken' }) })
    await expect(getJson('/x')).rejects.toThrow('Taken')
  })

  it('explains a failed sign-in', async () => {
    fakeServer({ 'POST /auth/login': () => reply(401, {}) })
    await expect(login('a@b.test', 'x')).rejects.toThrow('Incorrect email or password.')
  })

  it('forgets the session on sign-out even when the server cannot be reached', async () => {
    vi.stubGlobal('fetch', () => Promise.reject(new Error('offline')))
    setToken('t1')
    await logoutOnServer()
    expect(sessionStorage.length).toBe(0)
  })
})
