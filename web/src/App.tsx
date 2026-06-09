import { useEffect } from 'react'
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom'
import { useAuthStore } from './store/authStore'
import Login from './pages/Login'
import Register from './pages/Register'
import Dashboard from './pages/Dashboard'
import MaterialHubPage from './pages/MaterialHubPage'
import MaterialArtifactPage from './pages/MaterialArtifactPage'
import MaterialSourcePage from './pages/MaterialSourcePage'
import CoursePage from './pages/CoursePage'
import QuizPage from './pages/QuizPage'
import MistakeNotebookPage from './pages/MistakeNotebookPage'

function PrivateRoute({ children }: { children: React.ReactNode }) {
  const user = useAuthStore((s) => s.user)
  const loading = useAuthStore((s) => s.loading)
  const initialized = useAuthStore((s) => s.initialized)
  const location = useLocation()

  if (!initialized || loading) {
    return <div className="h-screen flex items-center justify-center">Loading...</div>
  }
  if (!user) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />
  }
  return <>{children}</>
}

function GuestRoute({ children }: { children: React.ReactNode }) {
  const user = useAuthStore((s) => s.user)
  const loading = useAuthStore((s) => s.loading)
  const initialized = useAuthStore((s) => s.initialized)

  if (!initialized || loading) {
    return <div className="h-screen flex items-center justify-center">Loading...</div>
  }
  if (user) return <Navigate to="/dashboard" replace />
  return <>{children}</>
}

export default function App() {
  const fetchMe = useAuthStore((s) => s.fetchMe)

  useEffect(() => { fetchMe() }, [fetchMe])

  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<GuestRoute><Login /></GuestRoute>} />
        <Route path="/register" element={<GuestRoute><Register /></GuestRoute>} />
        <Route path="/dashboard" element={<PrivateRoute><Dashboard /></PrivateRoute>} />
        <Route path="/course/:courseId" element={<PrivateRoute><CoursePage /></PrivateRoute>} />
        <Route path="/course/:courseId/material/:fileId" element={<PrivateRoute><MaterialHubPage /></PrivateRoute>} />
        <Route path="/course/:courseId/material/:fileId/source" element={<PrivateRoute><MaterialSourcePage /></PrivateRoute>} />
        <Route path="/course/:courseId/material/:fileId/artifact/:artifactId" element={<PrivateRoute><MaterialArtifactPage /></PrivateRoute>} />
        <Route path="/quiz/:quizId" element={<PrivateRoute><QuizPage /></PrivateRoute>} />
        <Route path="/mistakes" element={<PrivateRoute><MistakeNotebookPage /></PrivateRoute>} />
        <Route path="/" element={<Navigate to="/dashboard" />} />
      </Routes>
    </BrowserRouter>
  )
}
