interface SpinnerProps {
  size?: 'sm' | 'md' | 'lg'
  className?: string
}

const SIZES = { sm: 'w-4 h-4 border-2', md: 'w-8 h-8 border-[3px]', lg: 'w-12 h-12 border-4' }

export function AiSpinner({ size = 'md', className = '' }: SpinnerProps) {
  return (
    <span
      className={`inline-block rounded-full border-notion-primary border-t-transparent animate-spin ${SIZES[size]} ${className}`}
      role="status"
      aria-label="Loading"
    />
  )
}

export function AiLoadingInline({ message = 'Ollama is thinking…' }: { message?: string }) {
  return (
    <div className="flex items-center gap-3 text-sm text-notion-primary py-2">
      <AiSpinner size="sm" />
      <span>{message}</span>
    </div>
  )
}

export function AiLoadingOverlay({ message = 'Ollama is thinking…' }: { message?: string }) {
  return (
    <div className="fixed inset-0 bg-black/35 z-[60] flex items-center justify-center p-4">
      <div className="bg-white rounded-xl px-8 py-6 shadow-lg flex flex-col items-center gap-4 min-w-[220px]">
        <AiSpinner size="lg" />
        <p className="text-sm font-medium text-gray-700 text-center">{message}</p>
        <p className="text-xs text-gray-400">Please wait, AI is processing</p>
      </div>
    </div>
  )
}

export function AiLoadingBar({ message = 'Processing…', progress }: { message?: string; progress?: number }) {
  const pct = progress ?? undefined
  return (
    <div className="space-y-2" role="status" aria-live="polite">
      <div className="flex items-center justify-between gap-3 text-sm">
        <span className="flex items-center gap-2 text-notion-primary font-medium min-w-0">
          <AiSpinner size="sm" />
          <span className="truncate">{message}</span>
          <span className="loading-dots text-notion-primary shrink-0" aria-hidden="true" />
        </span>
        {pct != null && <span className="text-gray-500 tabular-nums shrink-0">{pct}%</span>}
      </div>
      <div className="h-2.5 bg-gray-100 rounded-full overflow-hidden relative">
        {pct != null ? (
          <div
            className="loading-bar-fill h-full rounded-full transition-[width] duration-500 ease-out relative overflow-hidden"
            style={{ width: `${Math.min(100, Math.max(0, pct))}%` }}
          >
            <span className="loading-bar-shimmer absolute inset-0" aria-hidden="true" />
          </div>
        ) : (
          <div className="loading-bar-indeterminate h-full rounded-full relative overflow-hidden w-full">
            <span className="loading-bar-shimmer absolute inset-0" aria-hidden="true" />
          </div>
        )}
      </div>
    </div>
  )
}
