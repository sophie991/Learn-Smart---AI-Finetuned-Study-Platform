import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import AppLayout from '../components/layout/AppLayout'
import ContextAiButton from '../components/common/ContextAiButton'
import ContextMenu, { ContextMenuItem } from '../components/common/ContextMenu'
import { AiLoadingBar } from '../components/common/AiLoading'
import { courseApi, materialApi, formatApiError } from '../services/api'

interface MindIcon {
  id: number
  artifact_type: string
  label: string
  pos_x: number
  pos_y: number
  user_focus?: string
}

interface HubData {
  file: { id: number; course_id: number; filename: string; chapter_title: string }
  icons: MindIcon[]
}

const ICON_META: Record<string, { emoji: string; color: string; title: string }> = {
  mcq: { emoji: '📝', color: 'bg-blue-500', title: 'MCQ' },
  fill_blank: { emoji: '✏️', color: 'bg-amber-500', title: 'Fill Blank' },
  knowledge: { emoji: '📚', color: 'bg-purple-500', title: 'Key Points' },
  video: { emoji: '🎬', color: 'bg-rose-500', title: 'Videos' },
}

export default function MaterialHubPage() {
  const { courseId, fileId } = useParams()
  const navigate = useNavigate()
  const cid = Number(courseId)
  const fid = Number(fileId)
  const canvasRef = useRef<HTMLDivElement>(null)
  const mainRef = useRef<HTMLDivElement>(null)

  const [courses, setCourses] = useState<{ id: number; title: string }[]>([])
  const [hub, setHub] = useState<HubData | null>(null)
  const [icons, setIcons] = useState<MindIcon[]>([])
  const [loading, setLoading] = useState(true)
  const [progress, setProgress] = useState(10)
  const [error, setError] = useState('')
  const [dragId, setDragId] = useState<number | null>(null)
  const [dragOffset, setDragOffset] = useState({ x: 0, y: 0 })
  const [branchType, setBranchType] = useState<'mcq' | 'fill_blank' | 'knowledge' | 'video' | null>(null)
  const [branchFocus, setBranchFocus] = useState('')
  const [generating, setGenerating] = useState(false)
  const [canvasSize, setCanvasSize] = useState({ w: 800, h: 500 })
  const [editingId, setEditingId] = useState<number | null>(null)
  const [editLabel, setEditLabel] = useState('')
  const dragStart = useRef({ x: 0, y: 0, moved: false })
  const [menu, setMenu] = useState<{ x: number; y: number; items: ContextMenuItem[] } | null>(null)

  const load = async () => {
    setLoading(true)
    setError('')
    setProgress(12)
    const timer = setInterval(() => setProgress((p) => Math.min(p + 8, 88)), 600)
    try {
      const [clist, { data }] = await Promise.all([
        courseApi.list(),
        materialApi.hub(fid),
      ])
      setCourses(clist.data)
      setHub(data)
      setIcons(data.icons || [])
      setProgress(100)
    } catch (e: unknown) {
      setError(formatApiError(e, 'Failed to load mind map'))
    } finally {
      clearInterval(timer)
      setLoading(false)
      setTimeout(() => setProgress(0), 500)
    }
  }

  useEffect(() => { if (fid) load().catch(console.error) }, [fid])

  useEffect(() => {
    const el = canvasRef.current
    if (!el) return
    const ro = new ResizeObserver(() => {
      setCanvasSize({ w: el.clientWidth, h: el.clientHeight })
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const saveLayout = useCallback(async (next: MindIcon[]) => {
    const positions: Record<number, { x: number; y: number }> = {}
    next.forEach((ic) => { positions[ic.id] = { x: ic.pos_x, y: ic.pos_y } })
    try {
      await materialApi.updateLayout(fid, positions)
    } catch {
      /* non-fatal */
    }
  }, [fid])

  const saveLabel = async (iconId: number, label: string) => {
    const trimmed = label.trim()
    if (!trimmed) return
    try {
      await materialApi.renameArtifact(iconId, trimmed)
      setIcons((prev) => prev.map((ic) => (
        ic.id === iconId ? { ...ic, user_focus: trimmed, label: trimmed } : ic
      )))
    } catch (e: unknown) {
      setError(formatApiError(e, 'Failed to rename'))
    } finally {
      setEditingId(null)
    }
  }

  const onPointerDown = (e: React.PointerEvent, id: number) => {
    if ((e.target as HTMLElement).closest('[data-nodrag]')) return
    const ic = icons.find((i) => i.id === id)
    if (!ic || !canvasRef.current) return
    const rect = canvasRef.current.getBoundingClientRect()
    const cx = rect.width / 2
    const cy = rect.height / 2
    dragStart.current = { x: e.clientX, y: e.clientY, moved: false }
    setDragId(id)
    setDragOffset({
      x: e.clientX - rect.left - cx - ic.pos_x,
      y: e.clientY - rect.top - cy - ic.pos_y,
    })
    ;(e.target as HTMLElement).setPointerCapture?.(e.pointerId)
  }

  const onPointerMove = (e: React.PointerEvent) => {
    if (dragId == null || !canvasRef.current) return
    const rect = canvasRef.current.getBoundingClientRect()
    const cx = rect.width / 2
    const cy = rect.height / 2
    if (Math.abs(e.clientX - dragStart.current.x) > 4 || Math.abs(e.clientY - dragStart.current.y) > 4) {
      dragStart.current.moved = true
    }
    const x = e.clientX - rect.left - cx - dragOffset.x
    const y = e.clientY - rect.top - cy - dragOffset.y
    setIcons((prev) => prev.map((ic) => (ic.id === dragId ? { ...ic, pos_x: x, pos_y: y } : ic)))
  }

  const finishDrag = (ic?: MindIcon) => {
    if (dragId != null) {
      if (dragStart.current.moved) {
        setIcons((prev) => {
          saveLayout(prev)
          return prev
        })
      } else if (ic) {
        navigate(`/course/${cid}/material/${fid}/artifact/${ic.id}`)
      }
    }
    setDragId(null)
  }

  const onCanvasPointerUp = () => finishDrag()

  const createBranch = async () => {
    if (!branchType) return
    setGenerating(true)
    setProgress(20)
    const timer = setInterval(() => setProgress((p) => Math.min(p + 10, 90)), 500)
    try {
      const { data } = await materialApi.createBranch(fid, {
        artifact_type: branchType,
        user_focus: branchFocus,
      })
      setBranchType(null)
      setBranchFocus('')
      setIcons((prev) => [...prev, {
        id: data.id,
        artifact_type: data.artifact_type,
        label: data.label,
        user_focus: data.user_focus,
        pos_x: data.pos_x,
        pos_y: data.pos_y,
      }])
      navigate(`/course/${cid}/material/${fid}/artifact/${data.id}`)
    } catch (e: unknown) {
      setError(formatApiError(e, 'Failed to generate branch'))
    } finally {
      clearInterval(timer)
      setGenerating(false)
      setProgress(100)
      setTimeout(() => setProgress(0), 400)
    }
  }

  const displayLabel = (ic: MindIcon) => {
    const raw = ic.user_focus || ic.label || ''
    return raw.replace(/\s*#\d+\s*$/, '').trim() || ICON_META[ic.artifact_type]?.title || ic.artifact_type
  }

  return (
    <AppLayout
      title={hub?.file.filename || 'Mind Map'}
      courses={courses}
      headerExtra={
        <Link to={`/course/${cid}`} className="text-sm text-gray-500 hover:underline">← Back to Course</Link>
      }
    >
      <div ref={mainRef} className="relative h-[calc(100vh-56px)] flex flex-col">
        <ContextAiButton containerRef={mainRef} />
        {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}

        {(loading || generating) && progress > 0 && (
          <div className="px-4 pt-3">
            <AiLoadingBar
              message={
                loading ? 'Analyzing file and generating content…'
                  : branchType === 'knowledge' ? 'Generating detailed Key Points summary…'
                  : branchType === 'video' ? 'Finding related videos…'
                  : 'Generating questions…'
              }
              progress={progress}
            />
          </div>
        )}

        {error && (
          <div className="mx-4 mt-2 bg-red-50 border border-red-200 text-red-700 text-sm rounded-xl p-3">{error}</div>
        )}

        <div className="px-4 py-2 flex flex-wrap gap-2 text-sm">
          <button
            type="button"
            data-nodrag
            onClick={() => setBranchType('mcq')}
            className="px-3 py-1.5 border border-notion-border rounded-lg hover:bg-white"
          >
            + New MCQ
          </button>
          <button
            type="button"
            data-nodrag
            onClick={() => setBranchType('fill_blank')}
            className="px-3 py-1.5 border border-notion-border rounded-lg hover:bg-white"
          >
            + New Fill-in-the-Blank
          </button>
          <button
            type="button"
            data-nodrag
            onClick={() => setBranchType('knowledge')}
            className="px-3 py-1.5 border border-notion-border rounded-lg hover:bg-white"
          >
            + New Key Points
          </button>
          <button
            type="button"
            data-nodrag
            onClick={() => setBranchType('video')}
            className="px-3 py-1.5 border border-notion-border rounded-lg hover:bg-white"
          >
            + New Videos
          </button>
        </div>

        <div
          ref={canvasRef}
          className="flex-1 relative overflow-hidden bg-[radial-gradient(circle_at_center,#f3f0ff_0%,#fafafa_55%)] m-4 rounded-2xl border border-notion-border"
          onPointerMove={onPointerMove}
          onPointerUp={onCanvasPointerUp}
          onPointerLeave={onCanvasPointerUp}
        >
          <svg className="absolute inset-0 w-full h-full pointer-events-none">
            {icons.map((ic) => (
              <line
                key={`line-${ic.id}`}
                x1={canvasSize.w / 2}
                y1={canvasSize.h / 2}
                x2={canvasSize.w / 2 + ic.pos_x}
                y2={canvasSize.h / 2 + ic.pos_y}
                stroke="#c4b5fd"
                strokeWidth="2"
                strokeDasharray="6 4"
              />
            ))}
          </svg>

          <div className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 z-10">
            <button
              type="button"
              onClick={() => navigate(`/course/${cid}/material/${fid}/source`)}
              onContextMenu={(e) => {
                e.preventDefault()
                setMenu({
                  x: e.clientX,
                  y: e.clientY,
                  items: [
                    {
                      label: 'Rename',
                      onClick: () => {
                        const next = window.prompt('New file name', hub?.file.filename || '')
                        if (next?.trim()) {
                          materialApi.renameFile(fid, next.trim()).then(() => load()).catch(console.error)
                        }
                      },
                    },
                    {
                      label: 'Delete',
                      danger: true,
                      onClick: async () => {
                        await materialApi.deleteFile(fid)
                        navigate(`/course/${cid}`)
                      },
                    },
                  ],
                })
              }}
              className="bg-notion-primary text-white rounded-2xl px-8 py-5 shadow-xl text-center min-w-[200px] max-w-[280px] hover:scale-105 transition-transform cursor-pointer"
            >
              <div className="text-3xl mb-1">📄</div>
              <div className="font-bold text-sm leading-snug">{hub?.file.filename}</div>
              <div className="text-[10px] opacity-75 mt-1">{hub?.file.chapter_title}</div>
            </button>
          </div>

          {icons.map((ic) => {
            const meta = ICON_META[ic.artifact_type] || { emoji: '•', color: 'bg-gray-500', title: ic.artifact_type }
            const label = displayLabel(ic)
            return (
              <div
                key={ic.id}
                className="absolute z-20 cursor-grab active:cursor-grabbing"
                style={{
                  left: `calc(50% + ${ic.pos_x}px)`,
                  top: `calc(50% + ${ic.pos_y}px)`,
                  transform: 'translate(-50%, -50%)',
                }}
                onPointerDown={(e) => onPointerDown(e, ic.id)}
                onPointerUp={() => finishDrag(ic)}
                onContextMenu={(e) => {
                  e.preventDefault()
                  setMenu({
                    x: e.clientX,
                    y: e.clientY,
                    items: [
                      {
                        label: 'Rename',
                        onClick: () => {
                          setEditingId(ic.id)
                          setEditLabel(displayLabel(ic))
                        },
                      },
                      {
                        label: 'Delete',
                        danger: true,
                        onClick: async () => {
                          await materialApi.deleteArtifact(ic.id)
                          await load()
                        },
                      },
                    ],
                  })
                }}
              >
                <div
                  className={`${meta.color} text-white rounded-2xl w-20 h-20 shadow-lg flex flex-col items-center justify-center select-none interactive-module`}
                >
                  <span className="text-2xl">{meta.emoji}</span>
                  <span className="text-[9px] mt-0.5 font-medium opacity-90">{meta.title}</span>
                </div>
                <div className="text-[10px] text-center mt-1 max-w-[100px] text-gray-600" data-nodrag>
                  {editingId === ic.id ? (
                    <input
                      autoFocus
                      value={editLabel}
                      onChange={(e) => setEditLabel(e.target.value)}
                      onBlur={() => saveLabel(ic.id, editLabel)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') saveLabel(ic.id, editLabel)
                        if (e.key === 'Escape') setEditingId(null)
                      }}
                      className="w-full text-center border rounded px-1 py-0.5 text-[10px]"
                    />
                  ) : (
                    <span
                      className="block truncate cursor-text"
                      onDoubleClick={(e) => {
                        e.stopPropagation()
                        setEditingId(ic.id)
                        setEditLabel(label)
                      }}
                    >
                      {label}
                    </span>
                  )}
                </div>
              </div>
            )
          })}
        </div>

        {branchType && (
          <div className="fixed inset-0 bg-black/30 z-50 flex items-center justify-center p-4" data-nodrag>
            <div className="bg-white rounded-xl p-5 w-full max-w-md space-y-3">
              <h3 className="font-bold">
                New {branchType === 'mcq' ? 'MCQ' : branchType === 'fill_blank' ? 'Fill-in-the-Blank'
                  : branchType === 'knowledge' ? 'Key Points' : 'Videos'} Set
              </h3>
              <input
                value={branchFocus}
                onChange={(e) => setBranchFocus(e.target.value)}
                placeholder={
                  branchType === 'knowledge' ? 'Optional focus, e.g. Chapter 3 algorithms'
                    : branchType === 'video' ? 'Optional topic, e.g. sorting algorithms'
                    : 'Focus or count, e.g. 20 questions on Chapter 3'
                }
                className="w-full border rounded-lg px-3 py-2 text-sm"
              />
              <div className="flex gap-2 justify-end">
                <button type="button" onClick={() => setBranchType(null)} className="px-3 py-1.5 border rounded-lg text-sm">Cancel</button>
                <button type="button" onClick={createBranch} disabled={generating} className="px-3 py-1.5 bg-notion-primary text-white rounded-lg text-sm">
                  Generate
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </AppLayout>
  )
}
