import { create } from 'zustand'
import { authApi, setUnauthorizedHandler } from '../services/api'

interface User {
  id: number
  username: string
  name: string
}

interface AuthState {
  user: User | null
  loading: boolean
  initialized: boolean
  login: (username: string, password: string) => Promise<void>
  register: (username: string, password: string, name: string) => Promise<void>
  logout: () => void
  fetchMe: () => Promise<void>
}

export const useAuthStore = create<AuthState>((set) => {
  const logout = () => {
    localStorage.removeItem('token')
    set({ user: null })
  }

  setUnauthorizedHandler(() => {
    set({ user: null, initialized: true, loading: false })
  })

  return {
    user: null,
    loading: false,
    initialized: false,

    login: async (username, password) => {
      const { data } = await authApi.login(username, password)
      localStorage.setItem('token', data.access_token)
      const me = await authApi.me()
      set({ user: me.data, initialized: true })
    },

    register: async (username, password, name) => {
      await authApi.register(username, password, name)
    },

    logout,

    fetchMe: async () => {
      if (!localStorage.getItem('token')) {
        set({ user: null, loading: false, initialized: true })
        return
      }
      set({ loading: true })
      try {
        const { data } = await authApi.me()
        set({ user: data, initialized: true })
      } catch {
        localStorage.removeItem('token')
        set({ user: null, initialized: true })
      } finally {
        set({ loading: false })
      }
    },
  }
})
