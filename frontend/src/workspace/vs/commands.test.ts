import { describe, expect, it, beforeEach } from 'vitest'
import { searchCommands } from './commands'
import { DEFAULT_LAYOUT, loadLayout, saveLayout } from './layout'

const noop = () => undefined
const commands = [
  { id: 'a', label: 'Graph explorer', run: noop },
  { id: 'b', label: 'Security patterns', run: noop },
  { id: 'c', label: 'Resource index', run: noop, keywords: 'table grid' },
  { id: 'd', label: 'Synchronize', run: noop, disabled: true },
  { id: 'a', label: 'Graph explorer', run: noop },
]

describe('Quick Launch search', () => {
  it('ranks prefix matches before word and keyword matches', () => {
    expect(searchCommands(commands, 'se').map(item => item.id)).toEqual(['b'])
    expect(searchCommands(commands, 'ex').map(item => item.id)).toEqual(['a', 'c'])
    expect(searchCommands(commands, 'grid').map(item => item.id)).toEqual(['c'])
  })
  it('skips disabled and duplicate commands and empty queries', () => {
    expect(searchCommands(commands, 'sync')).toEqual([])
    expect(searchCommands(commands, 'graph')).toHaveLength(1)
    expect(searchCommands(commands, '  ')).toEqual([])
  })
})

describe('window layout persistence', () => {
  const store = new Map<string, string>()
  const localStorage = { getItem: (key: string) => store.get(key) ?? null, setItem: (key: string, value: string) => { store.set(key, value) }, clear: () => store.clear() }
  beforeEach(() => { store.clear(); Object.assign(globalThis, { window: { localStorage } }) })
  it('round-trips and ignores values of the wrong type', () => {
    saveLayout({ ...DEFAULT_LAYOUT, explorerWidth: 333, bottomOpen: true })
    expect(loadLayout()).toEqual({ ...DEFAULT_LAYOUT, explorerWidth: 333, bottomOpen: true })
    localStorage.setItem('codetrace.vs.layout', JSON.stringify({ explorerWidth: 'wide', companionWidth: 500 }))
    expect(loadLayout()).toEqual({ ...DEFAULT_LAYOUT, companionWidth: 500 })
    localStorage.setItem('codetrace.vs.layout', '{broken')
    expect(loadLayout()).toEqual(DEFAULT_LAYOUT)
  })
})
