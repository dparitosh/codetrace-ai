import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity, AlertCircle, ArrowLeft, ArrowRight, Boxes, CheckCircle2, CircleDot, FileCode2, FolderOpen, Gauge, GitBranch, GitPullRequest,
  History, LayoutPanelLeft, Moon, Network, PanelBottom, PanelRight, Play, Plug, RefreshCw, Search, Settings, Settings2, Shield,
  ShieldCheck, Sparkles, Sun, Table2, Workflow, X,
} from 'lucide-react'
import { requestJson, ReviewRecord, workspaceRequest, useReviewSession, submitForReview, subscribeReviewChanges, endSession } from '../reviewSession'
import { loadSourceConfiguration, readSourceFiles } from '../sourceFiles'
import { WorkspaceGraphContext, mergeSnapshotReview } from './workspaceContext'
import { Catalog, domainOf, TraceGraph, TraceNode } from './types'
const InteractiveGraph = lazy(() => import('./InteractiveGraph'))
import { matchingNodes } from './graphModel'
const Companion = lazy(() => import('./Companion'))
const CollaborationPanel = lazy(() => import('./CollaborationPanel'))
const AdminModule = lazy(() => import('./AdminModule'))
const GraphDataTable = lazy(() => import('./GraphDataTable'))
const ContextualSearch = lazy(() => import('./ContextualSearch'))
const DomainOverview = lazy(() => import('./DomainOverview'))
import EvidenceTabs from './EvidenceTabs'
import SessionBar from '../components/SessionBar'
const ReviewPanel = lazy(() => import('../components/ReviewPanel'))
const AnalysisPage = lazy(() => import('../components/AnalysisPage'))
const QualityPage = lazy(() => import('../components/QualityPage'))
const SecurityPage = lazy(() => import('../components/SecurityPage'))
const SupplyChainPanel = lazy(() => import('./SupplyChainPanel'))
const ProductLinePanel = lazy(() => import('./ProductLinePanel'))
const ChangeWorkbench = lazy(() => import('./ChangeWorkbench'))
import MenuBar from './vs/MenuBar'
import QuickLaunch from './vs/QuickLaunch'
import ToolWindow from './vs/ToolWindow'
import Splitter from './vs/Splitter'
import SolutionExplorer, { ExplorerItem, resourceFolders } from './vs/SolutionExplorer'
import BottomPanel, { BottomTab, ErrorItem, OutputLine } from './vs/BottomPanel'
import StatusBar from './vs/StatusBar'
import { Command, Menu } from './vs/commands'
import { DEFAULT_LAYOUT, loadLayout, loadTheme, saveLayout, saveTheme, ShellLayout, ShellTheme } from './vs/layout'
import './workspace.css'
import './siemens-ui.css'
import './graphContext.css'
import './vs/vs-theme.css'

type View = 'graph' | 'resources' | 'activity' | 'review' | 'connections' | 'admin' | 'analysis' | 'quality' | 'security' | 'supplychain' | 'changes' | 'optimization'
const DOMAINS = [['AM', 'Architecture'], ['RM', 'Requirements'], ['CM', 'Change management'], ['QM', 'Quality management'], ['TRS', 'Tracked resources']] as const
const viewIcons: Record<View, JSX.Element> = {
  graph: <Network size={14} className="vs-icon-blue" />, resources: <Table2 size={14} className="vs-icon-blue" />, activity: <History size={14} className="vs-icon-purple" />,
  review: <ShieldCheck size={14} className="vs-icon-green" />, changes: <GitPullRequest size={14} className="vs-icon-purple" />, supplychain: <Boxes size={14} className="vs-icon-orange" />,
  analysis: <FileCode2 size={14} className="vs-icon-blue" />, optimization: <Workflow size={14} className="vs-icon-orange" />, quality: <Gauge size={14} className="vs-icon-green" />,
  security: <Shield size={14} className="vs-icon-red" />, connections: <Plug size={14} className="vs-icon-muted" />, admin: <Settings size={14} className="vs-icon-muted" />,
}
const viewLabels: Record<View, string> = {
  graph: 'Graph explorer', resources: 'Resource index', activity: 'Change & delivery', review: 'Review center', changes: 'Change workbench',
  supplychain: 'Supply-chain lineage', analysis: 'Source analysis', optimization: 'Product-line optimization', quality: 'Quality assessment',
  security: 'Security patterns', connections: 'Connections', admin: 'Administration',
}

export default function Workspace() {
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [source, setSource] = useState('')
  const [review, setReview] = useState<ReviewRecord | null>(null)
  const [view, setView] = useState<View>('graph')
  const [selected, setSelected] = useState<TraceNode | null>(null)
  const [highlighted, setHighlighted] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [resourceQuery, setResourceQuery] = useState('')
  const [resourceDomain, setResourceDomain] = useState('ALL')
  const [explorerMode, setExplorerMode] = useState<'overview' | 'graph' | 'table'>('graph')
  const [companionOpen, setCompanionOpen] = useState(false)
  const [companionActivated, setCompanionActivated] = useState(false)
  const [tableActivated, setTableActivated] = useState(false)
  const [changesActivated, setChangesActivated] = useState(false)
  useEffect(() => { if (explorerMode === 'table') setTableActivated(true) }, [explorerMode])
  useEffect(() => { if (companionOpen) setCompanionActivated(true) }, [companionOpen])
  const [uploadLabel, setUploadLabel] = useState('')
  const [notice, setNotice] = useState('')
  // Visual Studio shell state: open documents, docked tool windows, layout and output log.
  const [documents, setDocuments] = useState<View[]>(['graph'])
  const [layout, setLayout] = useState<ShellLayout>(loadLayout)
  const [theme, setTheme] = useState<ShellTheme>(loadTheme)
  const [bottomTab, setBottomTab] = useState<BottomTab>('output')
  const [explorerQuery, setExplorerQuery] = useState('')
  const [output, setOutput] = useState<OutputLine[]>([])
  const outputId = useRef(0)
  const history = useRef<{ stack: View[]; index: number }>({ stack: ['graph'], index: 0 })
  const [, setHistoryVersion] = useState(0)
  const quickLaunch = useRef<HTMLInputElement>(null)
  const folderInput = useRef<HTMLInputElement | null>(null)
  const session = useReviewSession()
  const graph = (review?.result || null) as TraceGraph | null
  const log = useCallback((text: string, level: OutputLine['level'] = 'info') => {
    setOutput(lines => [...lines.slice(-499), { id: ++outputId.current, at: Date.now(), text, level }])
  }, [])
  const updateLayout = useCallback((patch: Partial<ShellLayout>) => setLayout(current => ({ ...current, ...patch })), [])
  useEffect(() => saveLayout(layout), [layout])
  useEffect(() => { saveTheme(theme); document.documentElement.dataset.ixColorSchema = theme }, [theme])
  const updateReview = (record: ReviewRecord) => setReview(current => mergeSnapshotReview(current, record))
  useEffect(() => subscribeReviewChanges(record => setReview(current =>
    current?.id === record.id && current.sessionToken === record.sessionToken ? mergeSnapshotReview(current, record) : current)), [])
  useEffect(() => setHighlighted([]), [graph])
  useEffect(() => {
    const clearExpired = () => {
      if (review && (!session || review.sessionToken !== session.token || Math.min(session.deadline, session.absoluteDeadline) <= Date.now())) {
        setReview(null); setSelected(null); setUploadLabel(''); setNotice('')
      }
    }
    clearExpired()
    const timer = setInterval(clearExpired, 1000)
    return () => clearInterval(timer)
  }, [review, session])
  useEffect(() => {
    requestJson('/api/v1/workspace/catalog').then(data => { setCatalog(data); setSource(data.sources[0]?.id || ''); log(`Loaded workspace catalog: ${data.sources.length} source(s), ${data.providers.length} lifecycle provider(s).`) })
      .catch(cause => setError(cause instanceof Error ? cause.message : 'Central catalog unavailable'))
  }, [log])
  useEffect(() => { if (error) { log(error, 'error'); setBottomTab('errors'); updateLayout({ bottomOpen: true }) } }, [error, log, updateLayout])
  useEffect(() => { if (notice) log(notice, 'warning') }, [notice, log])
  const sync = async () => {
    if (!catalog || !source) return
    setBusy(true); setError('')
    const label = catalog.sources.find(item => item.id === source)?.label || source
    log(`------ Synchronize started: ${label} ------`)
    try {
      const record = await workspaceRequest<ReviewRecord>('sync', { request_id: crypto.randomUUID(), source_id: source,
        include_lifecycle: true }, catalog.settings.request_timeout_seconds)
      setReview(record); setSelected(null); setUploadLabel(''); setNotice('')
      const result = record.result as TraceGraph | null
      log(`Synchronize succeeded: ${result?.nodes.length ?? 0} resources, ${result?.edges.length ?? 0} relationships. Review is ${record.status}.`)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Workspace synchronization failed'); log('========== Synchronize failed ==========', 'error') }
    finally { setBusy(false) }
  }
  const analyzeUpload = async (files: File[]) => {
    if (!files.length || busy) return false
    setBusy(true); setError(''); setNotice('')
    const folder = files[0].webkitRelativePath?.split('/')[0] || 'Uploaded source folder'
    log(`------ Analyze folder started: ${folder} (${files.length} files) ------`)
    try {
      const config = await loadSourceConfiguration()
      const sourceFiles = await readSourceFiles(files, setNotice, config)
      const record = await submitForReview('graph', { files: sourceFiles }, config.request_timeout_seconds)
      setReview(record); setSelected(null); setResourceDomain('CODE'); setExplorerMode('overview')
      setUploadLabel(folder)
      log(`Analyze folder succeeded: ${folder}.`)
      return true
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Folder analysis failed'); return false }
    finally { setBusy(false) }
  }
  const domainCounts = useMemo(() => {
    const counts: Record<string, number> = {}
    graph?.nodes.forEach(node => { const domain = domainOf(node); counts[domain] = (counts[domain] || 0) + 1 })
    return counts
  }, [graph])
  const filteredResources = useMemo(() => (resourceQuery.trim() ? matchingNodes(graph, resourceQuery, Infinity) : graph?.nodes || []).filter(node => resourceDomain === 'ALL' || domainOf(node) === resourceDomain), [graph, resourceQuery, resourceDomain])
  const connectors = graph?.metadata.connectors || []
  const sourceLabel = uploadLabel || catalog?.sources.find(item => item.id === source)?.label || 'Managed workspace'
  const changeDomain = (domain: string) => {
    setResourceDomain(domain)
    setSelected(current => domain === 'ALL' || !current || domainOf(current) === domain ? current : null)
  }
  const explorerActive = ['graph', 'resources', 'analysis', 'quality', 'security'].includes(view)
  const hasOverview = ['analysis', 'quality', 'security'].includes(view) || (view === 'resources' && resourceDomain !== 'ALL')
  const selectResource = (node: TraceNode | null) => { setSelected(node); if (node) setCompanionOpen(true) }
  const titleFor = (target: View) => target === 'resources' && view === 'resources' && resourceDomain !== 'ALL' ? `${resourceDomain} lifecycle context` : viewLabels[target]
  const navigate = (target: View, record = true) => {
    setView(target)
    setDocuments(current => current.includes(target) ? current : [...current, target])
    if (record) {
      const { stack, index } = history.current
      if (stack[index] !== target) { history.current = { stack: [...stack.slice(0, index + 1), target].slice(-50), index: Math.min(index + 1, 49) }; setHistoryVersion(value => value + 1) }
    }
    if (target === 'changes') setChangesActivated(true)
    if (target === 'resources' || target === 'graph') changeDomain('ALL')
    if (target === 'graph') setExplorerMode('graph')
    if (['analysis', 'quality', 'security'].includes(target)) { changeDomain('CODE'); setExplorerMode('overview') }
    if (target === 'resources') setExplorerMode('table')
  }
  const openDomain = (id: string) => {
    if (id === 'CM') { navigate('changes'); return }
    navigate('resources'); changeDomain(id); setResourceQuery(''); setExplorerMode('overview')
  }
  const goHistory = (step: number) => {
    const { stack, index } = history.current
    const next = index + step
    if (next < 0 || next >= stack.length) return
    history.current = { stack, index: next }
    setHistoryVersion(value => value + 1)
    navigate(stack[next], false)
  }
  const closeDocument = (target: View) => {
    if (documents.length <= 1) return
    const index = documents.indexOf(target)
    const remaining = documents.filter(item => item !== target)
    setDocuments(remaining)
    if (target === view) navigate(remaining[Math.min(index, remaining.length - 1)])
  }
  const changeSource = (value: string) => { setSource(value); setReview(null); setSelected(null); setUploadLabel(''); setNotice('') }
  const openFolder = () => folderInput.current?.click()
  const toggleBottom = (tab?: BottomTab) => {
    if (tab && (!layout.bottomOpen || bottomTab !== tab)) { setBottomTab(tab); updateLayout({ bottomOpen: true }); return }
    updateLayout({ bottomOpen: !layout.bottomOpen })
  }
  const canSync = !!source && !busy && !!catalog

  const errors: ErrorItem[] = [
    ...(error ? [{ id: 'error', level: 'error' as const, description: error, source: 'Workspace', action: { label: 'Dismiss', run: () => setError('') } }] : []),
    ...connectors.filter((item: any) => item.status !== 'ready').map((item: any) => ({ id: `connector-${item.id}`, level: 'warning' as const,
      description: `${item.label || item.id} is ${item.status}. Review connection evidence before making impact claims.`, source: `Connection · ${item.domain || 'provider'}`,
      action: { label: 'View connections', run: () => navigate('connections') } })),
    ...(notice ? [{ id: 'notice', level: 'warning' as const, description: notice, source: 'Folder analysis' }] : []),
  ]

  const viewCommands: Command[] = (Object.keys(viewLabels) as View[]).map(id => ({ id: `view.${id}`, label: viewLabels[id], icon: viewIcons[id], run: () => navigate(id), keywords: 'open page document' }))
  const domainCommands: Command[] = DOMAINS.map(([id, label]) => ({ id: `domain.${id}`, label: `${label} (${id})`, run: () => openDomain(id), keywords: 'lifecycle domain' }))
  const toolCommands: Record<string, Command> = {
    explorer: { id: 'tool.explorer', label: 'Solution Explorer', shortcut: 'Ctrl+Alt+L', checked: layout.explorerOpen, icon: <LayoutPanelLeft size={13} />, run: () => updateLayout({ explorerOpen: !layout.explorerOpen }) },
    companion: { id: 'tool.companion', label: 'Agent & inspector', shortcut: 'F4', checked: companionOpen, icon: <PanelRight size={13} />, run: () => setCompanionOpen(value => !value), keywords: 'properties companion ai' },
    output: { id: 'tool.output', label: 'Output', shortcut: 'Ctrl+Alt+O', checked: layout.bottomOpen && bottomTab === 'output', icon: <PanelBottom size={13} />, run: () => toggleBottom('output') },
    errors: { id: 'tool.errors', label: 'Error List', checked: layout.bottomOpen && bottomTab === 'errors', icon: <AlertCircle size={13} />, run: () => toggleBottom('errors') },
    session: { id: 'tool.session', label: 'Review session', checked: layout.bottomOpen && bottomTab === 'session', icon: <History size={13} />, run: () => toggleBottom('session') },
  }
  const syncCommand: Command = { id: 'analyze.sync', label: busy ? 'Synchronizing…' : 'Synchronize', shortcut: 'F5', disabled: !canSync, icon: <Play size={13} className="vs-icon-green" />, run: sync, keywords: 'start run analyze' }
  const openFolderCommand: Command = { id: 'file.open', label: 'Open Folder…', shortcut: 'Ctrl+Shift+Alt+O', disabled: busy, icon: <FolderOpen size={13} className="vs-icon-folder" />, run: openFolder, keywords: 'upload analyze local' }
  const menus: Menu[] = [
    { label: 'File', items: [openFolderCommand, syncCommand, 'separator', { id: 'file.end', label: 'End review session', disabled: !session, run: () => { endSession().catch(cause => setError(cause instanceof Error ? cause.message : 'Session action failed')) } }] },
    { label: 'View', items: [toolCommands.explorer, toolCommands.companion, toolCommands.output, toolCommands.errors, toolCommands.session, 'separator',
      ...viewCommands.filter(command => ['view.graph', 'view.resources', 'view.activity', 'view.supplychain'].includes(command.id)), 'separator',
      { id: 'view.back', label: 'Navigate Backward', shortcut: 'Alt+←', icon: <ArrowLeft size={13} />, disabled: history.current.index === 0, run: () => goHistory(-1) },
      { id: 'view.forward', label: 'Navigate Forward', shortcut: 'Alt+→', icon: <ArrowRight size={13} />, disabled: history.current.index >= history.current.stack.length - 1, run: () => goHistory(1) }] },
    { label: 'Analyze', items: [syncCommand, 'separator', ...viewCommands.filter(command => ['view.analysis', 'view.quality', 'view.security', 'view.optimization'].includes(command.id)), 'separator', ...domainCommands] },
    { label: 'Review', items: viewCommands.filter(command => ['view.review', 'view.changes'].includes(command.id)) },
    { label: 'Tools', items: [viewCommands.find(command => command.id === 'view.connections')!, { ...viewCommands.find(command => command.id === 'view.admin')!, label: 'Options (Administration)…' }, 'separator',
      { id: 'tools.dark', label: 'Dark theme', checked: theme === 'dark', icon: <Moon size={13} />, run: () => setTheme('dark'), keywords: 'color theme' },
      { id: 'tools.light', label: 'Light theme', checked: theme === 'light', icon: <Sun size={13} />, run: () => setTheme('light'), keywords: 'color theme' }] },
    { label: 'Window', items: [
      { id: 'window.reset', label: 'Reset Window Layout', run: () => { setLayout(DEFAULT_LAYOUT); setCompanionOpen(false) }, keywords: 'dock panels' },
      { id: 'window.closeall', label: 'Close All Documents but This', disabled: documents.length <= 1, run: () => setDocuments([view]) }] },
  ]
  const allCommands = [...viewCommands, ...domainCommands, ...Object.values(toolCommands), syncCommand, openFolderCommand,
    ...menus.flatMap(menu => menu.items).filter((item): item is Command => item !== 'separator')]

  // Visual Studio keyboard shortcuts.
  const shortcutHandler = useRef<(event: KeyboardEvent) => void>(() => undefined)
  shortcutHandler.current = (event: KeyboardEvent) => {
    const key = event.key.toLowerCase()
    const typing = (event.target as HTMLElement | null)?.closest?.('input, textarea, select, [contenteditable=true]')
    if (event.ctrlKey && !event.altKey && key === 'q') { event.preventDefault(); quickLaunch.current?.focus() }
    else if (event.ctrlKey && !event.altKey && key === ';') { event.preventDefault(); updateLayout({ explorerOpen: true }); requestAnimationFrame(() => document.querySelector<HTMLInputElement>('[data-explorer-search]')?.focus()) }
    else if (event.ctrlKey && event.altKey && key === 'l') { event.preventDefault(); toolCommands.explorer.run() }
    else if (event.ctrlKey && event.altKey && key === 'o' && !event.shiftKey) { event.preventDefault(); toolCommands.output.run() }
    else if (event.ctrlKey && event.altKey && event.shiftKey && key === 'o') { event.preventDefault(); openFolder() }
    else if (event.key === 'F4' && !typing) { event.preventDefault(); toolCommands.companion.run() }
    else if (event.key === 'F5' && !event.ctrlKey && canSync) { event.preventDefault(); sync() }
    else if (event.altKey && !typing && event.key === 'ArrowLeft') { event.preventDefault(); goHistory(-1) }
    else if (event.altKey && !typing && event.key === 'ArrowRight') { event.preventDefault(); goHistory(1) }
  }
  useEffect(() => {
    const listener = (event: KeyboardEvent) => shortcutHandler.current(event)
    window.addEventListener('keydown', listener)
    return () => window.removeEventListener('keydown', listener)
  }, [])

  const page = (id: View, extra: Partial<ExplorerItem> = {}): ExplorerItem => ({ id: `page/${id}`, label: viewLabels[id], icon: viewIcons[id], active: view === id && (id !== 'resources' || resourceDomain === 'ALL'), open: () => navigate(id), ...extra })
  const explorerItems: ExplorerItem[] = useMemo(() => [
    { id: 'views', label: 'Workspace', children: (['graph', 'resources', 'activity', 'review', 'changes', 'supplychain'] as View[]).map(id => page(id)) },
    { id: 'domains', label: 'Lifecycle domains', children: DOMAINS.map(([id, label]) => ({ id: `domain/${id}`, label, detail: String(domainCounts[id] || 0), icon: <CircleDot size={13} className="vs-icon-muted" />,
      active: (view === 'resources' && resourceDomain === id) || (id === 'CM' && view === 'changes'), open: () => openDomain(id) })) },
    { id: 'analysis', label: 'Source analysis', children: [page('analysis', { label: 'Source overview' }), page('optimization'), page('quality'), page('security')] },
    { id: 'resources', label: 'Resources', detail: graph ? graph.nodes.length.toLocaleString() : 'not synchronized',
      children: graph ? resourceFolders(graph, explorerQuery, selectResource, () => navigate('resources')) : [{ id: 'resources/empty', label: 'Synchronize to load resources (F5)', icon: <Play size={12} className="vs-icon-green" />, open: () => { if (canSync) sync() } }] },
    { id: 'settings', label: 'Settings', children: [page('connections'), page('admin')] },
  // eslint-disable-next-line react-hooks/exhaustive-deps
  ], [view, resourceDomain, domainCounts, graph, explorerQuery, canSync])

  const toolbarButton = (command: Command, label?: string) => <button className="vs-tb-button" onClick={command.run} disabled={command.disabled}
    title={command.shortcut ? `${command.label} (${command.shortcut})` : command.label} aria-label={command.label} aria-pressed={command.checked}>{command.icon}{label && <span>{label}</span>}</button>

  return <WorkspaceGraphContext.Provider value={{ graph, review, sourceLabel, busy, uploaded: !!uploadLabel, notice,
    synchronize: sync, analyzeUpload, select: selectResource, openGraph: () => setExplorerMode('graph') }}>
  <div className={'vs-shell ix-workspace' + (busy ? ' is-busy' : '')} data-theme={theme}>
    <header className="vs-titlebar">
      <span className="vs-logo" aria-label="CodeTrace">CT</span>
      <MenuBar menus={menus} />
      <QuickLaunch ref={quickLaunch} commands={allCommands} />
      <span className="vs-solution-name" title={sourceLabel}>{sourceLabel}</span>
      <span className="vs-titlebar-fill" />
      <button className="vs-title-chip" onClick={() => navigate('connections')} title="Connections"><Plug size={13} />Connections</button>
      <span className="vs-avatar" aria-label="Local reviewer" title="Local reviewer">LR</span>
    </header>
    <div className="vs-toolbar" role="toolbar" aria-label="Standard">
      <span className="vs-toolbar-grip" aria-hidden="true" />
      {toolbarButton(menus[1].items.find(item => item !== 'separator' && item.id === 'view.back') as Command)}
      {toolbarButton(menus[1].items.find(item => item !== 'separator' && item.id === 'view.forward') as Command)}
      <span className="vs-toolbar-sep" />
      {toolbarButton(openFolderCommand)}
      <span className="vs-toolbar-sep" />
      <select className="vs-combo" aria-label="Managed source" value={source} disabled={busy} onChange={event => changeSource(event.target.value)}>
        {catalog?.sources.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
      </select>
      <button className="vs-tb-button vs-start" onClick={sync} disabled={!canSync} title="Synchronize (F5)" aria-label={busy ? 'Synchronizing' : 'Synchronize'}>
        {busy ? <RefreshCw size={13} className="vs-spin" /> : <Play size={13} className="vs-icon-green" fill="currentColor" />}<span>{busy ? 'Synchronizing' : 'Synchronize'}</span>
      </button>
      <span className="vs-toolbar-sep" />
      {toolbarButton(viewCommands.find(command => command.id === 'view.review')!)}
      {toolbarButton(viewCommands.find(command => command.id === 'view.changes')!)}
      <span className="vs-toolbar-fill" />
      {toolbarButton(toolCommands.explorer)}
      {toolbarButton(toolCommands.output)}
      {toolbarButton(toolCommands.companion)}
    </div>
    <input ref={element => { folderInput.current = element; element?.setAttribute('webkitdirectory', '') }} type="file" multiple hidden aria-hidden="true" tabIndex={-1}
      onChange={event => { const files = Array.from(event.target.files || []); event.target.value = ''; if (files.length) { analyzeUpload(files); navigate('analysis') } }} />
    <div className="vs-body" style={{ gridTemplateColumns: `${layout.explorerOpen ? `${layout.explorerWidth}px 4px` : ''} minmax(0, 1fr) ${companionOpen ? `4px ${layout.companionWidth}px` : ''}`.trim() }}>
      {layout.explorerOpen && <>
        <ToolWindow title="Solution Explorer" onClose={() => updateLayout({ explorerOpen: false })} className="vs-dock-left">
          <SolutionExplorer solutionLabel={sourceLabel} solutionDetail={review ? `snapshot ${String(graph?.metadata.snapshot_id || review.result_digest).slice(0, 8)}` : ''}
            items={explorerItems} query={explorerQuery} onQuery={setExplorerQuery} selectedNodeId={selected?.id || null} />
        </ToolWindow>
        <Splitter orientation="vertical" size={layout.explorerWidth} min={180} max={560} onResize={explorerWidth => updateLayout({ explorerWidth })} label="Resize Solution Explorer" />
      </>}
      <div className="vs-center">
        <div className="vs-document-well">
          <div className="vs-doc-tabs" role="tablist" aria-label="Open documents">
            {documents.map(id => <div key={id} role="presentation" className={'vs-doc-tab' + (id === view ? ' active' : '')}>
              <button role="tab" aria-selected={id === view} onClick={() => navigate(id)} onAuxClick={event => { if (event.button === 1) closeDocument(id) }} title={titleFor(id)}>
                {viewIcons[id]}<span>{titleFor(id)}</span>
              </button>
              {documents.length > 1 && <button className="vs-doc-close" aria-label={`Close ${titleFor(id)}`} title="Close" onClick={() => closeDocument(id)}><X size={12} /></button>}
            </div>)}
          </div>
          <main className="vs-document workspace-content" id="main-content" aria-label={titleFor(view)}>
            {error && <div className="vs-infobar error" role="alert"><AlertCircle size={15} /><span>{error}</span><button className="vs-link-button" onClick={() => toggleBottom('errors')}>Show Error List</button><button aria-label="Dismiss error" className="vs-icon-button" onClick={() => setError('')}><X size={13} /></button></div>}
            {graph && connectors.some((item: any) => item.status !== 'ready') && <div className="vs-infobar caution"><AlertCircle size={15} /><span>Some lifecycle connections are partial or unavailable. Review connection evidence before making impact claims.</span><button className="vs-link-button" onClick={() => navigate('connections')}>View status</button></div>}
            {!review && !busy && !['admin', 'connections'].includes(view) && <div className="vs-infobar info"><Sparkles size={15} /><span>No snapshot loaded for <b>{sourceLabel}</b>. Press F5 or use Synchronize to analyze it, or open a local folder.</span><button className="vs-link-button" onClick={sync} disabled={!canSync}>Synchronize</button><button className="vs-link-button" onClick={openFolder}>Open Folder…</button></div>}
            <Suspense fallback={<p role="status" className="vs-loading">Loading workspace tools...</p>}>
            {changesActivated && <div hidden={view !== 'changes'}><ChangeWorkbench graph={graph} review={review} catalog={catalog} selected={selected} active={view === 'changes'} /></div>}
            {view === 'optimization' && <ProductLinePanel key={review ? `${review.sessionToken}:${review.id}:${review.result_digest}` : 'empty'} review={review} catalog={catalog} onSelect={node => { selectResource(node); navigate('graph') }} />}
            {view === 'supplychain' && <SupplyChainPanel key={review ? `${review.sessionToken}:${review.id}:${graph?.metadata.snapshot_id}` : 'empty'} graph={graph} review={review} />}
            <div className="explorer-grid companion-closed" style={{ display: explorerActive ? undefined : 'none' }}><div className="explorer-left">
              <div className="evidence-tab-row"><EvidenceTabs value={explorerMode} onChange={setExplorerMode} overview={hasOverview ? view === 'security' ? 'Findings' : view === 'quality' ? 'Assessment' : 'Overview' : undefined} /></div>
              {explorerMode === 'overview' && <div role="tabpanel" id="evidence-overview-panel" aria-labelledby="evidence-overview-tab">{view === 'analysis' && <AnalysisPage />}{view === 'quality' && <QualityPage />}{view === 'security' && <SecurityPage />}{view === 'resources' && <DomainOverview graph={graph} domain={resourceDomain} onSelect={selectResource} onConnections={() => navigate('connections')} />}</div>}
              {explorerMode !== 'overview' && graph && resourceDomain !== 'ALL' && !domainCounts[resourceDomain] && <div className="vs-infobar caution"><span>No {resourceDomain} resources imported.</span><button className="vs-link-button" onClick={() => navigate('connections')}>Configure connections</button></div>}
              <div role="tabpanel" id="evidence-graph-panel" aria-labelledby="evidence-graph-tab" hidden={explorerMode !== 'graph'}>
                <details className="description-search"><summary>Search by description</summary><ContextualSearch review={review} graph={graph} onSelect={selectResource} onHighlight={setHighlighted} domain={resourceDomain} /></details>
                <InteractiveGraph graph={graph} selected={selected?.id || null} onSelect={selectResource} busy={busy} highlighted={highlighted} active={explorerActive && explorerMode === 'graph'} domainFilter={resourceDomain} onDomainChange={changeDomain} /></div>
              {(tableActivated || explorerMode === 'table') && <section className="resource-panel" role="tabpanel" id="evidence-table-panel" aria-labelledby="evidence-table-tab" hidden={explorerMode !== 'table'}><div className="data-grid-toolbar"><span>{resourceDomain === 'ALL' ? 'All domains' : resourceDomain}</span><div className="index-search"><Search size={14} /><input aria-label="Filter resource index" placeholder="Filter resources…" value={resourceQuery} onChange={event => setResourceQuery(event.target.value)} /></div></div>
                <GraphDataTable graph={graph} resources={filteredResources} onSelect={selectResource} /></section>}
            </div></div>
            {view === 'activity' && <div className="activity-grid"><section className="plain-panel"><div className="section-title"><div><h2>Lifecycle change feed</h2></div><Activity size={20} /></div>
              {graph?.trs_events?.length ? [...graph.trs_events].reverse().map(event => <div className="timeline-event" key={event.id}><div className={'event-dot ' + event.action.toLowerCase()} /><div><span className="event-label">{event.action} <small>#{event.order}</small></span><button onClick={() => { const node = graph.nodes.find(item => item.id === event.resource_uri); if (node) { selectResource(node); navigate('resources'); changeDomain('ALL'); setExplorerMode('table') } }}>{graph.nodes.find(item => item.id === event.resource_uri)?.label || event.resource_uri}</button><p>{event.provider_id} · {event.at ? new Date(event.at).toLocaleString() : 'Time not supplied by provider'}</p></div></div>) : <div className="empty-section"><Activity size={25} /><h3>No imported TRS events yet.</h3><p>Configure a TRS endpoint or RDF export centrally. Change order, checkpoints, and deletion tombstones appear here after sync.</p></div>}
              <div className="checkpoint-list">{connectors.filter((item: any) => item.domain === 'TRS').map((item: any) => <div key={item.id}><strong>{item.label}</strong><span>Checkpoint {item.checkpoint?.latest_order ?? 'unavailable'} · {item.status}</span></div>)}</div></section>
              <section className="plain-panel"><div className="section-title"><div><h2>Build evidence</h2></div><Workflow size={20} /></div>{graph?.pipeline_runs?.length ? graph.pipeline_runs.map(run => <div className="pipeline-run" key={run.id}><CheckCircle2 size={18} /><div><strong>{run.label}</strong><p>{run.branch} · {run.revision?.slice(0, 8)}</p></div><span className={'pipeline-status ' + (run.matches_revision ? 'matched' : '')}>{run.status}</span><small>{run.matches_revision ? 'Matches indexed revision' : 'Different revision'}</small></div>) : <div className="empty-section"><Workflow size={25} /><h3>No build evidence imported</h3><p>Add GitLab CI connections to the central catalog. Build status is linked only when its revision matches the source.</p></div>}</section></div>}
            {view === 'review' && <section className="review-center"><div className="section-title"><div><h2>Snapshot decision</h2></div><ShieldCheck size={22} /></div>{review ? <><div className="review-summary"><CircleDot size={18} /><div><strong>{graph?.metadata.source_label}</strong><p>{graph?.nodes.length} resources · {graph?.edges.length} relationships · revision {String(graph?.metadata.revision || 'unversioned').slice(0, 12)}</p></div><span className={'status-pill ' + review.status}>{review.status}</span></div><ReviewPanel key={review.id} review={review} onChange={updateReview} />{graph && <details><summary>Advanced ALM relationship actions</summary><Suspense fallback={<p>Loading link collaboration...</p>}><CollaborationPanel key={review.id} review={review} graph={graph} catalog={catalog} selected={selected} /></Suspense></details>}<div className="review-caveat">Review covers this snapshot. Provider gaps and static-analysis limitations remain visible in its evidence.</div></> : <div className="empty-section">Synchronize a managed source to create a reviewable graph snapshot.</div>}</section>}
            {view === 'admin' && <AdminModule />}
            {view === 'connections' && <Connections catalog={catalog} connectors={connectors} />}
            </Suspense>
          </main>
        </div>
        {layout.bottomOpen && <Splitter orientation="horizontal" size={layout.bottomHeight} min={110} max={600} invert onResize={bottomHeight => updateLayout({ bottomHeight })} label="Resize output panel" />}
        <BottomPanel tab={bottomTab} open={layout.bottomOpen} onTab={setBottomTab} onToggle={() => updateLayout({ bottomOpen: !layout.bottomOpen })} output={output} errors={errors}
          height={layout.bottomHeight} onClearOutput={() => setOutput([])} session={<SessionBar />} />
      </div>
      {companionOpen && <Splitter orientation="vertical" size={layout.companionWidth} min={280} max={720} invert onResize={companionWidth => updateLayout({ companionWidth })} label="Resize Agent and inspector" />}
      {companionActivated && <div className="vs-dock-right" hidden={!companionOpen}>
        <ToolWindow title="Agent & inspector" onClose={() => setCompanionOpen(false)}>
          <Suspense fallback={<p role="status" className="vs-loading">Loading companion…</p>}>
            <Companion graph={graph} review={review} selected={selected} catalog={catalog} onSelect={selectResource} onHighlight={setHighlighted} contextDomain={resourceDomain} onStartChange={() => navigate('changes')} />
          </Suspense>
        </ToolWindow>
      </div>}
    </div>
    <StatusBar busy={busy} error={!!error} graph={graph} review={review} sourceLabel={sourceLabel} errorCount={errors.length}
      onErrors={() => toggleBottom('errors')} onSession={() => toggleBottom('session')} onReview={() => navigate('review')} branch={String(graph?.metadata.revision || '').slice(0, 8)} />
  </div></WorkspaceGraphContext.Provider>
}

function Connections({ catalog, connectors }: { catalog: Catalog | null; connectors: any[] }) {
  return <section className="connections-panel"><div className="connection-intro"><div><p>Manage sources, lifecycle providers and delivery connections in <code>.env.local</code>. Configure session AI in Administration.</p></div><Settings2 size={38} /></div>
    <div className="connection-grid"><ConnectionCard title="Managed repositories" subtitle="MANAGED_REPOSITORIES" icon={<GitBranch size={19} />}>
      {catalog?.sources.map(source => <div className="connection-row" key={source.id}><span><strong>{source.label}</strong><small>{source.kind} · {source.ref || 'Working revision'}</small></span><b>Configured</b></div>)}
    </ConnectionCard><ConnectionCard title="OSLC lifecycle providers" subtitle="OSLC_PROVIDERS" icon={<Network size={19} />}>
      {catalog?.providers.length ? catalog.providers.map(provider => <div className="connection-row" key={provider.id}><span><strong>{provider.label}</strong><small>{provider.domain} · {provider.transport}</small></span><b>{connectors.find(item => item.id === provider.id)?.status || 'Configured'}</b></div>) : <p className="connection-empty">No provider configured. Add AM, RM, CM, TRS, QM or ResourceShape data through managed endpoints or RDF files.</p>}
    </ConnectionCard><ConnectionCard title="Delivery connections" subtitle="CI_PROVIDERS" icon={<Workflow size={19} />}>
      {catalog?.pipelines.length ? catalog.pipelines.map(provider => <div className="connection-row" key={provider.id}><span><strong>{provider.label}</strong><small>{provider.platform}</small></span><b>{connectors.find(item => item.id === provider.id)?.status || 'Configured'}</b></div>) : <p className="connection-empty">No CI connection configured. The GitLab pipeline adapter is available.</p>}
    </ConnectionCard><ConnectionCard title="Central AI defaults" subtitle="AI_PROVIDER · AI_MODEL" icon={<Sparkles size={19} />}>
      <div className="connection-row"><span><strong>{catalog?.ai.provider || 'Loading'}</strong><small>{catalog?.ai.model || 'No model configured'}</small></span><b>{catalog?.ai.provider === 'disabled' ? 'Disabled' : 'Central default'}</b></div><p className="connection-empty">Override session AI in Administration. Graph tools remain available when the model is offline.</p>
    </ConnectionCard></div>
    <div className="connection-guidance"><ShieldCheck size={17} /><div><strong>Configuration is server managed.</strong><p>Use JSON arrays for catalogs. Provider tokens are referenced by environment-variable name. Restart services after changing settings. This local app does not provide account-based administrative access.</p></div></div>
  </section>
}
function ConnectionCard({ title, subtitle, icon, children }: { title: string; subtitle: string; icon: React.ReactNode; children: React.ReactNode }) {
  return <div className="connection-card"><div className="connection-card-heading">{icon}<h3>{title}</h3></div><code>{subtitle}</code>{children}</div>
}
