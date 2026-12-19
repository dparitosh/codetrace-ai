import { KeyboardEvent, PointerEvent, useRef } from 'react'

/** Drag handle between docked panes. `edge` says which side of the
 *  neighbouring pane it resizes; the parent owns the size in pixels. */
export default function Splitter({ orientation, size, onResize, min, max, invert = false, label }: {
  orientation: 'vertical' | 'horizontal'
  size: number
  onResize: (size: number) => void
  min: number
  max: number
  invert?: boolean
  label: string
}) {
  const start = useRef<{ pointer: number; size: number } | null>(null)
  const clamp = (value: number) => Math.round(Math.min(max, Math.max(min, value)))
  const position = (event: PointerEvent) => orientation === 'vertical' ? event.clientX : event.clientY
  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    start.current = { pointer: position(event), size }
    event.currentTarget.setPointerCapture(event.pointerId)
    document.body.classList.add('vs-resizing')
  }
  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (!start.current) return
    const delta = position(event) - start.current.pointer
    onResize(clamp(start.current.size + (invert ? -delta : delta)))
  }
  const onPointerUp = () => { start.current = null; document.body.classList.remove('vs-resizing') }
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const grow = orientation === 'vertical' ? ['ArrowRight', 'ArrowLeft'] : ['ArrowDown', 'ArrowUp']
    const index = grow.indexOf(event.key)
    if (index < 0) return
    event.preventDefault()
    const step = (index === 0 ? 16 : -16) * (invert ? -1 : 1)
    onResize(clamp(size + step))
  }
  return <div className={'vs-splitter ' + orientation} role="separator" aria-orientation={orientation} aria-label={label}
    aria-valuenow={size} aria-valuemin={min} aria-valuemax={max} tabIndex={0}
    onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp} onKeyDown={onKeyDown} />
}
