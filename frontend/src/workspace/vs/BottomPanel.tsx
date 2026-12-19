import { ReactNode } from 'react'
import { AlertTriangle, ChevronDown, ChevronUp, XCircle, Info } from 'lucide-react'

export interface OutputLine { id: number; at: number; text: string; level: 'info' | 'warning' | 'error' }
export interface ErrorItem { id: string; level: 'error' | 'warning'; description: string; source: string; action?: { label: string; run: () => void } }
export type BottomTab = 'output' | 'errors' | 'session'

/** Output / Error List / Session tool windows docked along the bottom edge,
 *  as tabs. Collapsed it shows only the tab strip, like an auto-hidden pane. */
export default function BottomPanel({ tab, open, onTab, onToggle, output, errors, session, height, onClearOutput }: {
  tab: BottomTab
  open: boolean
  onTab: (tab: BottomTab) => void
  onToggle: () => void
  output: OutputLine[]
  errors: ErrorItem[]
  session: ReactNode
  height: number
  onClearOutput: () => void
}) {
  const errorCount = errors.filter(item => item.level === 'error').length
  const warningCount = errors.length - errorCount
  const tabs: { id: BottomTab; label: string }[] = [
    { id: 'errors', label: `Error List${errors.length ? ` (${errors.length})` : ''}` },
    { id: 'output', label: 'Output' },
    { id: 'session', label: 'Review session' },
  ]
  return <section className={'vs-bottom-panel' + (open ? ' open' : '')} aria-label="Output panels" style={open ? { height } : undefined}>
    {open && <div className="vs-bottom-body">
      <header className="vs-tool-caption">
        <span className="vs-tool-title">{tabs.find(item => item.id === tab)?.label.replace(/ \(\d+\)$/, '')}</span>
        <span className="vs-tool-caption-fill" aria-hidden="true" />
        <button className="vs-tool-glyph" onClick={onToggle} aria-label="Hide panel" title="Auto Hide"><ChevronDown size={13} /></button>
      </header>
      {tab === 'output' && <div className="vs-output">
        <div className="vs-tool-toolbar"><label>Show output from: <select aria-label="Output source" defaultValue="workspace"><option value="workspace">CodeTrace workspace</option></select></label><button className="vs-link-button" onClick={onClearOutput}>Clear all</button></div>
        <pre className="vs-output-text" aria-live="polite">{output.length ? output.map(line => `${new Date(line.at).toLocaleTimeString()}  ${line.level === 'info' ? '' : line.level.toUpperCase() + ': '}${line.text}`).join('\n') : 'No output yet.'}</pre>
      </div>}
      {tab === 'errors' && <div className="vs-error-list">
        <div className="vs-tool-toolbar"><span className="vs-error-chip"><XCircle size={13} className="vs-sev-error" />{errorCount} Errors</span><span className="vs-error-chip"><AlertTriangle size={13} className="vs-sev-warning" />{warningCount} Warnings</span></div>
        <table><thead><tr><th style={{ width: 28 }} aria-label="Severity" /><th>Description</th><th style={{ width: 180 }}>Source</th><th style={{ width: 150 }} aria-label="Action" /></tr></thead>
          <tbody>{errors.length ? errors.map(item => <tr key={item.id}><td>{item.level === 'error' ? <XCircle size={13} className="vs-sev-error" aria-label="Error" /> : <AlertTriangle size={13} className="vs-sev-warning" aria-label="Warning" />}</td><td>{item.description}</td><td>{item.source}</td><td>{item.action && <button className="vs-link-button" onClick={item.action.run}>{item.action.label}</button>}</td></tr>)
            : <tr><td><Info size={13} aria-hidden="true" /></td><td colSpan={3}>No errors or warnings.</td></tr>}</tbody></table>
      </div>}
      {tab === 'session' && <div className="vs-session-pane">{session}</div>}
    </div>}
    <div className="vs-bottom-tabs" role="tablist" aria-label="Bottom panels">
      {tabs.map(item => <button key={item.id} role="tab" aria-selected={open && tab === item.id} className={open && tab === item.id ? 'active' : ''}
        onClick={() => { if (open && tab === item.id) onToggle(); else { onTab(item.id); if (!open) onToggle() } }}>{item.label}</button>)}
      {!open && <span className="vs-bottom-hint"><ChevronUp size={12} aria-hidden="true" /></span>}
    </div>
  </section>
}
