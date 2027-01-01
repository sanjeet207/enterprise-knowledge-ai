import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it } from 'vitest'
import Admin from './Admin'
import { fakeServer, reply } from '../test/server'

afterEach(cleanup)
const me = { email: 'admin@acme.test', level: 1, is_admin: true }
const people = [
  { id: 'u1', email: 'admin@acme.test', level: 1, is_admin: true, is_active: true },
  { id: 'u2', email: 'asha@acme.test', level: 1, is_admin: false, is_active: true },
]
const routes = {
  'GET /admin/users': { users: people },
  'GET /admin/teams': { teams: [{ id: 't1', name: 'Titan', members: [] }] },
  'GET /admin/events': { events: [] },
  'GET /admin/access-requests?status=all': { requests: [] },
}

describe('Admin', () => {
  it('shows why someone could not be added to a team', async () => {
    const calls = fakeServer({ ...routes, 'POST /admin/teams/t1/members': () => reply(403, { detail: 'Ask another administrator to do this.' }) })
    render(<Admin me={me} />)
    await userEvent.selectOptions(await screen.findByLabelText('Person to add'), 'u2')
    await userEvent.click(screen.getByRole('button', { name: 'Add member' }))
    expect(await screen.findByText('Ask another administrator to do this.')).toBeTruthy()
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ user_id: 'u2' })
  })

  it('adds a single-sign-on-only person when the password is empty', async () => {
    const calls = fakeServer({ ...routes, 'POST /admin/users': { id: 'u3' } })
    render(<Admin me={me} />)
    await userEvent.type(screen.getByLabelText('Email'), 'new@acme.test')
    await userEvent.click(screen.getByRole('button', { name: 'Add person' }))
    expect(await screen.findByText('Person added.')).toBeTruthy()
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ email: 'new@acme.test', password: null, level: 1, is_admin: false })
  })
})
