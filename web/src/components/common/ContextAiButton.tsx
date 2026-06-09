import { useEffect, useState } from 'react'
import { useChatPanelStore } from '../../store/chatPanelStore'

interface Props {
  containerRef?: React.RefObject<HTMLElement | null>
}

export default function ContextAiButton({ containerRef }: Props) {
  const askImmediately = useChatPanelStore((s) => s.askImmediately)
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null)
  const [selectionText, setSelectionText] = useState('')

  useEffect(() => {
    const onMouseUp = () => {
      const sel = window.getSelection()
      const text = sel?.toString().trim() || ''
      if (!text || text.length < 2) {
        setPos(null)
        return
      }
      const range = sel?.rangeCount ? sel.getRangeAt(0) : null
      if (!range) return
      const rect = range.getBoundingClientRect()
      if (containerRef?.current) {
        const crect = containerRef.current.getBoundingClientRect()
        if (
          rect.bottom < crect.top || rect.top > crect.bottom
          || rect.right < crect.left || rect.left > crect.right
        ) {
          setPos(null)
          return
        }
      }
      setSelectionText(text)
      setPos({ x: Math.min(rect.right + 8, window.innerWidth - 48), y: rect.top - 4 })
    }
    document.addEventListener('mouseup', onMouseUp)
    return () => document.removeEventListener('mouseup', onMouseUp)
  }, [containerRef])

  if (!pos) return null

  return (
    <button
      type="button"
      style={{ position: 'fixed', left: pos.x, top: pos.y, zIndex: 70 }}
      className="bg-notion-primary text-white rounded-full w-9 h-9 shadow-lg text-sm font-bold hover:opacity-90"
      title="Ask AI about this selection"
      onClick={() => askImmediately(selectionText, selectionText)}
    >
      AI
    </button>
  )
}

export function askAboutItem(questionText: string, extraContext?: string) {
  const text = (questionText || '').trim()
  if (!text) return
  useChatPanelStore.getState().askImmediately(text, extraContext || text)
}
