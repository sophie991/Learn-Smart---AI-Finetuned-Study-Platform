import { useEffect, useState, useMemo, useRef } from 'react'
import { calendarApi } from '../../services/api'
import ContextMenu, { ContextMenuItem } from '../common/ContextMenu'

interface Event {
  id: string
  title: string
  display_label?: string
  due_date: string
  type: string
  course_name: string
  course_id?: number
  color?: string
  zone?: string
  zone_color?: string
  description?: string
}

interface Props {
  events: Event[]
  courses?: { id: number; short_name?: string; display_name?: string; title: string }[]
  onRefresh: () => void
}

const STUDY_TYPES = ['exam', 'quiz', 'assignment', 'presentation', 'project']

function label(e: Event) {
  return e.display_label || e.title
}

function daysBetween(a: string, b: string): number {
  const da = new Date(a + 'T12:00:00')
  const db = new Date(b + 'T12:00:00')
  return Math.round((db.getTime() - da.getTime()) / 86400000)
}

function dayZoneStyle(ds: string, dayEvents: Event[], allEvents: Event[]): string {
  const studyOnDay = dayEvents.filter((e) => STUDY_TYPES.includes(e.type))
  if (studyOnDay.length > 0) {
    return 'bg-red-50 border-red-400 shadow-sm'
  }

  const anchors = allEvents.filter(
    (e) => STUDY_TYPES.includes(e.type) && e.due_date,
  )
  for (const anchor of anchors) {
    const diff = daysBetween(ds, anchor.due_date.slice(0, 10))
    if (diff >= 1 && diff <= 5) {
      return 'bg-green-50 border-green-400 shadow-sm'
    }
  }
  return 'bg-white border-notion-border'
}

function eventTypeStyle(type: string): string {
  if (type === 'exam' || type === 'quiz' || type === 'assignment') return 'text-red-700 font-semibold'
  if (type === 'review') return 'text-green-700 font-medium'
  return 'text-gray-700'
}

const CELL_MAX_VISIBLE = 3

interface CellLine {
  key: string
  text: string
  type: string
  title: string
}

function summarizeCellEvents(evs: Event[]): { lines: CellLine[]; extra: number } {
  const visible = evs.filter((e) => e.type !== 'review')
  const lines: CellLine[] = visible.map((e) => ({
    key: e.id,
    text: label(e),
    type: e.type,
    title: e.description || label(e),
  }))
  const extra = Math.max(0, lines.length - CELL_MAX_VISIBLE)
  return { lines: lines.slice(0, CELL_MAX_VISIBLE), extra }
}

export default function CalendarView({ events, courses = [], onRefresh }: Props) {
  const [offset, setOffset] = useState(0)
  const [selectedDay, setSelectedDay] = useState<string | null>(null)
  const [editing, setEditing] = useState<Event | null>(null)
  const [loading, setLoading] = useState(false)
  const [menu, setMenu] = useState<{ x: number; y: number; items: ContextMenuItem[] } | null>(null)
  const [titleInput, setTitleInput] = useState('')
  const [syncing, setSyncing] = useState(false)

  const now = new Date()
  const base = new Date(now.getFullYear(), now.getMonth() + offset, 1)

  const byDate = useMemo(() => {
    const m: Record<string, Event[]> = {}
    events.forEach((e) => {
      const d = e.due_date?.slice(0, 10)
      if (d) (m[d] ??= []).push(e)
    })
    return m
  }, [events])

  const offsetBootstrapped = useRef(false)
  useEffect(() => {
    if (offsetBootstrapped.current || !events.length) return
    const today = new Date()
    const todayKey = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`
    const sorted = [...events]
      .filter((e) => e.due_date)
      .sort((a, b) => a.due_date.localeCompare(b.due_date))
    const target = sorted.find((e) => e.due_date.slice(0, 10) >= todayKey) || sorted[0]
    if (!target?.due_date) return
    const d = new Date(target.due_date.slice(0, 10) + 'T12:00:00')
    if (Number.isNaN(d.getTime())) return
    const monthOffset = (d.getFullYear() - today.getFullYear()) * 12 + (d.getMonth() - today.getMonth())
    setOffset(monthOffset)
    offsetBootstrapped.current = true
  }, [events])

  const openDay = (ds: string) => {
    setSelectedDay(ds)
    setEditing(null)
    setTitleInput('')
  }

  const openEdit = (e: Event) => {
    setEditing(e)
    setTitleInput(label(e))
  }

  const saveEdit = async () => {
    if (!editing || !titleInput.trim()) return
    setLoading(true)
    try {
      await calendarApi.update(editing.id, {
        title: titleInput.trim(),
        due_date: editing.due_date?.slice(0, 10),
        type: editing.type,
        course_id: editing.course_id,
      })
      setEditing(null)
      setSelectedDay(null)
      onRefresh()
    } finally {
      setLoading(false)
    }
  }

  const addToDay = async () => {
    if (!titleInput.trim() || !selectedDay) return
    setLoading(true)
    try {
      await calendarApi.create({
        title: titleInput.trim(),
        due_date: selectedDay,
        type: 'other',
      })
      setSelectedDay(null)
      onRefresh()
    } finally {
      setLoading(false)
    }
  }

  const removeEvent = async () => {
    if (!editing) return
    setLoading(true)
    try {
      await calendarApi.remove(editing.id)
      setEditing(null)
      onRefresh()
    } finally {
      setLoading(false)
    }
  }

  const deleteEventById = async (eventId: string) => {
    setLoading(true)
    try {
      await calendarApi.remove(eventId)
      if (editing?.id === eventId) setEditing(null)
      onRefresh()
    } finally {
      setLoading(false)
    }
  }

  const daysInMonth = new Date(base.getFullYear(), base.getMonth() + 1, 0).getDate()
  const firstDay = (new Date(base.getFullYear(), base.getMonth(), 1).getDay() + 6) % 7

  const dayEvents = selectedDay ? (byDate[selectedDay] || []) : []

  return (
    <div className="p-4 lg:p-6 space-y-4 relative">
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      <div className="flex items-center gap-3 flex-wrap">
        <h2 className="text-xl font-bold flex-1">Calendar</h2>
        <button
          type="button"
          title="Import exams, assignments, presentations, and projects from course syllabi (AI-assisted)"
          disabled={syncing}
          onClick={async () => {
            setSyncing(true)
            try {
              await calendarApi.syncSyllabus()
              onRefresh()
            } catch (e) {
              console.error(e)
            } finally {
              setSyncing(false)
            }
          }}
          className="px-2.5 py-1.5 text-sm border border-notion-border rounded-lg hover:bg-white disabled:opacity-50"
        >
          {syncing ? 'Syncing…' : '📅 Syllabus'}
        </button>
        <button onClick={() => setOffset((o) => o - 1)} className="px-2">◀</button>
        <span className="font-medium min-w-[140px] text-center">
          {base.toLocaleString('default', { month: 'long', year: 'numeric' })}
        </span>
        <button onClick={() => setOffset((o) => o + 1)} className="px-2">▶</button>
      </div>

      <div className="flex gap-4 text-xs text-gray-600 flex-wrap items-center">
        <span className="inline-flex items-center gap-1.5">
          <span className="w-4 h-4 bg-red-50 border-2 border-red-400 rounded" />
          Exam / Quiz / Assignment / Presentation / Project
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-4 h-4 bg-green-50 border-2 border-green-400 rounded" />
          Study prep (1–5 days before)
        </span>
      </div>

      <div className="grid grid-cols-7 gap-1">
        {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d) => (
          <div key={d} className="text-center text-xs font-semibold text-gray-500 py-2">{d}</div>
        ))}
        {Array.from({ length: firstDay }).map((_, i) => <div key={`e${i}`} />)}
        {Array.from({ length: daysInMonth }).map((_, i) => {
          const day = i + 1
          const ds = `${base.getFullYear()}-${String(base.getMonth() + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`
          const evs = byDate[ds] || []
          const { lines, extra } = summarizeCellEvents(evs)
          const zoneCls = dayZoneStyle(ds, evs, events)
          return (
            <button
              key={day}
              type="button"
              onClick={() => openDay(ds)}
              className={`min-h-[96px] border rounded-lg p-1 text-left hover:ring-2 hover:ring-notion-primary/30 ${zoneCls}`}
            >
              <div className="text-xs font-bold mb-1">{day}</div>
              <div className="space-y-0.5 overflow-hidden">
                {lines.map((line) => (
                  <div
                    key={line.key}
                    className={`text-[10px] leading-tight break-words line-clamp-2 rounded px-0.5 ${eventTypeStyle(line.type)}`}
                    title={line.title}
                  >
                    {line.text}
                  </div>
                ))}
                {extra > 0 && (
                  <div className="text-[9px] text-gray-500 font-medium px-0.5">
                    +{extra} more
                  </div>
                )}
              </div>
            </button>
          )
        })}
      </div>

      {selectedDay && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" onClick={() => setSelectedDay(null)}>
          <div className="bg-white rounded-xl p-6 w-full max-w-md max-h-[85vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
            <h3 className="font-bold mb-1">{selectedDay} events</h3>

            {dayEvents.length === 0 && <p className="text-sm text-gray-400 mb-3">No events on this day</p>}
            <div className="space-y-2 mb-4">
              {dayEvents.filter((e) => e.type !== 'review').map((e) => (
                <button
                  key={e.id}
                  type="button"
                  onClick={() => openEdit(e)}
                  onContextMenu={(ev) => {
                    ev.preventDefault()
                    ev.stopPropagation()
                    setMenu({
                      x: ev.clientX,
                      y: ev.clientY,
                      items: [
                        {
                          label: 'Rename',
                          onClick: () => openEdit(e),
                        },
                        {
                          label: 'Delete',
                          danger: true,
                          onClick: () => deleteEventById(e.id),
                        },
                      ],
                    })
                  }}
                  className={`w-full text-left px-3 py-2 rounded-lg border text-sm hover:bg-notion-hover ${
                    STUDY_TYPES.includes(e.type) ? 'border-red-200 bg-red-50' :
                    e.type === 'review' ? 'border-green-200 bg-green-50' : 'border-notion-border'
                  }`}
                >
                  <span className="font-medium">{label(e)}</span>
                  <span className="text-gray-400 ml-2 text-xs">{e.type}</span>
                </button>
              ))}
            </div>

            {editing ? (
              <div className="border-t pt-4 space-y-3">
                <h4 className="font-semibold text-sm">Edit event</h4>
                <input
                  value={titleInput}
                  onChange={(e) => setTitleInput(e.target.value)}
                  placeholder="3590exam / quiz / pick up package"
                  className="w-full border rounded-lg px-3 py-2 text-sm"
                />
                <div className="flex gap-2 justify-end">
                  <button onClick={() => setEditing(null)} className="px-3 py-1.5 border rounded-lg text-sm">Back</button>
                  <button onClick={saveEdit} disabled={loading || !titleInput.trim()} className="px-3 py-1.5 bg-notion-primary text-white rounded-lg text-sm">
                    Save
                  </button>
                </div>
                <button onClick={removeEvent} className="text-red-500 text-sm hover:underline">Delete</button>
              </div>
            ) : (
              <div className="border-t pt-4 space-y-3">
                <h4 className="font-semibold text-sm">Add event</h4>
                <input
                  value={titleInput}
                  onChange={(e) => setTitleInput(e.target.value)}
                  placeholder="3590exam / quiz / pick up package"
                  className="w-full border rounded-lg px-3 py-2 text-sm"
                />
                <button
                  onClick={addToDay}
                  disabled={loading || !titleInput.trim()}
                  className="w-full py-2 bg-notion-primary text-white rounded-lg text-sm font-medium"
                >
                  Add
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
