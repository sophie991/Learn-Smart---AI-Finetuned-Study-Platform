import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import AppLayout from '../components/layout/AppLayout'
import ContextAiButton from '../components/common/ContextAiButton'
import { courseApi, materialApi, formatApiError } from '../services/api'

export default function MaterialSourcePage() {
  const { courseId, fileId } = useParams()
  const cid = Number(courseId)
  const fid = Number(fileId)
  const mainRef = useRef<HTMLDivElement>(null)

  const [courses, setCourses] = useState<{ id: number; title: string }[]>([])
  const [filename, setFilename] = useState('')
  const [fileType, setFileType] = useState('')
  const [blobUrl, setBlobUrl] = useState('')
  const [textContent, setTextContent] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    let url = ''
    courseApi.list().then((r) => setCourses(r.data))
    materialApi.hub(fid).then(async ({ data }) => {
      setFilename(data.file.filename)
      const ft = data.file.file_type || ''
      setFileType(ft)
      try {
        const blob = await materialApi.downloadBlob(fid)
        url = URL.createObjectURL(blob)
        setBlobUrl(url)
        if (ft === 'txt' || ft === 'md' || /\.(txt|md)$/i.test(data.file.filename)) {
          setTextContent(await blob.text())
        }
      } catch (e: unknown) {
        setError(formatApiError(e, 'Unable to open file'))
      }
    }).catch((e: unknown) => setError(formatApiError(e, 'Failed to load')))
    return () => { if (url) URL.revokeObjectURL(url) }
  }, [fid])

  const isPdf = fileType === 'pdf' || filename.toLowerCase().endsWith('.pdf')
  const isText = fileType === 'txt' || fileType === 'md' || /\.(txt|md)$/i.test(filename)

  return (
    <AppLayout
      title={filename || 'Source file'}
      courses={courses}
      headerExtra={
        <Link to={`/course/${cid}/material/${fid}`} className="text-sm text-gray-500 hover:underline">← Mind map</Link>
      }
    >
      <div ref={mainRef} className="relative p-4 lg:p-6 h-[calc(100vh-56px)]">
        <ContextAiButton containerRef={mainRef} />
        {error && <div className="bg-red-50 text-red-700 text-sm p-3 rounded-xl mb-4">{error}</div>}

        {isPdf && blobUrl && (
          <iframe title={filename} src={blobUrl} className="w-full h-full min-h-[70vh] rounded-xl border border-notion-border bg-white" />
        )}

        {isText && textContent && (
          <pre className="bg-white border border-notion-border rounded-xl p-6 text-sm whitespace-pre-wrap overflow-auto max-h-[80vh] selectable-content">
            {textContent}
          </pre>
        )}

        {!isPdf && !isText && blobUrl && (
          <div className="bg-white border rounded-xl p-8 text-center space-y-4">
            <p className="text-gray-600">Download and open this format in a local app</p>
            <a href={blobUrl} download={filename} className="inline-block px-4 py-2 bg-notion-primary text-white rounded-lg">
              Download {filename}
            </a>
          </div>
        )}
      </div>
    </AppLayout>
  )
}
