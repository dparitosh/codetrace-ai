import { useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle2, XCircle, Clock, GitBranch, Loader2 } from 'lucide-react'
import { ReviewRecord, useReviewSession } from '../../reviewSession'
import type { TraceGraph } from '../types'

/** Visual Studio style status bar. Blue when ready, orange while a
 *  synchronization runs, red after a failure. It owns its one-second tick
 *  so the session countdown does not re-render the whole workspace. */
export default function StatusBar({ busy, error, graph, review, sourceLabel, errorCount, onErrors, onSession, onReview, branch }: {
  busy: boolean
  error: boolean
  graph: TraceGraph | null
  review: ReviewRecord | null
  sourceLabel: string
  errorCount: number
  onErrors: () => void
  onSession: () => void
  onReview: () => void
  branch: string
}) {
  const session = useReviewSession()
  const [now, setNow] = useState(Date.now())
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer) }, [])
  const remaining = session ? Math.max(0, Math.ceil((session.deadline - now) / 1000)) : 0
  const state = busy ? 'busy' : error ? 'failed' : 'ready'
  const snapshot = review ? String(graph?.metadata.snapshot_id || review.result_digest).slice(0, 8) : ''
  return <footer className={'vs-statusbar ' + state} role="status" aria-label="Status bar">
    <span className="vs-status-item">{busy ? <Loader2 size={13} className="vs-spin" /> : error ? <XCircle size={13} /> : <CheckCircle2 size={13} />}{busy ? 'Synchronizing…' : error ? 'Synchronize failed' : 'Ready'}</span>
    <span className="vs-status-fill" />
    {graph && <span className="vs-status-item">{graph.nodes.length.toLocaleString()} resources · {graph.edges.length.toLocaleString()} relationships</span>}
    {review && <button className="vs-status-item" onClick={onReview} title="Open Review center">Snapshot {snapshot} · <span className={'vs-review-state ' + review.status}>{review.status}</span></button>}
    <button className="vs-status-item" onClick={onErrors} title="Error List">{errorCount ? <AlertTriangle size={13} /> : <CheckCircle2 size={13} />}{errorCount ? `${errorCount} issue${errorCount === 1 ? '' : 's'}` : 'No issues found'}</button>
    <button className="vs-status-item" onClick={onSession} title="Review session">
      <Clock size={13} />{remaining ? `Session ${Math.floor(remaining / 60)}m ${String(remaining % 60).padStart(2, '0')}s` : 'No session'}
    </button>
    <span className="vs-status-item" title="Active source"><GitBranch size={13} />{sourceLabel}{branch ? ` · ${branch}` : ''}</span>
  </footer>
}
