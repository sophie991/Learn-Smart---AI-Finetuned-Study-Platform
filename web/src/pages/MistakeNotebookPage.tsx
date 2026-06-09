import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import AppLayout from '../components/layout/AppLayout'
import ContextAiButton, { askAboutItem } from '../components/common/ContextAiButton'
import ContextMenu, { ContextMenuItem } from '../components/common/ContextMenu'
import { AiLoadingOverlay } from '../components/common/AiLoading'
import { courseApi, mistakeNotebookApi, formatApiError } from '../services/api'

function courseLabel(c: { title: string; short_name?: string; display_name?: string }) {
  return c.short_name || c.display_name || c.title
}

interface MistakeEntry {
  id: number
  course_id: number
  course_title: string
  question: string
  options: { id: string; text: string }[]
  user_answer: string
  user_answer_text: string
  correct_answer: string
  correct_answer_text: string
  explanation: string
  question_type: string
  reviewed: boolean
}

export default function MistakeNotebookPage() {
  const [search] = useSearchParams()
  const initialCourse = search.get('courseId') ? Number(search.get('courseId')) : undefined
  const mainRef = useRef<HTMLDivElement>(null)

  const [courses, setCourses] = useState<{ id: number; title: string; short_name?: string; display_name?: string }[]>([])
  const [courseId, setCourseId] = useState<number | undefined>(initialCourse)
  const [questionType, setQuestionType] = useState<'mcq' | 'fill_blank'>('mcq')
  const [entries, setEntries] = useState<MistakeEntry[]>([])
  const [loading, setLoading] = useState(true)
  const [generatingId, setGeneratingId] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [menu, setMenu] = useState<{ x: number; y: number; items: ContextMenuItem[] } | null>(null)

  const load = async (cid?: number, qtype?: string) => {
    setLoading(true)
    setError('')
    try {
      const [clist, { data }] = await Promise.all([
        courseApi.list(),
        mistakeNotebookApi.list(cid, undefined, qtype),
      ])
      setCourses(clist.data)
      setEntries(data)
    } catch (e: unknown) {
      setError(formatApiError(e, 'Failed to load mistake notebook'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load(courseId, questionType).catch(console.error)
  }, [courseId, questionType])

  const handleGenerateSimilar = async (entryId: number) => {
    setGeneratingId(entryId)
    try {
      await mistakeNotebookApi.generateSimilar(entryId)
      await load(courseId, questionType)
    } catch (e: unknown) {
      setError(formatApiError(e, 'Failed to generate similar question'))
    } finally {
      setGeneratingId(null)
    }
  }

  return (
    <AppLayout
      title="Mistake Notebook"
      courses={courses}
      headerExtra={<Link to="/dashboard" className="text-sm text-gray-500 hover:underline">← Dashboard</Link>}
    >
      {generatingId != null && <AiLoadingOverlay message="Ollama is generating a similar question…" />}
      <div ref={mainRef} className="relative p-4 lg:p-6 max-w-3xl space-y-6">
        <ContextAiButton containerRef={mainRef} />
        {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}

        <div className="flex flex-wrap items-center gap-3">
          <select
            value={courseId ?? ''}
            onChange={(e) => setCourseId(e.target.value ? Number(e.target.value) : undefined)}
            className="border border-notion-border rounded-lg px-3 py-2 text-sm bg-white"
          >
            <option value="">All courses</option>
            {courses.map((c) => (
              <option key={c.id} value={c.id}>{courseLabel(c)}</option>
            ))}
          </select>
          <div className="flex rounded-lg border border-notion-border overflow-hidden text-sm">
            <button
              type="button"
              onClick={() => setQuestionType('mcq')}
              className={`px-4 py-2 ${questionType === 'mcq' ? 'bg-notion-primary text-white' : 'bg-white'}`}
            >
              Multiple choice
            </button>
            <button
              type="button"
              onClick={() => setQuestionType('fill_blank')}
              className={`px-4 py-2 ${questionType === 'fill_blank' ? 'bg-notion-primary text-white' : 'bg-white'}`}
            >
              Fill in the blank
            </button>
          </div>
        </div>

        {error && <div className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-xl p-4">{error}</div>}
        {loading && <p className="text-sm text-gray-400">Loading…</p>}

        {!loading && entries.length === 0 && (
          <div className="bg-white border border-notion-border rounded-xl p-8 text-center text-gray-400">
            <p>No {questionType === 'mcq' ? 'multiple choice' : 'fill-in-the-blank'} mistakes yet</p>
          </div>
        )}

        {entries.map((entry) => {
          const aiPrompt = [
            entry.question,
            entry.options?.length
              ? `Options:\n${entry.options.map((o) => `${o.id}. ${o.text}`).join('\n')}`
              : '',
            `My answer: ${entry.user_answer_text || entry.user_answer}`,
            `Correct answer: ${entry.correct_answer_text || entry.correct_answer}`,
          ].filter(Boolean).join('\n\n')

          return (
          <article
            key={entry.id}
            className="bg-white border border-notion-border rounded-xl p-5 space-y-3"
            onContextMenu={(e) => {
              e.preventDefault()
              setMenu({
                x: e.clientX,
                y: e.clientY,
                items: [{
                  label: 'Remove from notebook',
                  danger: true,
                  onClick: async () => {
                    await mistakeNotebookApi.remove(entry.id)
                    await load(courseId, questionType)
                  },
                }],
              })
            }}
          >
            <div className="text-xs text-gray-500">{entry.course_title}</div>
            <div className="flex gap-2">
              <button
                type="button"
                className="text-xs font-bold text-notion-primary"
                onClick={() => askAboutItem(`Please explain this question:\n${entry.question}`, aiPrompt)}
              >
                Ask AI
              </button>
              <p className="font-medium flex-1">{entry.question}</p>
            </div>
            <div className="grid sm:grid-cols-2 gap-3 text-sm">
              <div className="bg-red-50 rounded-lg p-3">
                <div className="text-xs text-red-600 font-semibold mb-1">Your answer</div>
                <div>{entry.user_answer_text || entry.user_answer}</div>
              </div>
              <div className="bg-green-50 rounded-lg p-3">
                <div className="text-xs text-green-700 font-semibold mb-1">Correct answer</div>
                <div>{entry.correct_answer_text || entry.correct_answer}</div>
              </div>
            </div>
            {entry.explanation && (
              <div className="bg-purple-50 rounded-lg p-3 text-sm">
                <div className="text-xs text-purple-700 font-semibold mb-1">Explanation:</div>
                {entry.explanation}
              </div>
            )}
            {entry.question_type === 'mcq' && (
              <button
                type="button"
                onClick={() => handleGenerateSimilar(entry.id)}
                className="px-4 py-2 bg-notion-primary text-white rounded-lg text-sm"
              >
                Generate similar question
              </button>
            )}
          </article>
          )
        })}
      </div>
    </AppLayout>
  )
}
