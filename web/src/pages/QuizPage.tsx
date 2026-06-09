import { useEffect, useState } from 'react'
import { useParams, useNavigate, useSearchParams, Link } from 'react-router-dom'
import AppLayout from '../components/layout/AppLayout'
import { AiLoadingOverlay } from '../components/common/AiLoading'
import QuizQualityRating from '../components/common/QuizQualityRating'
import { courseApi, quizApi } from '../services/api'

interface Question {
  id: string
  question: string
  options: { id: string; text: string }[]
  correct_answer?: string
  explanation?: string
}

interface PerQ {
  question_id: string
  is_correct: boolean
  score: string
  explanation: string
  correct_answer: string
  user_answer: string
}

function normalizeOptions(options: unknown): { id: string; text: string }[] {
  if (!Array.isArray(options)) return []
  return options.map((opt, i) => {
    if (typeof opt === 'string') {
      return { id: String.fromCharCode(65 + i), text: opt }
    }
    const o = opt as Record<string, string>
    return {
      id: String(o.id || o.option_id || String.fromCharCode(65 + i)),
      text: String(o.text || o.option || `Option ${String.fromCharCode(65 + i)}`),
    }
  })
}

function normalizeQuestions(raw: unknown): Question[] {
  if (!Array.isArray(raw)) return []
  const seen = new Set<string>()
  return raw.map((q, idx) => {
    const item = q as Record<string, unknown>
    let id = String(item.id ?? `q${idx + 1}`)
    if (seen.has(id)) id = `q${idx + 1}`
    seen.add(id)
    return {
      id,
      question: String(item.question || ''),
      options: normalizeOptions(item.options),
    }
  }).filter((q) => q.question && q.options.length > 0)
}

export default function QuizPage() {
  const { quizId } = useParams()
  const [search] = useSearchParams()
  const navigate = useNavigate()
  const [courses, setCourses] = useState<{ id: number; title: string }[]>([])
  const [history, setHistory] = useState([])
  const [quiz, setQuiz] = useState<{ id: number; title: string; course_id: number; questions: Question[] } | null>(null)
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [submitted, setSubmitted] = useState(false)
  const [error, setError] = useState('')
  const [results, setResults] = useState<{ score_data: { score: number; correct: number; total: number }; per_question: PerQ[]; feedback: string } | null>(null)
  const [showNew, setShowNew] = useState(false)
  const [prompt, setPrompt] = useState('')
  const [currentIndex, setCurrentIndex] = useState(0)
  const [loading, setLoading] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [generating, setGenerating] = useState(false)
  const qid = Number(quizId)
  const isStandalone = search.get('standalone') === '1'
  const courseId = Number(search.get('courseId')) || quiz?.course_id

  const loadHistory = async () => {
    try {
      if (isStandalone) {
        const { data } = await quizApi.standaloneHistory()
        setHistory(data)
      } else if (courseId) {
        const { data } = await quizApi.history(courseId, 'all')
        setHistory(data)
      }
    } catch {
      /* non-fatal */
    }
  }

  const loadQuiz = async (id: number) => {
    setError('')
    setLoading(true)
    try {
      const { data } = isStandalone ? await quizApi.takeStandalone(id) : await quizApi.take(id)
      const questions = normalizeQuestions(data.questions)
      if (!questions.length) {
        setError('Invalid quiz format. Please regenerate.')
        setQuiz(null)
        return
      }
      setQuiz({ ...data, questions })
      setAnswers({})
      setSubmitted(false)
      setResults(null)
      setCurrentIndex(0)
    } catch {
      setError('Failed to load quiz.')
      setQuiz(null)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    courseApi.list().then((r) => setCourses(r.data)).catch(() => {})
    if (qid) loadQuiz(qid)
  }, [qid, isStandalone])

  useEffect(() => { loadHistory() }, [courseId, submitted, isStandalone])

  const submit = async () => {
    if (!quiz) return
    setSubmitting(true)
    try {
      const { data } = isStandalone
        ? await quizApi.submitStandalone(quiz.id, answers, 120)
        : await quizApi.submit(quiz.id, answers, 120)
      setResults(data)
      setSubmitted(true)
      setCurrentIndex(0)
    } catch {
      setError('Submit failed. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  const generateNew = async () => {
    if (!prompt) return
    setGenerating(true)
    try {
      if (isStandalone || !courseId) {
        const { data } = await quizApi.generateStandalone(prompt)
        setShowNew(false)
        navigate(`/quiz/${data.id}?standalone=1`)
      } else {
        const { data } = await quizApi.generate({ course_id: courseId, user_prompt: prompt })
        setShowNew(false)
        navigate(`/quiz/${data.id}?courseId=${courseId}`)
      }
    } catch {
      setError('Failed to generate quiz.')
    } finally {
      setGenerating(false)
    }
  }

  const resultMap = Object.fromEntries((results?.per_question || []).map((p) => [p.question_id, p]))
  const questions = quiz?.questions ?? []
  const total = questions.length
  const safeIndex = total ? Math.min(currentIndex, total - 1) : 0
  const currentQ = questions[safeIndex]
  const answeredCount = questions.filter((q) => answers[q.id]).length

  const selectAnswer = (questionId: string, optId: string) => {
    if (submitted) return
    setAnswers((prev) => ({ ...prev, [questionId]: optId }))
  }

  const goTo = (idx: number) => {
    if (idx >= 0 && idx < total) setCurrentIndex(idx)
  }

  return (
    <AppLayout
      title={quiz?.title || 'Quiz'}
      sidebarMode="quiz"
      courses={courses}
      quizHistory={history}
      onNewQuiz={() => setShowNew(true)}
      onQuizSelect={(id) => navigate(isStandalone ? `/quiz/${id}?standalone=1` : `/quiz/${id}?courseId=${courseId}`)}
      headerExtra={
        isStandalone
          ? <Link to="/dashboard" className="text-sm text-gray-500">← Back to Dashboard</Link>
          : courseId ? <Link to={`/course/${courseId}`} className="text-sm text-gray-500">← Back to Course</Link> : null
      }
    >
      {loading && <AiLoadingOverlay message="Loading quiz…" />}
      {submitting && <AiLoadingOverlay message="Submitting…" />}
      {generating && <AiLoadingOverlay message="Generating quiz…" />}

      {showNew && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded-xl p-6 w-full max-w-lg space-y-4">
            <h3 className="font-bold">Create New Quiz</h3>
            <p className="text-sm text-gray-500">🤖 What kind of quiz would you like?</p>
            <textarea value={prompt} onChange={(e) => setPrompt(e.target.value)}
              placeholder="Generate a 5-question quiz on linear regression, medium difficulty"
              className="w-full border rounded-lg p-3 h-24" />
            <div className="flex gap-2 justify-end">
              <button onClick={() => setShowNew(false)} className="px-4 py-2 border rounded-lg">Cancel</button>
              <button onClick={generateNew} disabled={generating} className="px-4 py-2 bg-notion-primary text-white rounded-lg disabled:opacity-50">
                Generate
              </button>
            </div>
          </div>
        </div>
      )}

      <div className="p-4 lg:p-6 max-w-2xl mx-auto space-y-6 min-h-[200px]">
        {error && (
          <div className="bg-red-50 border border-red-200 rounded-xl p-4 text-red-700 text-sm">{error}</div>
        )}

        {results && (
          <div className="space-y-4">
            <div className="bg-green-50 border border-green-200 rounded-xl p-4 font-semibold text-green-800">
              Score: {results.score_data.score}% ({results.score_data.correct}/{results.score_data.total}) — {results.feedback}
            </div>
            {quiz && (
              <QuizQualityRating
                sourceType={isStandalone ? 'standalone_quiz' : 'course_quiz'}
                sourceId={quiz.id}
                courseId={courseId}
                scorePercent={results.score_data.score}
                correctCount={results.score_data.correct}
                totalCount={results.score_data.total}
                questions={quiz.questions as unknown as Record<string, unknown>[]}
              />
            )}
          </div>
        )}

        {!quiz && !error && !loading && (
          <p className="text-gray-400">Select a quiz from history or create a new one.</p>
        )}

        {submitted ? (
          <div className="space-y-6">
            {questions.map((q, idx) => {
              const pq = resultMap[q.id]
              const options = q.options ?? []
              return (
                <div key={`review-${q.id}-${idx}`} className="bg-white border border-notion-border rounded-xl p-5 space-y-3">
                  <p className="text-sm text-notion-primary font-semibold">Question {idx + 1} of {total}</p>
                  <p className="font-medium">{q.question}</p>
                  <div className="space-y-2">
                    {options.map((opt, oi) => {
                      const optId = opt.id || String.fromCharCode(65 + oi)
                      const selected = answers[q.id] === optId
                      let cls = 'border rounded-lg px-4 py-2.5 text-sm '
                      if (pq && optId === pq.correct_answer) cls += 'border-green-500 bg-green-50 font-semibold'
                      else if (selected) cls += 'border-red-400 bg-red-50'
                      else cls += 'border-notion-border opacity-60'
                      return (
                        <div key={`${q.id}-review-${optId}`} className={cls}>
                          {optId}. {opt.text}
                          {pq && optId === pq.correct_answer && ' ✓'}
                        </div>
                      )
                    })}
                  </div>
                  {pq && (
                    <div className={`text-sm p-3 rounded-lg ${pq.is_correct ? 'bg-green-50 text-green-800' : 'bg-red-50 text-red-800'}`}>
                      {pq.is_correct ? '✅ Correct' : '❌ Incorrect'} — {pq.score}
                      {!pq.is_correct && pq.explanation && (
                        <div className="mt-2 bg-purple-50 rounded-lg p-2 text-gray-700">
                          <span className="text-xs font-semibold text-notion-primary">Explanation: </span>
                          {pq.explanation}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        ) : total > 0 && (
          <>
            <p className="text-sm text-gray-500">{answeredCount} / {total} answered</p>
            <div className="space-y-5">
              {questions.map((q, idx) => (
                <div key={`q-${q.id}-${idx}`} className="bg-white border border-notion-border rounded-xl p-5 space-y-3">
                  <p className="text-sm text-notion-primary font-semibold">Question {idx + 1}</p>
                  <p className="font-medium text-base leading-relaxed">{q.question}</p>
                  <div className="space-y-2">
                    {q.options.map((opt, oi) => {
                      const optId = opt.id || String.fromCharCode(65 + oi)
                      const selected = answers[q.id] === optId
                      return (
                        <button
                          key={`${q.id}-opt-${optId}-${oi}`}
                          type="button"
                          onClick={() => selectAnswer(q.id, optId)}
                          className={`w-full text-left border rounded-lg px-4 py-3 text-sm transition-colors ${
                            selected
                              ? 'border-notion-primary bg-purple-50 ring-1 ring-notion-primary'
                              : 'border-notion-border hover:bg-notion-hover'
                          }`}
                        >
                          <span className="font-medium">{optId}.</span> {opt.text}
                        </button>
                      )
                    })}
                  </div>
                </div>
              ))}
            </div>
            <div className="sticky bottom-4 bg-white/95 backdrop-blur border border-notion-border rounded-xl p-4 flex flex-wrap items-center justify-between gap-3 shadow-lg">
              <span className="text-sm text-gray-500">
                {answeredCount < total ? `${total - answeredCount} remaining` : 'Ready to submit'}
              </span>
              <button
                type="button"
                onClick={submit}
                disabled={submitting || total === 0}
                className="px-6 py-2.5 bg-green-600 text-white rounded-lg text-sm font-bold disabled:opacity-50"
              >
                Submit
              </button>
            </div>
          </>
        )}
      </div>
    </AppLayout>
  )
}
