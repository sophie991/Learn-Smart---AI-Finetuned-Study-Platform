import { useState } from 'react'
import { quizLoraApi, formatApiError } from '../../services/api'

interface Props {
  sourceType: 'material_artifact' | 'course_quiz' | 'standalone_quiz'
  sourceId: number
  courseId?: number
  scorePercent?: number
  correctCount?: number
  totalCount?: number
  courseMaterial?: string
  questions?: Record<string, unknown>[]
  onSubmitted?: () => void
}

export default function QuizQualityRating({
  sourceType,
  sourceId,
  courseId,
  scorePercent,
  correctCount = 0,
  totalCount = 0,
  courseMaterial = '',
  questions = [],
  onSubmitted,
}: Props) {
  const [rating, setRating] = useState(0)
  const [hover, setHover] = useState(0)
  const [done, setDone] = useState(false)
  const [error, setError] = useState('')

  const submit = async (stars: number) => {
    if (done) return
    setRating(stars)
    setError('')
    try {
      await quizLoraApi.feedback({
        source_type: sourceType,
        source_id: sourceId,
        rating: stars,
        course_id: courseId,
        score_percent: scorePercent,
        correct_count: correctCount,
        total_count: totalCount,
        course_material: courseMaterial,
        questions,
      })
      setDone(true)
      onSubmitted?.()
    } catch (e: unknown) {
      setError(formatApiError(e, 'Failed to submit rating'))
      setRating(0)
    }
  }

  return (
    <div className="bg-purple-50 border border-purple-100 rounded-xl p-4 space-y-3">
      <p className="text-sm font-medium text-notion-primary">How was this quiz?</p>
      <p className="text-xs text-gray-500">Your rating helps improve question quality.</p>

      <div className="flex items-center gap-1">
        {[1, 2, 3, 4, 5].map((n) => (
          <button
            key={n}
            type="button"
            disabled={done}
            onMouseEnter={() => setHover(n)}
            onMouseLeave={() => setHover(0)}
            onClick={() => submit(n)}
            className={`text-2xl transition-transform hover:scale-110 disabled:cursor-default ${
              (hover || rating) >= n ? 'opacity-100' : 'opacity-30'
            }`}
            aria-label={`${n} stars`}
          >
            ★
          </button>
        ))}
      </div>

      {done && <p className="text-xs text-green-700">Thanks for your feedback!</p>}
      {error && <p className="text-xs text-red-600">{error}</p>}
    </div>
  )
}
