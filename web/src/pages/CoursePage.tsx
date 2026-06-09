import { useEffect, useRef, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import AppLayout from '../components/layout/AppLayout'
import SyllabusDropzone from '../components/course/SyllabusDropzone'
import ContextAiButton from '../components/common/ContextAiButton'
import ContextMenu, { ContextMenuItem } from '../components/common/ContextMenu'
import { AiLoadingBar } from '../components/common/AiLoading'
import { courseApi, materialApi, formatApiError } from '../services/api'

interface ChapterFile {
  id: number
  filename: string
  file_type: string
}

interface Chapter {
  key: string
  title: string
  description?: string
  files: ChapterFile[]
}

export default function CoursePage() {
  const { courseId } = useParams()
  const cid = Number(courseId)
  const mainRef = useRef<HTMLDivElement>(null)

  const [courses, setCourses] = useState<{ id: number; title: string }[]>([])
  const [title, setTitle] = useState('')
  const [chapters, setChapters] = useState<Chapter[]>([])
  const [showUpload, setShowUpload] = useState(false)
  const [uploadingKey, setUploadingKey] = useState<string | null>(null)
  const [progress, setProgress] = useState(0)
  const [error, setError] = useState('')
  const [menu, setMenu] = useState<{ x: number; y: number; items: ContextMenuItem[] } | null>(null)

  const load = async () => {
    const [clist, { data }] = await Promise.all([
      courseApi.list(),
      materialApi.chapters(cid),
    ])
    setCourses(clist.data)
    setTitle(data.title)
    setChapters(data.chapters || [])
  }

  useEffect(() => { if (cid) load().catch(console.error) }, [cid])

  const onFilePick = async (chapter: Chapter, file: File) => {
    setError('')
    setUploadingKey(chapter.key)
    setProgress(15)
    const timer = setInterval(() => setProgress((p) => Math.min(p + 12, 85)), 400)
    try {
      const res = await materialApi.upload(cid, chapter.key, file, chapter.title)
      if (res.data.extraction_warning) {
        setError(String(res.data.extraction_warning))
      }
      setProgress(100)
      await load()
    } catch (e: unknown) {
      setError(formatApiError(e, 'File upload failed'))
    } finally {
      clearInterval(timer)
      setUploadingKey(null)
      setTimeout(() => setProgress(0), 400)
    }
  }

  return (
    <AppLayout
      title={title}
      courses={courses}
      onAddCourse={() => setShowUpload(true)}
      onCoursesChange={load}
      headerExtra={
        <div className="flex items-center gap-3">
          <Link to={`/mistakes?courseId=${cid}`} className="text-sm text-notion-primary hover:underline">📕 Mistake notebook</Link>
          <Link to="/dashboard" className="text-sm text-gray-500 hover:underline">← Dashboard</Link>
        </div>
      }
    >
      <div ref={mainRef} className="relative p-4 lg:p-6 max-w-4xl space-y-6">
        <ContextAiButton containerRef={mainRef} />
        {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
        {showUpload && (
          <SyllabusDropzone onSuccess={load} onClose={() => setShowUpload(false)} />
        )}

        {uploadingKey && progress > 0 && (
          <AiLoadingBar message="Uploading and parsing file…" progress={progress} />
        )}

        {error && (
          <div className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-xl p-4">{error}</div>
        )}

        <p className="text-sm text-gray-500">
          Chapter structure generated from your syllabus. Upload PPT, Word, or PDF files to each chapter; click a file to open the learning hub.
        </p>

        {chapters.length === 0 && (
          <p className="text-gray-400">No chapters yet. Upload a PDF containing your course syllabus.</p>
        )}

        {chapters.map((ch) => (
          <section key={ch.key} className="border border-notion-border rounded-xl bg-white overflow-hidden">
            <div className="px-5 py-4 border-b border-notion-border">
              <h3 className="font-bold text-lg">{ch.title}</h3>
              {ch.description && <p className="text-sm text-gray-500 mt-1">{ch.description}</p>}
            </div>
            <div className="p-5 space-y-3">
              {ch.files.length === 0 && (
                <p className="text-sm text-gray-400">No files uploaded yet (at least 1 required)</p>
              )}
              <div className="flex flex-wrap gap-2">
                {ch.files.map((f) => (
                  <Link
                    key={f.id}
                    to={`/course/${cid}/material/${f.id}`}
                    onContextMenu={(e) => {
                      e.preventDefault()
                      setMenu({
                        x: e.clientX,
                        y: e.clientY,
                        items: [
                          {
                            label: 'Rename',
                            onClick: () => {
                              const next = window.prompt('New file name', f.filename)
                              if (next?.trim()) {
                                materialApi.renameFile(f.id, next.trim()).then(() => load()).catch(console.error)
                              }
                            },
                          },
                          {
                            label: 'Delete',
                            danger: true,
                            onClick: async () => {
                              await materialApi.deleteFile(f.id)
                              await load()
                            },
                          },
                        ],
                      })
                    }}
                    className="inline-flex items-center gap-2 px-4 py-2 bg-purple-50 border border-purple-100 rounded-lg text-sm hover:bg-purple-100"
                  >
                    📄 {f.filename}
                  </Link>
                ))}
              </div>
              <label className="inline-flex items-center gap-2 cursor-pointer text-sm text-notion-primary font-medium hover:underline">
                <input
                  type="file"
                  accept=".pdf,.doc,.docx,.ppt,.pptx,.txt,.md"
                  className="hidden"
                  disabled={uploadingKey === ch.key}
                  onChange={(e) => {
                    const file = e.target.files?.[0]
                    if (file) onFilePick(ch, file)
                    e.target.value = ''
                  }}
                />
                {uploadingKey === ch.key ? 'Uploading…' : '+ Upload file'}
              </label>
            </div>
          </section>
        ))}
      </div>
    </AppLayout>
  )
}
