import { KeyboardEvent, ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import { ChevronDown, ChevronRight, ChevronsDownUp, Folder, FolderOpen, Layers, Search } from 'lucide-react'
import { classifyNode } from '../nodeAppearance'
import { domainOf, TraceGraph, TraceNode } from '../types'

export interface ExplorerItem {
  id: string
  label: string
  icon?: ReactNode
  /** Small trailing text, e.g. a count. */
  detail?: string
  active?: boolean
  open?: () => void
  children?: ExplorerItem[]
  /** Folder whose children are built only when it is expanded. */
  lazyChildren?: () => ExplorerItem[]
}

interface Row { item: ExplorerItem; depth: number; parent: string | null; expandable: boolean; expanded: boolean }
const LEAF_LIMIT = 200

/** Groups the snapshot's resources by domain, then by classification, as
 *  lazily expanded folders. Each type folder lists at most LEAF_LIMIT items. */
export function resourceFolders(graph: TraceGraph | null, query: string, select: (node: TraceNode) => void, openIndex: () => void): ExplorerItem[] {
  if (!graph) return []
  const needle = query.trim().toLowerCase()
  const byDomain = new Map<string, Map<string, { label: string; color: string; nodes: TraceNode[] }>>()
  for (const node of graph.nodes) {
    if (needle && !node.label.toLowerCase().includes(needle)) continue
    const domain = domainOf(node)
    const kind = classifyNode(node)
    const types = byDomain.get(domain) || new Map()
    byDomain.set(domain, types)
    const bucket = types.get(kind.key) || { label: kind.label, color: kind.color, nodes: [] }
    types.set(kind.key, bucket)
    bucket.nodes.push(node)
  }
  return [...byDomain.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([domain, types]) => ({
    id: `resources/${domain}`, label: domain, detail: String([...types.values()].reduce((sum, bucket) => sum + bucket.nodes.length, 0)),
    children: [...types.entries()].sort(([, a], [, b]) => a.label.localeCompare(b.label)).map(([key, bucket]) => ({
      id: `resources/${domain}/${key}`, label: bucket.label, detail: String(bucket.nodes.length),
      lazyChildren: () => {
        const items: ExplorerItem[] = bucket.nodes.slice(0, LEAF_LIMIT).map(node => ({
          id: `node/${node.id}`, label: node.label, icon: <i className="vs-node-dot" style={{ background: bucket.color }} />, open: () => select(node),
        }))
        if (bucket.nodes.length > LEAF_LIMIT) items.push({ id: `resources/${domain}/${key}/more`, label: `${(bucket.nodes.length - LEAF_LIMIT).toLocaleString()} more… open Resource index`, open: openIndex })
        return items
      },
    })),
  }))
}

export default function SolutionExplorer({ solutionLabel, solutionDetail, items, query, onQuery, selectedNodeId }: {
  solutionLabel: string
  solutionDetail: string
  items: ExplorerItem[]
  query: string
  onQuery: (query: string) => void
  selectedNodeId: string | null
}) {
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set(['solution', 'views', 'domains', 'analysis']))
  const [focused, setFocused] = useState('solution')
  const tree = useRef<HTMLUListElement>(null)
  const searching = query.trim().length > 0
  const root: ExplorerItem = useMemo(() => ({ id: 'solution', label: `Solution '${solutionLabel}'`, detail: solutionDetail, icon: <Layers size={14} className="vs-icon-solution" />, children: items }), [solutionLabel, solutionDetail, items])
  const rows = useMemo(() => {
    const out: Row[] = []
    const walk = (item: ExplorerItem, depth: number, parent: string | null) => {
      const expandable = !!(item.children?.length || item.lazyChildren)
      const isOpen = expandable && (expanded.has(item.id) || (searching && item.id.startsWith('resources')))
      out.push({ item, depth, parent, expandable, expanded: isOpen })
      if (!isOpen) return
      for (const child of item.children || item.lazyChildren?.() || []) walk(child, depth + 1, item.id)
    }
    walk(root, 0, null)
    return out
  }, [root, expanded, searching])
  useEffect(() => { if (!rows.some(row => row.item.id === focused)) setFocused('solution') }, [rows, focused])
  const toggle = (id: string, open?: boolean) => setExpanded(current => {
    const next = new Set(current)
    if (open ?? !next.has(id)) next.add(id); else next.delete(id)
    return next
  })
  const focusRow = (id: string) => {
    setFocused(id)
    const find = () => tree.current?.querySelector<HTMLElement>(`[data-tree-id="${CSS.escape(id)}"]`)
    const row = find()
    if (row) row.focus(); else requestAnimationFrame(() => find()?.focus())
  }
  const activate = (row: Row) => { if (row.item.open) row.item.open(); else if (row.expandable) toggle(row.item.id) }
  const onKeyDown = (event: KeyboardEvent, index: number) => {
    const row = rows[index]
    const move = (to: number) => { event.preventDefault(); const target = rows[Math.max(0, Math.min(rows.length - 1, to))]; if (target) focusRow(target.item.id) }
    if (event.key === 'ArrowDown') move(index + 1)
    else if (event.key === 'ArrowUp') move(index - 1)
    else if (event.key === 'Home') move(0)
    else if (event.key === 'End') move(rows.length - 1)
    else if (event.key === 'ArrowRight') { event.preventDefault(); if (row.expandable && !row.expanded) toggle(row.item.id, true); else if (row.expanded) move(index + 1) }
    else if (event.key === 'ArrowLeft') { event.preventDefault(); if (row.expanded) toggle(row.item.id, false); else if (row.parent) focusRow(row.parent) }
    else if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); activate(row) }
  }
  return <div className="vs-solution-explorer">
    <div className="vs-tool-toolbar">
      <button className="vs-icon-button" title="Collapse All" aria-label="Collapse all" onClick={() => setExpanded(new Set(['solution']))}><ChevronsDownUp size={14} /></button>
    </div>
    <div className="vs-explorer-search"><input type="search" placeholder="Search Solution Explorer (Ctrl+;)" aria-label="Search Solution Explorer" value={query} onChange={event => onQuery(event.target.value)} data-explorer-search /><Search size={13} aria-hidden="true" /></div>
    <ul className="vs-tree" role="tree" aria-label="Solution Explorer" ref={tree}>
      {rows.map((row, index) => {
        const { item } = row
        const selected = item.active || (selectedNodeId !== null && item.id === `node/${selectedNodeId}`)
        const icon = item.icon ?? (row.expandable ? row.expanded ? <FolderOpen size={14} className="vs-icon-folder" /> : <Folder size={14} className="vs-icon-folder" /> : null)
        return <li key={item.id} role="treeitem" aria-level={row.depth + 1} aria-expanded={row.expandable ? row.expanded : undefined} aria-selected={!!selected}
          data-tree-id={item.id} tabIndex={focused === item.id ? 0 : -1} className={'vs-tree-row' + (selected ? ' selected' : '')}
          style={{ paddingLeft: 4 + row.depth * 14 }} onFocus={() => setFocused(item.id)} onKeyDown={event => onKeyDown(event, index)}
          onClick={() => { setFocused(item.id); activate(row) }} onDoubleClick={() => { if (item.open && row.expandable) toggle(item.id) }}>
          <span className="vs-tree-twisty" aria-hidden="true" onClick={event => { if (row.expandable) { event.stopPropagation(); toggle(item.id) } }}>
            {row.expandable ? row.expanded ? <ChevronDown size={12} /> : <ChevronRight size={12} /> : null}
          </span>
          <span className="vs-tree-icon" aria-hidden="true">{icon}</span>
          <span className="vs-tree-label">{item.label}</span>
          {item.detail && <span className="vs-tree-detail">{item.detail}</span>}
        </li>
      })}
    </ul>
  </div>
}
