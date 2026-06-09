import axios from 'axios'

const API_URL = import.meta.env.VITE_API_URL || '/api'

export const api = axios.create({ baseURL: API_URL, timeout: 300000 })

let onUnauthorized: (() => void) | null = null

export function setUnauthorizedHandler(handler: () => void) {
  onUnauthorized = handler
}

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('token')
      onUnauthorized?.()
    }
    return Promise.reject(error)
  },
)

export const authApi = {
  login: (username: string, password: string) =>
    api.post('/auth/login', { username, password }),
  register: (username: string, password: string, name: string) =>
    api.post('/auth/register', { username, password, name }),
  me: () => api.get('/auth/me'),
  logout: () => api.post('/auth/logout'),
}

export const courseApi = {
  list: () => api.get('/courses'),
  create: (data: { title: string; syllabus: string; professor?: string; credits?: number; semester_start_date?: string }) =>
    api.post('/courses', data),
  update: (id: number, data: { semester_start_date?: string; title?: string; short_name?: string }) =>
    api.patch(`/courses/${id}`, data),
  get: (id: number) => api.get(`/courses/${id}`),
  weeklyContent: (id: number) => api.get(`/courses/${id}/weekly-content`),
  refreshVideos: (id: number, week: number) =>
    api.post(`/courses/${id}/generate-video-recommendations`, { week_number: week }),
  parseSyllabus: (file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    return api.post('/courses/parse-syllabus', fd)
  },
  remove: (id: number) => api.delete(`/courses/${id}`),
}

export const calendarApi = {
  events: () => api.get('/calendar/events'),
  update: (id: string, data: { title?: string; due_date?: string; type?: string; course_id?: number }) =>
    api.put(`/calendar/events/${id}`, data),
  create: (data: { title: string; due_date: string; type?: string; course_id?: number; description?: string }) =>
    api.post('/calendar/events', data),
  remove: (id: string) => api.delete(`/calendar/events/${id}`),
  aiAdjustReviews: (prompt?: string) =>
    api.post('/calendar/ai-adjust-reviews', { prompt: prompt || '' }),
  syncSyllabus: (courseId?: number) =>
    api.post('/calendar/sync-syllabus', { course_id: courseId ?? null }),
}

export const chatApi = {
  history: (courseId: number) => api.get(`/chat/history/${courseId}`),
  generalHistory: () => api.get('/chat/history/general'),
  send: (message: string, courseId?: number | null, context?: string) =>
    api.post('/chat/message', { message, course_id: courseId ?? null, context: context || '' }),
  sendToCourse: (courseId: number, message: string) =>
    api.post('/chat/message', { course_id: courseId, message }),
}

export const materialApi = {
  chapters: (courseId: number) => api.get(`/materials/courses/${courseId}/chapters`),
  upload: (courseId: number, chapterKey: string, file: File, chapterTitle: string) => {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('chapter_title', chapterTitle)
    return api.post(`/materials/courses/${courseId}/chapters/${chapterKey}/upload`, fd)
  },
  hub: (fileId: number) => api.get(`/materials/files/${fileId}/hub`),
  getArtifact: (artifactId: number) => api.get(`/materials/artifacts/${artifactId}`),
  updateLayout: (fileId: number, positions: Record<number, { x: number; y: number }>) =>
    api.patch(`/materials/files/${fileId}/layout`, { positions }),
  createBranch: (fileId: number, data: { artifact_type: string; user_focus?: string }) =>
    api.post(`/materials/files/${fileId}/branch`, data),
  generateMore: (fileId: number, data: { artifact_type: string; user_focus?: string }) =>
    api.post(`/materials/files/${fileId}/branch`, data),
  grade: (artifactId: number, itemId: string, userAnswer: string) =>
    api.post(`/materials/artifacts/${artifactId}/grade`, { item_id: itemId, user_answer: userAnswer }),
  gradeBatch: (artifactId: number, answers: Record<string, string>) =>
    api.post(`/materials/artifacts/${artifactId}/grade-batch`, { answers }),
  regenerate: (artifactId: number) => api.post(`/materials/artifacts/${artifactId}/regenerate`),
  renameArtifact: (artifactId: number, label: string) =>
    api.patch(`/materials/artifacts/${artifactId}`, { label }),
  renameFile: (fileId: number, filename: string) =>
    api.patch(`/materials/files/${fileId}`, { filename }),
  deleteArtifact: (artifactId: number) => api.delete(`/materials/artifacts/${artifactId}`),
  deleteFile: (fileId: number) => api.delete(`/materials/files/${fileId}`),
  listCourseVideos: (courseId: number) => api.get(`/materials/courses/${courseId}/videos`),
  addCourseVideo: (courseId: number, data: { url: string; title?: string }) =>
    api.post(`/materials/courses/${courseId}/videos`, data),
  deleteCourseVideo: (courseId: number, videoId: string) =>
    api.delete(`/materials/courses/${courseId}/videos/${videoId}`),
  downloadBlob: async (fileId: number) => {
    const token = localStorage.getItem('token') || ''
    const base = import.meta.env.VITE_API_URL || '/api'
    const res = await fetch(`${base}/materials/files/${fileId}/download`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    if (!res.ok) throw new Error('Download failed')
    return res.blob()
  },
}

export const mistakeNotebookApi = {
  list: (courseId?: number, reviewed?: boolean, questionType?: string) =>
    api.get('/mistakes', { params: { course_id: courseId, reviewed, question_type: questionType } }),
  summary: () => api.get('/mistakes/summary'),
  markReviewed: (entryId: number, reviewed = true) =>
    api.patch(`/mistakes/${entryId}/reviewed`, { reviewed }),
  remove: (entryId: number) => api.delete(`/mistakes/${entryId}`),
  generateSimilar: (entryId: number) => api.post(`/mistakes/${entryId}/generate-similar`),
}

export const quizLoraApi = {
  modelStatus: () => api.get('/quiz-lora/model-status'),
  generateQuiz: (data: {
    course_material: string
    quiz_length?: number
    question_types?: string[]
    course_id?: number
    file_id?: number
  }) => api.post('/quiz-lora/generate-quiz', data),
  evaluateQuiz: (course_material: string, questions: unknown[]) =>
    api.post('/quiz-lora/evaluate-quiz', { course_material, questions }),
  feedback: (data: {
    source_type: string
    source_id: number
    rating?: number
    thumbs_up?: boolean
    course_id?: number
    score_percent?: number
    correct_count?: number
    total_count?: number
    course_material?: string
    questions?: unknown[]
  }) => api.post('/quiz-lora/feedback', data),
}

export const quizApi = {
  generate: (data: { course_id?: number | null; user_prompt?: string; week_number?: number; count?: number }) =>
    api.post('/quiz/generate-from-chat', { ...data, topic: data.user_prompt }),
  generateStandalone: (user_prompt: string, count = 5) =>
    api.post('/quiz/standalone/generate', { user_prompt, count }),
  standaloneHistory: () => api.get('/quiz/standalone/history'),
  history: (courseId: number, chapter: string) =>
    api.get(`/quiz/history/${courseId}/${chapter}`),
  take: (id: number) => api.get(`/quiz/${id}/take`),
  takeStandalone: (id: number) => api.get(`/quiz/standalone/${id}/take`),
  get: (id: number) => api.get(`/quiz/${id}`),
  submit: (quizId: number, answers: Record<string, string>, timeTaken: number) =>
    api.post('/quiz/submit', { quiz_id: quizId, answers, time_taken: timeTaken }),
  submitStandalone: (quizId: number, answers: Record<string, string>, timeTaken: number) =>
    api.post('/quiz/standalone/submit', { quiz_id: quizId, answers, time_taken: timeTaken }),
}

export function createChatSocket(courseId: number | 'general'): WebSocket {
  const token = localStorage.getItem('token') || ''
  const configured = import.meta.env.VITE_WS_URL || '/api/chat/ws'
  const suffix = courseId === 'general' ? '/general' : `/${courseId}`
  if (configured.startsWith('/')) {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    return new WebSocket(`${proto}//${window.location.host}${configured}${suffix}?token=${token}`)
  }
  const base = configured.replace(/^http/, 'ws')
  return new WebSocket(`${base}${suffix}?token=${token}`)
}

export function formatApiError(err: unknown, fallback: string): string {
  const ax = err as {
    response?: { data?: { detail?: unknown } }
    code?: string
    message?: string
  }
  const detail = ax.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((d) => (typeof d === 'object' && d && 'msg' in d ? String((d as { msg: string }).msg) : String(d)))
      .join('; ')
  }
  if (ax.code === 'ERR_NETWORK' || ax.message?.includes('Network Error')) {
    return 'Cannot connect to backend. Make sure it is running: cd backend && uvicorn main:app --reload --port 8000'
  }
  return fallback
}
