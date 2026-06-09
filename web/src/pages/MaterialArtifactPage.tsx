import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import AppLayout from '../components/layout/AppLayout'
import ContextAiButton, { askAboutItem } from '../components/common/ContextAiButton'
import ContextMenu, { ContextMenuItem } from '../components/common/ContextMenu'
import { AiLoadingBar } from '../components/common/AiLoading'
import QuizQualityRating from '../components/common/QuizQualityRating'
import { courseApi, materialApi, formatApiError } from '../services/api'

interface ArtifactData {
  id: number
  artifact_type: string
  label: string
  user_focus?: string
  content: Record<string, unknown>
}

interface ArtifactProgress {
  answers?: Record<string, string>
  feedback?: Record<string, string>
  explanations?: Record<string, string>
  submitted?: boolean
  score?: number
  correct?: number
  total?: number
}

function extractItems(content: Record<string, unknown> | undefined): Record<string, unknown>[] {
  if (!content) return []
  const items = content.items
  return Array.isArray(items) ? items as Record<string, unknown>[] : []
}

export default function MaterialArtifactPage() {
  const { courseId, fileId, artifactId } = useParams()
  const cid = Number(courseId)
  const fid = Number(fileId)
  const aid = Number(artifactId)
  const mainRef = useRef<HTMLDivElement>(null)

  const [courses, setCourses] = useState<{ id: number; title: string }[]>([])
  const [artifact, setArtifact] = useState<ArtifactData | null>(null)
  const [fileName, setFileName] = useState('')
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [feedback, setFeedback] = useState<Record<string, string>>({})
  const [explanations, setExplanations] = useState<Record<string, string>>({})
  const [submitted, setSubmitted] = useState(false)
  const [scoreSummary, setScoreSummary] = useState('')
  const [error, setError] = useState('')
  const [regenerating, setRegenerating] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [batchScore, setBatchScore] = useState<{ score: number; correct: number; total: number } | null>(null)
  const [progress, setProgress] = useState(0)
  const [menu, setMenu] = useState<{ x: number; y: number; items: ContextMenuItem[] } | null>(null)
  const [newVideoUrl, setNewVideoUrl] = useState('')
  const [newVideoTitle, setNewVideoTitle] = useState('')
  const [videoBusy, setVideoBusy] = useState(false)

  const load = async () => {
    setError('')
    const { data } = await materialApi.getArtifact(aid)
    setArtifact(data.artifact)
    setFileName(data.file.filename)
    const loadedItems = extractItems(data.artifact?.content as Record<string, unknown> | undefined)
    const prog = (data.progress || {}) as ArtifactProgress
    const progressStale = Boolean(
      prog.submitted && prog.total && loadedItems.length > 0 && prog.total !== loadedItems.length,
    )
    if (progressStale) {
      setAnswers({})
      setFeedback({})
      setExplanations({})
      setSubmitted(false)
      setScoreSummary('')
      setBatchScore(null)
      return
    }
    if (prog.answers) setAnswers(prog.answers)
    if (prog.feedback) setFeedback(prog.feedback)
    if (prog.explanations) setExplanations(prog.explanations)
    if (prog.submitted) {
      setSubmitted(true)
      if (prog.score != null && prog.total) {
        setScoreSummary(`Score: ${prog.score}% (${prog.correct}/${prog.total})`)
        setBatchScore({ score: prog.score, correct: prog.correct ?? 0, total: prog.total })
      }
    }
  }

  useEffect(() => {
    courseApi.list().then((r) => setCourses(r.data))
    load().catch((e: unknown) => setError(formatApiError(e, 'Failed to load')))
  }, [aid])

  const regenerate = async () => {
    setRegenerating(true)
    setProgress(20)
    const timer = setInterval(() => setProgress((p) => Math.min(p + 12, 90)), 500)
    try {
      await materialApi.regenerate(aid)
      setAnswers({})
      setFeedback({})
      setExplanations({})
      setSubmitted(false)
      setScoreSummary('')
      await load()
    } catch (e: unknown) {
      setError(formatApiError(e, 'Failed to refresh'))
    } finally {
      clearInterval(timer)
      setRegenerating(false)
      setProgress(100)
      setTimeout(() => setProgress(0), 400)
    }
  }

  const submitAll = async () => {
    const items = extractItems(artifact?.content)
    if (!items.length) return
    const payload: Record<string, string> = {}
    for (const item of items) {
      const id = String(item.id)
      payload[id] = answers[id]?.trim() || ''
    }
    setSubmitting(true)
    setError('')
    try {
      const { data } = await materialApi.gradeBatch(aid, payload)
      setFeedback(data.feedback || {})
      setExplanations(data.explanations || {})
      setSubmitted(true)
      setBatchScore({ score: data.score, correct: data.correct, total: data.total })
      setScoreSummary(`Score: ${data.score}% (${data.correct}/${data.total})`)
    } catch (e: unknown) {
      setError(formatApiError(e, 'Submit failed'))
    } finally {
      setSubmitting(false)
    }
  }

  const type = artifact?.artifact_type
  const items = extractItems(artifact?.content)
  const TITLE_BY_TYPE: Record<string, string> = {
    mcq: 'Multiple Choice',
    fill_blank: 'Fill in the Blank',
    knowledge: 'Key Points',
    video: 'Videos',
  }
  const title = type ? (TITLE_BY_TYPE[type] || type) : 'Loading…'
  const answeredCount = items.filter((i) => answers[String(i.id)]?.trim()).length

  const buildQuestionPrompt = (item: Record<string, unknown>) => {
    const q = String(item.question || '')
    if (type === 'mcq' && Array.isArray(item.options)) {
      const opts = (item.options as { id: string; text: string }[])
        .map((o) => `${o.id}. ${o.text}`).join('\n')
      return `${q}\n\nOptions:\n${opts}`
    }
    return q
  }

  return (
    <AppLayout
      title={`${title} · ${fileName}`}
      courses={courses}
      headerExtra={
        <Link to={`/course/${cid}/material/${fid}`} className="text-sm text-gray-500 hover:underline">← Mind Map</Link>
      }
    >
      <div
        ref={mainRef}
        className="relative p-4 lg:p-6 max-w-3xl space-y-6"
        onContextMenu={(e) => {
          e.preventDefault()
          setMenu({
            x: e.clientX,
            y: e.clientY,
            items: [
              {
                label: 'Rename',
                onClick: () => {
                  const next = window.prompt('New name', artifact?.user_focus || artifact?.label || '')
                  if (next?.trim()) {
                    materialApi.renameArtifact(aid, next.trim()).then(() => load()).catch(console.error)
                  }
                },
              },
              {
                label: 'Delete',
                danger: true,
                onClick: async () => {
                  await materialApi.deleteArtifact(aid)
                  window.location.href = `/course/${cid}/material/${fid}`
                },
              },
            ],
          })
        }}
      >
        <ContextAiButton containerRef={mainRef} />
        {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
        {regenerating && progress > 0 && (
          <AiLoadingBar
            message={type === 'knowledge' ? 'Summarizing key points…' : type === 'video' ? 'Finding videos…' : 'Refreshing questions…'}
            progress={progress}
          />
        )}
        {error && <div className="bg-red-50 text-red-700 text-sm p-3 rounded-xl">{error}</div>}

        {type === 'knowledge' && artifact?.content && (
          <article className="bg-white border border-notion-border rounded-xl p-6 space-y-4 selectable-content">
            <h1 className="text-xl font-bold">{String(artifact.content.title || 'Key Points')}</h1>
            {((artifact.content.sections as { heading: string; points: string[] }[]) || []).map((s, i) => (
              <section key={i}>
                <h2 className="font-semibold text-notion-primary mb-2">{s.heading}</h2>
                <ul className="list-disc pl-5 space-y-1 text-gray-700">
                  {s.points.map((p, j) => <li key={j}>{p}</li>)}
                </ul>
              </section>
            ))}
          </article>
        )}

        {type === 'video' && (
          <div className="space-y-4">
            <p className="text-sm text-gray-500">
              Shared video list for this course — the same URLs appear in every file&apos;s Videos branch.
            </p>
            <div className="bg-white border border-notion-border rounded-xl p-4 space-y-3">
              <h3 className="text-sm font-semibold">Add video URL</h3>
              <input
                value={newVideoUrl}
                onChange={(e) => setNewVideoUrl(e.target.value)}
                placeholder="https://www.bilibili.com/video/BV..."
                className="w-full border rounded-lg px-3 py-2 text-sm"
              />
              <input
                value={newVideoTitle}
                onChange={(e) => setNewVideoTitle(e.target.value)}
                placeholder="Title (optional)"
                className="w-full border rounded-lg px-3 py-2 text-sm"
              />
              <div className="flex gap-2 flex-wrap">
                <button
                  type="button"
                  disabled={videoBusy || !newVideoUrl.trim()}
                  onClick={async () => {
                    setVideoBusy(true)
                    setError('')
                    try {
                      await materialApi.addCourseVideo(cid, {
                        url: newVideoUrl.trim(),
                        title: newVideoTitle.trim(),
                      })
                      setNewVideoUrl('')
                      setNewVideoTitle('')
                      await load()
                    } catch (e: unknown) {
                      setError(formatApiError(e, 'Failed to add video'))
                    } finally {
                      setVideoBusy(false)
                    }
                  }}
                  className="px-4 py-2 bg-notion-primary text-white rounded-lg text-sm disabled:opacity-50 interactive-btn"
                >
                  Add URL
                </button>
                <button
                  type="button"
                  disabled={regenerating}
                  onClick={regenerate}
                  className="px-4 py-2 border border-notion-border rounded-lg text-sm hover:bg-notion-hover interactive-btn"
                >
                  Find more from this file
                </button>
              </div>
            </div>
            {items.length === 0 && (
              <p className="text-sm text-gray-400 text-center py-6">No videos yet. Upload more files or add a URL.</p>
            )}
            {items.map((v) => {
              const vid = String(v.id || v.url || '')
              const url = String(v.url || '')
              const playerSrc = String(v.embed_url || url)
              const canEmbed =
                playerSrc.includes('player.bilibili.com') ||
                playerSrc.includes('youtube.com/embed')
              return (
                <div key={vid} className="bg-white border border-notion-border rounded-xl overflow-hidden shadow-sm interactive-card">
                  <div className="px-4 py-2 border-b flex items-center gap-2">
                    <div className="text-sm font-medium flex-1">{String(v.title || url)}</div>
                    <button
                      type="button"
                      disabled={videoBusy}
                      onClick={async () => {
                        if (!window.confirm('Remove this video from the course list?')) return
                        setVideoBusy(true)
                        setError('')
                        try {
                          await materialApi.deleteCourseVideo(cid, vid)
                          await load()
                        } catch (e: unknown) {
                          setError(formatApiError(e, 'Failed to remove video'))
                        } finally {
                          setVideoBusy(false)
                        }
                      }}
                      className="text-xs text-red-600 hover:underline shrink-0 interactive-btn px-1 py-0.5 rounded"
                    >
                      Remove
                    </button>
                  </div>
                  {canEmbed ? (
                    <div className="aspect-video bg-black rounded-b-xl overflow-hidden">
                      <iframe
                        title={String(v.title)}
                        src={playerSrc}
                        className="w-full h-full border-0"
                        scrolling="no"
                        allowFullScreen
                      />
                    </div>
                  ) : (
                    <div className="p-4 space-y-2">
                      <a href={url} target="_blank" rel="noreferrer" className="text-notion-primary hover:underline text-sm">
                        Open link →
                      </a>
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        )}

        {(type === 'mcq' || type === 'fill_blank') && (
          <div className="space-y-4">
            {items.length === 0 && (
              <button type="button" onClick={regenerate} className="text-sm text-notion-primary hover:underline">
                Refresh
              </button>
            )}

            {submitted && scoreSummary && (
              <div className="space-y-4">
                <div className="bg-green-50 border border-green-200 rounded-xl p-4 text-sm font-medium text-green-800">
                  {scoreSummary}
                </div>
                <QuizQualityRating
                  sourceType="material_artifact"
                  sourceId={aid}
                  courseId={cid}
                  scorePercent={batchScore?.score}
                  correctCount={batchScore?.correct}
                  totalCount={batchScore?.total}
                  questions={items}
                />
              </div>
            )}

            {items.length === 0 && (
              <div className="bg-white border rounded-xl p-8 text-center text-gray-400">
                <p>No questions yet</p>
                <button type="button" onClick={regenerate} className="mt-3 px-4 py-2 bg-notion-primary text-white rounded-lg text-sm">
                  Generate Questions
                </button>
              </div>
            )}

            {items.map((item, idx) => {
              const id = String(item.id)
              const isMcq = type === 'mcq'
              const prompt = buildQuestionPrompt(item)
              const fb = feedback[id]
              const isCorrect = fb?.startsWith('Correct')
              const explanation = explanations[id] || String(item.explanation || '')
              const correctId = String(item.correct_answer || '').toUpperCase()
              const userChoice = answers[id]
              return (
                <div
                  key={id}
                  className={`bg-white border rounded-xl p-4 space-y-3 interactive-card ${
                    submitted ? (isCorrect ? 'border-green-200' : (fb ? 'border-red-200' : 'border-notion-border')) : 'border-notion-border'
                  }`}
                >
                  <div className="flex flex-wrap items-start gap-2">
                    <span className="text-xs font-bold text-gray-400">[{idx + 1}]</span>
                    <p className="font-medium text-sm flex-1">{String(item.question)}</p>
                    <button
                      type="button"
                      onClick={() => askAboutItem(`Explain this question:\n${prompt}`, JSON.stringify(item, null, 2))}
                      className="text-xs px-3 py-1 bg-notion-primary text-white rounded-lg shrink-0"
                    >
                      Ask AI
                    </button>
                  </div>
                  {isMcq && Array.isArray(item.options) && (
                    <div className="pl-2 space-y-1">
                      {(item.options as { id: string; text: string }[]).map((o) => {
                        const isChosen = userChoice === o.id
                        const isRight = submitted && o.id.toUpperCase() === correctId
                        const isWrongChoice = submitted && isChosen && !isCorrect
                        return (
                        <label
                          key={o.id}
                          className={`flex items-center gap-2 text-sm rounded px-1 py-0.5 ${
                            submitted ? 'cursor-default' : 'cursor-pointer'
                          } ${isRight ? 'bg-green-50 text-green-800 font-medium' : ''} ${
                            isWrongChoice ? 'bg-red-50 text-red-800' : ''
                          }`}
                        >
                          <input
                            type="radio"
                            name={id}
                            disabled={submitted}
                            checked={isChosen}
                            onChange={() => setAnswers((a) => ({ ...a, [id]: o.id }))}
                          />
                          {o.id}. {o.text}
                        </label>
                        )
                      })}
                    </div>
                  )}
                  {!isMcq && (
                    <input
                      className="border rounded-lg px-3 py-2 text-sm w-full max-w-md disabled:bg-gray-50"
                      placeholder="Your answer"
                      disabled={submitted}
                      value={answers[id] || ''}
                      onChange={(e) => setAnswers((a) => ({ ...a, [id]: e.target.value }))}
                    />
                  )}
                  {submitted && isMcq && isCorrect && fb && (
                    <p className="text-xs text-green-700">{fb}</p>
                  )}
                  {submitted && !isMcq && (
                    <div className={`rounded-lg p-3 text-sm space-y-1 ${isCorrect ? 'bg-green-50' : 'bg-purple-50'}`}>
                      <div>
                        <span className="text-xs font-semibold text-notion-primary">Answer: </span>
                        {(item.answers as string[] | undefined)?.join(', ') || explanations[id] || fb}
                      </div>
                      {(explanation || explanations[id]) && (
                        <div>
                          <span className="text-xs font-semibold text-notion-primary">Explanation: </span>
                          {explanations[id] || explanation}
                        </div>
                      )}
                    </div>
                  )}
                  {submitted && isMcq && !isCorrect && (
                    <div className="bg-purple-50 rounded-lg p-3 text-sm space-y-1">
                      <div>
                        <span className="text-xs font-semibold text-notion-primary">Explanation: </span>
                        {explanation || fb}
                      </div>
                    </div>
                  )}
                </div>
              )
            })}

            {items.length > 0 && !submitted && (
              <div className="sticky bottom-4 bg-white/95 backdrop-blur border border-notion-border rounded-xl p-4 flex flex-wrap items-center justify-between gap-3 shadow-lg">
                <span className="text-sm text-gray-500">{answeredCount} / {items.length} answered</span>
                <button
                  type="button"
                  onClick={submitAll}
                  disabled={submitting || items.length === 0}
                  className="px-6 py-2.5 bg-green-600 text-white rounded-lg text-sm font-semibold disabled:opacity-50 interactive-btn"
                >
                  {submitting ? 'Submitting…' : 'Submit'}
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </AppLayout>
  )
}
