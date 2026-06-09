import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useChatPanelStore } from '../../store/chatPanelStore'
import ContextMenu, { ContextMenuItem } from '../common/ContextMenu'
import { courseApi } from '../../services/api'
import { useState } from 'react'

const ICONS = ['📘', '📗', '📙', '📕', '📓', '💻', '🔬', '🎨']

function courseLabel(c: { title: string; short_name?: string; display_name?: string }) {
  return c.short_name || c.display_name || c.title
}

interface Props {
  courses: { id: number; title: string; short_name?: string; display_name?: string }[]
  mode?: 'default' | 'chat' | 'quiz'
  quizHistory?: { quiz_id: number; title: string; best_score?: number; question_count?: number }[]
  onNewQuiz?: () => void
  onQuizSelect?: (id: number) => void
  onAddCourse?: () => void
  onCoursesChange?: () => void
  mobileOpen?: boolean
  onClose?: () => void
}

export default function Sidebar({
  courses, mode = 'default', quizHistory = [],
  onNewQuiz, onQuizSelect, onAddCourse, onCoursesChange, mobileOpen, onClose,
}: Props) {
  const loc = useLocation()
  const navigate = useNavigate()
  const toggleChat = useChatPanelStore((s) => s.toggle)
  const [menu, setMenu] = useState<{ x: number; y: number; items: ContextMenuItem[] } | null>(null)

  const base = (
    <aside className={`
      w-64 lg:w-[16.666%] min-w-[220px] bg-notion-hover border-r border-notion-border
      flex flex-col h-full shrink-0
      fixed lg:static inset-y-0 left-0 z-40 transform transition-transform duration-200
      ${mobileOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'}
    `}>
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      <div className="p-4 font-bold text-notion-primary text-lg">AI Study OS</div>

      {mode === 'quiz' ? (
        <>
          <div className="px-4 text-xs font-semibold text-gray-500 uppercase">Quiz History</div>
          <div className="flex-1 overflow-y-auto px-2 py-2 space-y-1">
            {quizHistory.length === 0 && <p className="px-3 text-sm text-gray-400">No quizzes yet</p>}
            {quizHistory.map((q) => (
              <button key={q.quiz_id} onClick={() => onQuizSelect?.(q.quiz_id)}
                className="w-full text-left px-3 py-2 rounded-lg hover:bg-white text-sm">
                📋 {q.title}
                {q.best_score != null && <span className="text-gray-400"> — {q.best_score}/{q.question_count}</span>}
              </button>
            ))}
          </div>
          <button onClick={onNewQuiz}
            className="m-4 py-3 bg-notion-primary text-white rounded-lg font-semibold hover:opacity-90">
            + New Quiz
          </button>
        </>
      ) : (
        <>
          <div className="px-4 text-xs font-semibold text-gray-500 uppercase">Courses</div>
          <div className="flex-1 overflow-y-auto px-2 py-2 space-y-0.5">
            {courses.map((c, i) => (
              <Link key={c.id} to={`/course/${c.id}`} onClick={onClose}
                onContextMenu={(e) => {
                  e.preventDefault()
                  setMenu({
                    x: e.clientX,
                    y: e.clientY,
                    items: [
                      {
                        label: 'Rename',
                        onClick: () => {
                          const next = window.prompt('New display name', courseLabel(c))
                          if (!next?.trim()) return
                          courseApi.update(c.id, { title: next.trim(), short_name: next.trim() })
                            .then(() => onCoursesChange?.())
                            .catch((err) => window.alert(String(err?.response?.data?.detail || err?.message || 'Rename failed')))
                        },
                      },
                      {
                        label: 'Delete',
                        danger: true,
                        onClick: async () => {
                          if (!window.confirm(`Delete "${courseLabel(c)}"?`)) return
                          await courseApi.remove(c.id)
                          onCoursesChange?.()
                          if (loc.pathname.includes(`/course/${c.id}`)) navigate('/dashboard')
                        },
                      },
                    ],
                  })
                }}
                className={`block px-3 py-2.5 rounded-lg text-sm hover:bg-white hover:underline
                  ${loc.pathname === `/course/${c.id}` ? 'bg-purple-50 text-notion-primary font-medium' : ''}`}>
                {ICONS[i % ICONS.length]} {courseLabel(c)}
              </Link>
            ))}
          </div>
          <button onClick={onAddCourse}
            className="mx-4 mb-2 py-2.5 border-2 border-dashed border-notion-primary/40 rounded-lg text-sm hover:bg-purple-50 text-notion-primary font-medium">
            + Add Course
          </button>
          {mode === 'chat' ? (
            <Link to="/dashboard" onClick={onClose}
              className="m-4 py-3 border border-notion-border rounded-lg text-center font-medium hover:bg-white block">
              🗓️ Dashboard
            </Link>
          ) : (
            <div className="m-4 space-y-2">
              <Link to="/mistakes" onClick={onClose}
                className={`block py-2.5 border border-notion-border rounded-lg text-center text-sm font-medium hover:bg-white
                  ${loc.pathname === '/mistakes' ? 'bg-purple-50 text-notion-primary' : ''}`}>
                📕 Mistakes
              </Link>
              <button
                type="button"
                onClick={() => { toggleChat(); onClose?.() }}
                className="w-full py-3 bg-notion-primary text-white rounded-xl font-semibold text-center hover:opacity-90">
                💬 AI Chat
              </button>
            </div>
          )}
        </>
      )}
    </aside>
  )
  return base
}
