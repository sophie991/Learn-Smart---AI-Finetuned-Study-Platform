import { useEffect } from 'react'

export interface ContextMenuItem {
  label: string
  danger?: boolean
  onClick: () => void
}

interface Props {
  x: number
  y: number
  items: ContextMenuItem[]
  onClose: () => void
}

export default function ContextMenu({ x, y, items, onClose }: Props) {
  useEffect(() => {
    const close = () => onClose()
    window.addEventListener('click', close)
    window.addEventListener('scroll', close, true)
    return () => {
      window.removeEventListener('click', close)
      window.removeEventListener('scroll', close, true)
    }
  }, [onClose])

  return (
    <div
      className="fixed z-[80] min-w-[140px] bg-white border border-notion-border rounded-lg shadow-xl py-1 text-sm"
      style={{ left: x, top: y }}
      onClick={(e) => e.stopPropagation()}
    >
      {items.map((item) => (
        <button
          key={item.label}
          type="button"
          className={`w-full text-left px-3 py-2 hover:bg-notion-hover ${
            item.danger ? 'text-red-600' : 'text-gray-800'
          }`}
          onClick={() => {
            onClose()
            setTimeout(() => item.onClick(), 0)
          }}
        >
          {item.label}
        </button>
      ))}
    </div>
  )
}
