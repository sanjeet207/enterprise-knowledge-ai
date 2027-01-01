import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fakeServer, reply } from './test/server'

const analyst = { email: 'asha@acme.test', level: 1, is_admin: false, has_password: true }
const shared = {
  'GET /auth/config': { sso: false, password: true },
  'POST /auth/login': { access_token: 't1' },
  'GET /chat/conversations': { conversations: [] },
}

// The address and the saved session are read once when the app loads, so each test loads it afresh.
async function open(hash = '') {
  vi.resetModules()
  window.location.hash = hash
  const { default: App } = await import('./App')
  render(<App />)
}
async function signIn() {
  await userEvent.type(screen.getByLabelText('Work email'), 'asha@acme.test')
  await userEvent.type(screen.getByLabelText('Password'), 'secret')
  await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
}

beforeEach(() => {
  sessionStorage.clear()
  Element.prototype.scrollIntoView = () => undefined  // the test browser has no layout
})
afterEach(cleanup)

describe('App', () => {
  it('signs in and shows an analyst only what they may use', async () => {
    fakeServer({ ...shared, 'GET /auth/me': analyst })
    await open()
    await signIn()
    await screen.findByText('asha@acme.test')
    const tabs = screen.getAllByRole('tab').map((t) => t.textContent)
    expect(tabs).toEqual(['Ask', 'Research', 'Access requests', 'Quality'])
  })

  it('takes the session from single sign-on and removes it from the address', async () => {
    const calls = fakeServer({ ...shared, 'GET /auth/me': { ...analyst, has_password: false } })
    await open('#sso_token=from-sso')
    await screen.findByText('asha@acme.test')
    expect(window.location.hash).toBe('')
    expect(calls.find((c) => c.path === '/auth/me')?.auth).toBe('Bearer from-sso')
    expect(screen.queryByRole('button', { name: 'Change password' })).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Erase my data' }))
    expect(screen.getByLabelText('Type asha@acme.test to confirm')).toBeTruthy()
  })

  it('explains a failed single sign-on', async () => {
    fakeServer(shared)
    await open('#sso_error=1')
    expect(screen.getByRole('alert').textContent).toContain('Single sign-on failed')
  })

  it('makes someone with a temporary password choose their own first', async () => {
    const calls = fakeServer({ ...shared, 'GET /auth/me': { ...analyst, must_change_password: true }, 'POST /me/password': { status: 'changed' } })
    await open()
    await signIn()
    await screen.findByText('Choose your own password')
    expect(screen.queryAllByRole('tab')).toHaveLength(0)
    await userEvent.type(screen.getByLabelText('Current password'), 'temporary-1')
    await userEvent.type(screen.getByLabelText('New password'), 'my-own-pass-1')
    await userEvent.type(screen.getByLabelText('New password again'), 'my-own-pass-2')
    await userEvent.click(screen.getByRole('button', { name: 'Change password' }))
    expect(screen.getByRole('alert').textContent).toContain('not the same')
    await userEvent.clear(screen.getByLabelText('New password again'))
    await userEvent.type(screen.getByLabelText('New password again'), 'my-own-pass-1')
    await userEvent.click(screen.getByRole('button', { name: 'Change password' }))
    await screen.findByLabelText('Work email')
    expect(calls.find((c) => c.path === '/me/password')?.body).toEqual({ current_password: 'temporary-1', new_password: 'my-own-pass-1' })
  })

  it('reloads the conversation list after erasing', async () => {
    let erased = false
    fakeServer({
      ...shared, 'GET /auth/me': analyst,
      'GET /chat/conversations': () => reply(200, { conversations: erased ? [] : [{ id: 'c1', title: 'Leave policy' }] }),
      'POST /me/erase': () => { erased = true; return reply(200, { status: 'erased' }) },
    })
    await open()
    await signIn()
    await screen.findByText('Leave policy')
    await userEvent.click(screen.getByRole('button', { name: 'Erase my data' }))
    await userEvent.type(screen.getByLabelText('Your password'), 'secret')
    await userEvent.click(screen.getAllByRole('button', { name: 'Erase my data' }).at(-1)!)
    await screen.findByText('Your data was erased')
    await waitFor(() => expect(screen.queryByText('Leave policy')).toBeNull())
  })
})
