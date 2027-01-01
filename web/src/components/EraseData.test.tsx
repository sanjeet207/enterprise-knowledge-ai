import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import EraseData from './EraseData'
import { fakeServer, reply } from '../test/server'

afterEach(cleanup)
const me = { email: 'asha@acme.test', level: 1, is_admin: false }
const erase = () => userEvent.click(screen.getByRole('button', { name: 'Erase my data' }))

describe('EraseData', () => {
  it('asks for the password and confirms what was done', async () => {
    const calls = fakeServer({ 'POST /me/erase': { status: 'erased' } })
    const onErased = vi.fn()
    render(<EraseData me={{ ...me, has_password: true }} onErased={onErased} onClose={() => undefined} />)
    await userEvent.type(screen.getByLabelText('Your password'), 'secret')
    await erase()
    expect(await screen.findByText('Your data was erased')).toBeTruthy()
    expect(calls[0].body).toEqual({ password: 'secret' })
    expect(onErased).toHaveBeenCalledOnce()
  })

  it('asks someone without a password to type their own email', async () => {
    const calls = fakeServer({ 'POST /me/erase': { status: 'erased' } })
    render(<EraseData me={{ ...me, has_password: false }} onErased={() => undefined} onClose={() => undefined} />)
    const field = screen.getByLabelText('Type asha@acme.test to confirm')
    await userEvent.type(field, 'other@acme.test')
    await erase()
    expect(screen.getByRole('alert').textContent).toBe('That is not your email address.')
    expect(calls).toHaveLength(0)
    await userEvent.clear(field)
    await userEvent.type(field, 'Asha@acme.test')
    await erase()
    expect(await screen.findByText('Your data was erased')).toBeTruthy()
    expect(calls[0].body).toEqual({ confirm_email: 'Asha@acme.test' })
  })

  it('shows a refusal and says nothing was erased', async () => {
    fakeServer({ 'POST /me/erase': () => reply(403, { detail: 'Incorrect password' }) })
    const onErased = vi.fn()
    render(<EraseData me={me} onErased={onErased} onClose={() => undefined} />)
    await userEvent.type(screen.getByLabelText('Your password'), 'wrong')
    await erase()
    expect((await screen.findByRole('alert')).textContent).toBe('Incorrect password')
    expect(onErased).not.toHaveBeenCalled()
  })
})
