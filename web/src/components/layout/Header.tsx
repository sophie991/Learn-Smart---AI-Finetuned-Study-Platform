import { useAuthStore } from '../../store/authStore'

interface Props {
  title?: string
  onMenuClick?: () => void
  backTo?: string
  backLabel?: string
  children?: React.ReactNode
}

export default function Header({ title, onMenuClick, children }: Props) {
  const { user, logout } = useAuthStore()

  return (
    <header className="h-14 border-b border-notion-border bg-white flex items-center px-4 gap-4 shrink-0">
      <button className="lg:hidden text-xl" onClick={onMenuClick}>☰</button>
      <h1 className="font-semibold text-lg flex-1">{title || 'AI Study OS'}</h1>
      {children}
      <span className="text-sm text-gray-500 hidden sm:inline">👤 {user?.name || user?.username}</span>
      <button onClick={logout} className="text-sm text-gray-500 hover:text-red-500">Sign out</button>
    </header>
  )
}
