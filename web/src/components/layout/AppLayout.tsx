import { useEffect, useState } from 'react'
import Sidebar from './Sidebar'
import Header from './Header'
import SharedChatPanel from '../chat/SharedChatPanel'
import SyllabusDropzone from '../course/SyllabusDropzone'
import { courseApi } from '../../services/api'

interface Props {
  title?: string
  sidebarMode?: 'default' | 'chat' | 'quiz'
  courses: { id: number; title: string; short_name?: string; display_name?: string }[]
  quizHistory?: { quiz_id: number; title: string; best_score?: number; question_count?: number }[]
  onNewQuiz?: () => void
  onQuizSelect?: (id: number) => void
  onAddCourse?: () => void
  onCoursesChange?: () => void
  headerExtra?: React.ReactNode
  children: React.ReactNode
}

export default function AppLayout({
  title, sidebarMode, courses: coursesProp, quizHistory, onNewQuiz, onQuizSelect, onAddCourse, onCoursesChange, headerExtra, children,
}: Props) {
  const [mobileOpen, setMobileOpen] = useState(false)
  const [showAddCourse, setShowAddCourse] = useState(false)
  const [courses, setCourses] = useState(coursesProp)

  useEffect(() => {
    setCourses(coursesProp)
  }, [coursesProp])

  const refreshCourses = () => {
    courseApi.list().then((r) => setCourses(r.data)).catch(() => {})
    onCoursesChange?.()
  }

  const handleAddCourse = onAddCourse ?? (() => setShowAddCourse(true))

  return (
    <div className="h-screen flex flex-col">
      {showAddCourse && (
        <SyllabusDropzone
          onSuccess={() => {
            setShowAddCourse(false)
            refreshCourses()
          }}
          onClose={() => setShowAddCourse(false)}
        />
      )}
      <Header title={title} onMenuClick={() => setMobileOpen(!mobileOpen)}>
        {headerExtra}
      </Header>
      <div className="flex flex-1 overflow-hidden relative">
        {mobileOpen && (
          <div className="fixed inset-0 bg-black/30 z-30 lg:hidden" onClick={() => setMobileOpen(false)} />
        )}
        <Sidebar
          courses={courses} mode={sidebarMode} quizHistory={quizHistory}
          onNewQuiz={onNewQuiz} onQuizSelect={onQuizSelect} onAddCourse={handleAddCourse} onCoursesChange={refreshCourses}
          mobileOpen={mobileOpen} onClose={() => setMobileOpen(false)}
        />
        <main className="flex-1 overflow-y-auto bg-notion-bg">{children}</main>
        <SharedChatPanel />
      </div>
    </div>
  )
}
