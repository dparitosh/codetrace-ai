import { ReactNode } from 'react'
import { Pin, X } from 'lucide-react'

/** A Visual Studio style docked tool window: a slim caption bar with the
 *  window title and pin/close glyphs above the window body. */
export default function ToolWindow({ title, onClose, toolbar, children, className = '', id }: {
  title: string
  onClose?: () => void
  toolbar?: ReactNode
  children: ReactNode
  className?: string
  id?: string
}) {
  return <section className={'vs-tool-window ' + className} aria-label={title} id={id}>
    <header className="vs-tool-caption">
      <span className="vs-tool-title">{title}</span>
      <span className="vs-tool-caption-fill" aria-hidden="true" />
      <span className="vs-tool-glyph" aria-hidden="true" title="Docked"><Pin size={12} /></span>
      {onClose && <button className="vs-tool-glyph" onClick={onClose} aria-label={`Close ${title}`} title="Close"><X size={13} /></button>}
    </header>
    {toolbar && <div className="vs-tool-toolbar">{toolbar}</div>}
    <div className="vs-tool-body">{children}</div>
  </section>
}
