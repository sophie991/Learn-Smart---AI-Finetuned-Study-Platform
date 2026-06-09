import { useCallback, useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import { chatApi, createChatSocket } from '../../services/api'
import { useChatPanelStore } from '../../store/chatPanelStore'
import { AiLoadingBar, AiSpinner } from '../common/AiLoading'

interface Message { role: string; content: string }

export default function SharedChatPanel() {
  const { open, context, contextLabel, closePanel, clearContext, consumePendingAsk, pendingAsk } = useChatPanelStore()
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [typing, setTyping] = useState(false)
  const [streaming, setStreaming] = useState('')
  const [progress, setProgress] = useState<number | undefined>(undefined)
  const bottomRef = useRef<HTMLDivElement>(null)
  const wsRef = useRef<WebSocket | null>(null)
  useEffect(() => {
    if (!open) return
    chatApi.generalHistory().then((r) => {
      const msgs = r.data
      if (!msgs.length) {
        setMessages([{
          role: 'assistant',
          content: 'Hi! I\'m a general AI study assistant powered by Ollama. Click "Ask AI" or select text to get answers.',
        }])
      } else {
        setMessages(msgs)
      }
    }).catch(() => {
      setMessages([{ role: 'assistant', content: 'Hi! What study questions can I help you with?' }])
    })

    const ws = createChatSocket('general')
    wsRef.current = ws
    ws.onmessage = (ev) => {
      const data = JSON.parse(ev.data)
      if (data.type === 'typing') setTyping(data.active)
      if (data.type === 'chunk') {
        setStreaming((s) => s + data.content)
        setProgress((p) => Math.min(95, (p ?? 20) + 3))
      }
      if (data.type === 'done') {
        setMessages((m) => [...m, { role: 'assistant', content: data.content }])
        setStreaming('')
        setTyping(false)
        setProgress(100)
        setTimeout(() => setProgress(undefined), 400)
      }
    }
    return () => ws.close()
  }, [open])

  const sendMessage = useCallback(async (text: string, ctx: string) => {
    if (!text.trim()) return
    setMessages((m) => [...m, { role: 'user', content: text }])
    setInput('')
    setProgress(15)

    const ws = wsRef.current
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ message: text, context: ctx }))
      return
    }

    setTyping(true)
    try {
      const { data } = await chatApi.send(text, null, ctx)
      setProgress(100)
      setMessages((m) => [...m, { role: 'assistant', content: data.answer }])
    } catch {
      setMessages((m) => [...m, { role: 'assistant', content: 'Failed to send. Please check that Ollama is running.' }])
    } finally {
      setTyping(false)
      setTimeout(() => setProgress(undefined), 400)
    }
  }, [])

  useEffect(() => {
    if (!open || !pendingAsk) return
    const timer = window.setTimeout(() => {
      const pending = consumePendingAsk()
      if (pending) sendMessage(pending.message, pending.context)
    }, 350)
    return () => window.clearTimeout(timer)
  }, [open, pendingAsk, consumePendingAsk, sendMessage])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, streaming, open])

  const send = () => sendMessage(input.trim(), context)

  if (!open) return null

  return (
    <div className="fixed right-0 top-0 bottom-0 w-full sm:w-[380px] bg-white border-l border-notion-border shadow-xl z-50 flex flex-col">
      <div className="px-4 py-3 border-b border-notion-border flex items-center gap-2">
        <div className="flex-1 min-w-0">
          <div className="font-semibold text-sm">AI Chat</div>
          {contextLabel && (
            <div className="text-xs text-notion-primary truncate">Context: {contextLabel}</div>
          )}
        </div>
        {context && (
          <button type="button" onClick={clearContext} className="text-xs text-gray-500 hover:underline">
            Clear context
          </button>
        )}
        <button type="button" onClick={closePanel} className="text-gray-500 hover:text-gray-800 px-2">✕</button>
      </div>

      {progress != null && (
        <div className="px-4 pt-2">
          <AiLoadingBar message="Ollama is thinking…" progress={progress} />
        </div>
      )}

      <div className="flex-1 overflow-y-auto p-4 space-y-3">
        {messages.map((m, i) => (
          <div key={i} className={`text-sm ${m.role === 'user' ? 'text-right' : ''}`}>
            <div className={`inline-block max-w-[95%] rounded-xl px-3 py-2 ${
              m.role === 'user' ? 'bg-notion-primary text-white' : 'bg-notion-hover text-gray-800'
            }`}>
              {m.role === 'assistant' ? <ReactMarkdown>{m.content}</ReactMarkdown> : m.content}
            </div>
          </div>
        ))}
        {streaming && (
          <div className="text-sm bg-notion-hover rounded-xl px-3 py-2 inline-block">
            <ReactMarkdown>{streaming}</ReactMarkdown>
          </div>
        )}
        {typing && !streaming && (
          <div className="flex items-center gap-2 text-xs text-gray-500">
            <AiSpinner size="sm" /> Ollama is generating…
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <div className="p-3 border-t border-notion-border flex gap-2">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && !e.shiftKey && send()}
          placeholder="Ask AI…"
          className="flex-1 border border-notion-border rounded-lg px-3 py-2 text-sm"
        />
        <button type="button" onClick={send} className="px-4 py-2 bg-notion-primary text-white rounded-lg text-sm font-medium">
          Send
        </button>
      </div>
    </div>
  )
}
