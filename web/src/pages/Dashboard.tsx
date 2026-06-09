import { useEffect, useState } from 'react'
import AppLayout from '../components/layout/AppLayout'
import CalendarView from '../components/calendar/CalendarView'
import SyllabusDropzone from '../components/course/SyllabusDropzone'
import { courseApi, calendarApi } from '../services/api'

export default function Dashboard() {
  const [courses, setCourses] = useState<{ id: number; title: string; short_name?: string; display_name?: string }[]>([])
  const [events, setEvents] = useState([])
  const [showUpload, setShowUpload] = useState(false)

  const load = async () => {
    const [c, e] = await Promise.all([courseApi.list(), calendarApi.events()])
    setCourses(c.data)
    setEvents(e.data)
  }

  useEffect(() => { load().catch(console.error) }, [])

  return (
    <AppLayout title="Dashboard" courses={courses} onAddCourse={() => setShowUpload(true)} onCoursesChange={load}>
      {showUpload && (
        <SyllabusDropzone onSuccess={load} onClose={() => setShowUpload(false)} />
      )}
      <CalendarView events={events} courses={courses} onRefresh={load} />
    </AppLayout>
  )
}
