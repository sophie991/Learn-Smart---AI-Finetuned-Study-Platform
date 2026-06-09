import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuthStore } from '../store/authStore'
import { formatApiError } from '../services/api'

export default function Register() {
  const [username, setUsername] = useState('')
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const register = useAuthStore((s) => s.register)
  const navigate = useNavigate()

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    if (password !== confirm) {
      setError('Passwords do not match')
      return
    }
    try {
      await register(username, password, name)
      navigate('/login', { state: { registered: true, username: username.trim() } })
    } catch (err: unknown) {
      setError(formatApiError(err, 'Registration failed'))
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-notion-hover p-4">
      <form onSubmit={submit} className="bg-white p-8 rounded-xl shadow-sm border border-notion-border w-full max-w-md space-y-4">
        <h1 className="text-2xl font-bold text-notion-primary">Create account</h1>
        <p className="text-gray-500 text-sm">After signing up, go to the login page to sign in.</p>
        {error && <p className="text-red-500 text-sm">{error}</p>}
        <input
          placeholder="Username (3–32 characters)"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          autoComplete="username"
          className="w-full border border-notion-border rounded-lg px-4 py-2.5"
          required
          minLength={3}
          maxLength={32}
        />
        <input
          placeholder="Display name (optional)"
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="w-full border border-notion-border rounded-lg px-4 py-2.5"
        />
        <input
          type="password"
          placeholder="Password (at least 6 characters)"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="new-password"
          className="w-full border border-notion-border rounded-lg px-4 py-2.5"
          required
          minLength={6}
        />
        <input
          type="password"
          placeholder="Confirm password"
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          autoComplete="new-password"
          className="w-full border border-notion-border rounded-lg px-4 py-2.5"
          required
          minLength={6}
        />
        <button type="submit" className="w-full bg-notion-primary text-white py-2.5 rounded-lg font-semibold">
          Sign up
        </button>
        <p className="text-center text-sm"><Link to="/login" className="text-notion-primary">Already have an account? Sign in</Link></p>
      </form>
    </div>
  )
}
