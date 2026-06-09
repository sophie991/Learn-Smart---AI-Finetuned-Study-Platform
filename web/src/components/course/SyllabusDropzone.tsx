import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AiSpinner } from '../common/AiLoading'
import { courseApi, formatApiError } from '../../services/api'

interface Props {
  onSuccess: () => void
  onClose: () => void
}

const STEPS = [
  { key: 'upload', label: 'Upload file' },
  { key: 'parse', label: 'Parse syllabus' },
  { key: 'ai', label: 'AI enhance' },
  { key: 'create', label: 'Create course' },
] as const

function defaultSemesterStart(): string {
  const now = new Date()
  const year = now.getFullYear()
  if (now.getMonth() >= 7) return `${year}-09-01`
  if (now.getMonth() === 0) return `${year}-02-17`
  return `${year}-02-17`
}

function semesterPresets(): { label: string; value: string }[] {
  const year = new Date().getFullYear()
  return [
    { label: `Fall ${year} (Sep 1)`, value: `${year}-09-01` },
    { label: `Spring ${year} (Feb 17)`, value: `${year}-02-17` },
  ]
}

export default function SyllabusDropzone({ onSuccess, onClose }: Props) {
  const [dragging, setDragging] = useState(false)
  const [loading, setLoading] = useState(false)
  const [stepIndex, setStepIndex] = useState(-1)
  const [progress, setProgress] = useState(0)
  const [error, setError] = useState('')
  const [fileName, setFileName] = useState('')
  const [aiStatus, setAiStatus] = useState('')
  const [semesterStart, setSemesterStart] = useState(defaultSemesterStart)
  const presets = useMemo(() => semesterPresets(), [])
  const timerRef = useRef<number | null>(null)

  const clearTimer = () => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current)
      timerRef.current = null
    }
  }

  const animateToward = (target: number) => {
    clearTimer()
    timerRef.current = window.setInterval(() => {
      setProgress((p) => {
        if (p >= target) {
          clearTimer()
          return target
        }
        return Math.min(target, p + 2)
      })
    }, 80)
  }

  useEffect(() => () => clearTimer(), [])

  const processFile = async (file: File) => {
    const ext = file.name.split('.').pop()?.toLowerCase()
    if (!['pdf', 'txt', 'md'].includes(ext || '')) {
      setError('Only PDF, TXT, and MD files are supported')
      return
    }
    setError('')
    setFileName(file.name)
    setLoading(true)
    setStepIndex(0)
    setProgress(5)
    animateToward(25)

    try {
      setStepIndex(1)
      animateToward(45)
      const { data } = await courseApi.parseSyllabus(file)

      setStepIndex(2)
      animateToward(75)
      if (data.ai_enriched) {
        setAiStatus('Ollama enhanced syllabus parsing')
      } else if (data.ollama?.available) {
        setAiStatus('Rule-based parsing complete (Ollama connected)')
      } else {
        setAiStatus('Ollama offline, using rule-based parsing')
      }

      setStepIndex(3)
      animateToward(92)
      const title = file.name.replace(/\.[^.]+$/, '').replace(/[_-]/g, ' ')
      await courseApi.create({
        title: title || 'New Course',
        syllabus: data.text || '',
        professor: '',
        semester_start_date: semesterStart,
      })

      setProgress(100)
      setStepIndex(4)
      await new Promise((r) => setTimeout(r, 400))
      onSuccess()
      onClose()
    } catch (e: unknown) {
      setError(formatApiError(e, 'Upload failed, please try again'))
      setStepIndex(-1)
      setProgress(0)
    } finally {
      clearTimer()
      setLoading(false)
    }
  }

  const onDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    setDragging(false)
    const file = e.dataTransfer.files[0]
    if (file) processFile(file)
  }, [semesterStart])

  const onFileInput = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) processFile(file)
  }

  const activeStep = stepIndex >= 0 ? STEPS[Math.min(stepIndex, STEPS.length - 1)] : null

  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div className="bg-white rounded-xl p-6 w-full max-w-lg" onClick={(e) => e.stopPropagation()}>
        <h3 className="font-bold text-lg mb-1">Upload course syllabus</h3>
        <p className="text-sm text-gray-500 mb-4">
          Drag a PDF or text file into the area below. The system will parse the syllabus using Ollama and rule-based parsing.
        </p>

        <div className="mb-4 space-y-2">
          <label className="text-sm font-medium text-gray-700">Semester start date</label>
          <div className="flex flex-wrap gap-2">
            {presets.map((p) => (
              <button
                key={p.value}
                type="button"
                onClick={() => setSemesterStart(p.value)}
                className={`text-xs px-3 py-1.5 rounded-full border ${
                  semesterStart === p.value
                    ? 'bg-notion-primary text-white border-notion-primary'
                    : 'border-gray-300 hover:border-notion-primary'
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>
          <input
            type="date"
            value={semesterStart}
            onChange={(e) => setSemesterStart(e.target.value)}
            className="w-full border border-notion-border rounded-lg px-3 py-2 text-sm"
          />
        </div>

        {loading && (
          <div className="mb-4 space-y-2">
            <div className="flex justify-between items-center text-sm">
              <span className="font-medium text-notion-primary flex items-center gap-2">
                <AiSpinner size="sm" />
                {activeStep ? `${activeStep.label}…` : 'Preparing…'}
              </span>
              <span className="text-gray-500">{progress}%</span>
            </div>
            <div className="h-2.5 bg-gray-100 rounded-full overflow-hidden relative">
              <div
                className="loading-bar-fill h-full rounded-full transition-[width] duration-500 ease-out relative overflow-hidden"
                style={{ width: `${progress}%` }}
              >
                <span className="loading-bar-shimmer absolute inset-0" aria-hidden="true" />
              </div>
            </div>
            <div className="flex justify-between text-xs text-gray-400">
              {STEPS.map((s, i) => (
                <span key={s.key} className={i <= stepIndex ? 'text-notion-primary font-medium' : ''}>
                  {s.label}
                </span>
              ))}
            </div>
          </div>
        )}

        <div
          onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={`border-2 border-dashed rounded-xl p-10 text-center transition-colors ${
            dragging ? 'border-notion-primary bg-purple-50' : 'border-gray-300 hover:border-notion-primary'
          } ${loading ? 'opacity-60 pointer-events-none' : ''}`}
        >
          <div className="text-4xl mb-3">📄</div>
          <p className="font-medium text-gray-700">
            {loading ? (activeStep ? `${activeStep.label}…` : 'Processing…') : 'Drag a PDF file here'}
          </p>
          <p className="text-sm text-gray-400 mt-2">or</p>
          <label className="inline-block mt-2 px-4 py-2 bg-notion-primary text-white rounded-lg cursor-pointer hover:opacity-90">
            Choose file
            <input type="file" accept=".pdf,.txt,.md" className="hidden" onChange={onFileInput} disabled={loading} />
          </label>
          {fileName && <p className="text-sm text-notion-primary mt-2">{fileName}</p>}
          {aiStatus && <p className="text-xs text-gray-500 mt-1">{aiStatus}</p>}
        </div>

        {error && <p className="text-red-500 text-sm mt-3">{error}</p>}

        <div className="flex justify-end mt-4">
          <button onClick={onClose} className="px-4 py-2 border rounded-lg text-sm" disabled={loading}>
            Cancel
          </button>
        </div>
      </div>
    </div>
  )
}
