import { create } from 'zustand'

interface PendingAsk {
  message: string
  context: string
}

interface ChatPanelState {
  open: boolean
  context: string
  contextLabel: string
  pendingAsk: PendingAsk | null
  toggle: () => void
  openPanel: () => void
  closePanel: () => void
  setContext: (context: string, label?: string) => void
  clearContext: () => void
  askImmediately: (message: string, context?: string) => void
  consumePendingAsk: () => PendingAsk | null
}

export const useChatPanelStore = create<ChatPanelState>((set, get) => ({
  open: false,
  context: '',
  contextLabel: '',
  pendingAsk: null,
  toggle: () => set((s) => ({ open: !s.open })),
  openPanel: () => set({ open: true }),
  closePanel: () => set({ open: false }),
  setContext: (context, label = '') => set({ context, contextLabel: label, open: true }),
  clearContext: () => set({ context: '', contextLabel: '' }),
  askImmediately: (message, context = '') => set({
    open: true,
    context: context || message,
    contextLabel: message.slice(0, 48),
    pendingAsk: { message, context: context || message },
  }),
  consumePendingAsk: () => {
    const pending = get().pendingAsk
    if (pending) set({ pendingAsk: null })
    return pending
  },
}))
