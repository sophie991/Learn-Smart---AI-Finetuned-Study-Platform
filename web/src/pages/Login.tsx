import { useState } from 'react'
import { Link, useNavigate, useLocation } from 'react-router-dom'
import { useAuthStore } from '../store/authStore'
import { formatApiError } from '../services/api'

export default function Login() {
  const location = useLocation()
  const registered = (location.state as { registered?: boolean; username?: string } | null)?.registered
  const presetUser = (location.state as { username?: string } | null)?.username
  const [username, setUsername] = useState(presetUser || '')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const login = useAuthStore((s) => s.login)
  const navigate = useNavigate()
  const from = (location.state as { from?: string } | null)?.from || '/dashboard'

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    try {
      await login(username, password)
      navigate(from, { replace: true })
    } catch (err: unknown) {
      setError(formatApiError(err, 'Invalid username or password'))
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-notion-hover p-4">
      <form onSubmit={submit} className="bg-white p-8 rounded-xl shadow-sm border border-notion-border w-full max-w-md space-y-4">
        <h1 className="text-2xl font-bold text-notion-primary">AI Study OS</h1>
        <p className="text-gray-500 text-sm">Sign in to your study space</p>
        {registered && <p className="text-green-600 text-sm">Registration successful. Please sign in.</p>}
        {error && <p className="text-red-500 text-sm">{error}</p>}
        <input
          type="text"
          placeholder="Username"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          autoComplete="username"
          className="w-full border border-notion-border rounded-lg px-4 py-2.5"
          required
        />
        <input
          type="password"
          placeholder="Password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="current-password"
          className="w-full border border-notion-border rounded-lg px-4 py-2.5"
          required
        />
        <button type="submit" className="w-full bg-notion-primary text-white py-2.5 rounded-lg font-semibold hover:opacity-90">
          Sign in
        </button>
        <p className="text-center text-sm text-gray-500">
          Don&apos;t have an account? <Link to="/register" className="text-notion-primary">Sign up</Link>
        </p>
      </form>
    </div>
  )
}
