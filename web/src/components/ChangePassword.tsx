import { useState, type FormEvent } from 'react'
import { errText, send } from '../lib/api'

/** Lets a person replace their own password. The server signs them out everywhere afterwards. */
export default function ChangePassword({ onChanged, onClose, forced = false }: { onChanged: () => void; onClose: () => void; forced?: boolean }) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [again, setAgain] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (next !== again) { setError('The two new passwords are not the same.'); return }
    setBusy(true); setError('')
    try {
      const res = await send('/me/password', 'POST', { current_password: current, new_password: next })
      if (!res.ok) { setError(await errText(res)); setBusy(false); return }
      onChanged()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Network error.')
      setBusy(false)
    }
  }

  return (
    <form className="card gap" onSubmit={submit} style={{ maxWidth: 420, margin: '16px auto' }}>
      <h2>{forced ? 'Choose your own password' : 'Change password'}</h2>
      {forced && <span className="note">An administrator set your current password. Choose a new one to continue.</span>}
      <label htmlFor="cp-current">Current password</label>
      <input id="cp-current" type="password" autoComplete="current-password" required maxLength={128} value={current} onChange={(e) => setCurrent(e.target.value)} />
      <label htmlFor="cp-new">New password</label>
      <input id="cp-new" type="password" autoComplete="new-password" required minLength={10} maxLength={128} value={next} onChange={(e) => setNext(e.target.value)} />
      <label htmlFor="cp-again">New password again</label>
      <input id="cp-again" type="password" autoComplete="new-password" required minLength={10} maxLength={128} value={again} onChange={(e) => setAgain(e.target.value)} />
      {error && <span className="error" role="alert">{error}</span>}
      <span className="actions">
        <button type="submit" className="primary" disabled={busy}>{busy ? 'Saving…' : 'Change password'}</button>
        {!forced && <button type="button" className="link" onClick={onClose}>Cancel</button>}
      </span>
      <span className="note">You will be signed out everywhere and asked to sign in with the new password.</span>
    </form>
  )
}
