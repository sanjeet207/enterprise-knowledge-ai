import { useState, type FormEvent } from 'react'
import { errText, send } from '../lib/api'
import type { Me } from '../lib/types'

/** Deletes the person's conversations and reports. Confirmed with their password, or with their email after single sign-on. */
export default function EraseData({ me, onErased, onClose }: { me: Me; onErased: () => void; onClose: () => void }) {
  const byPassword = me.has_password !== false
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [done, setDone] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!byPassword && value.trim().toLowerCase() !== me.email.toLowerCase()) { setError('That is not your email address.'); return }
    setBusy(true); setError('')
    try {
      const res = await send('/me/erase', 'POST', byPassword ? { password: value } : { confirm_email: value.trim() })
      if (!res.ok) { setError(await errText(res)); return }
      setDone(true)
      onErased()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Network error.')
    } finally {
      setBusy(false)
    }
  }

  if (done) {
    return (
      <div className="card gap" style={{ maxWidth: 420, margin: '16px auto' }}>
        <h2>Your data was erased</h2>
        <p role="status">Your conversations and research reports are deleted, and your questions are removed from the audit log.</p>
        <span className="actions"><button type="button" className="primary" onClick={onClose}>Close</button></span>
      </div>
    )
  }

  return (
    <form className="card gap" onSubmit={submit} style={{ maxWidth: 420, margin: '16px auto' }}>
      <h2>Erase my data</h2>
      <p>This deletes your conversations and research reports, and removes your questions from the audit log. It cannot be undone. Your account and the documents you uploaded stay.</p>
      <p className="muted small">To keep a copy, choose “Download my data” first.</p>
      <label htmlFor="er-confirm">{byPassword ? 'Your password' : `Type ${me.email} to confirm`}</label>
      <input
        id="er-confirm" type={byPassword ? 'password' : 'email'} autoComplete={byPassword ? 'current-password' : 'off'}
        required maxLength={byPassword ? 128 : 254} value={value} onChange={(e) => setValue(e.target.value)}
      />
      {error && <span className="error" role="alert">{error}</span>}
      <span className="actions">
        <button type="submit" className="primary" disabled={busy}>{busy ? 'Erasing…' : 'Erase my data'}</button>
        <button type="button" className="link" onClick={onClose}>Cancel</button>
      </span>
    </form>
  )
}
