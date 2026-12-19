export interface ShellLayout {
  explorerOpen: boolean
  explorerWidth: number
  companionWidth: number
  bottomOpen: boolean
  bottomHeight: number
}
export type ShellTheme = 'dark' | 'light'

export const DEFAULT_LAYOUT: ShellLayout = { explorerOpen: true, explorerWidth: 280, companionWidth: 400, bottomOpen: false, bottomHeight: 200 }
const LAYOUT_KEY = 'codetrace.vs.layout'
const THEME_KEY = 'codetrace.vs.theme'

const storage = () => { try { return window.localStorage } catch { return null } }

/** Restores the docked window layout, ignoring stored values of the wrong type. */
export function loadLayout(): ShellLayout {
  try {
    const stored = JSON.parse(storage()?.getItem(LAYOUT_KEY) || '{}')
    const layout = { ...DEFAULT_LAYOUT }
    for (const key of Object.keys(DEFAULT_LAYOUT) as (keyof ShellLayout)[]) {
      if (typeof stored[key] === typeof DEFAULT_LAYOUT[key]) (layout as Record<string, unknown>)[key] = stored[key]
    }
    return layout
  } catch { return { ...DEFAULT_LAYOUT } }
}
export function saveLayout(layout: ShellLayout) { try { storage()?.setItem(LAYOUT_KEY, JSON.stringify(layout)) } catch { /* storage unavailable */ } }
export function loadTheme(): ShellTheme { return storage()?.getItem(THEME_KEY) === 'light' ? 'light' : 'dark' }
export function saveTheme(theme: ShellTheme) { try { storage()?.setItem(THEME_KEY, theme) } catch { /* storage unavailable */ } }
