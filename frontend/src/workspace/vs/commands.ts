import type { ReactNode } from 'react'

export interface Command {
  id: string
  label: string
  run: () => void
  shortcut?: string
  checked?: boolean
  disabled?: boolean
  icon?: ReactNode
  /** Extra words that Quick Launch should match on. */
  keywords?: string
}
export type MenuEntry = Command | 'separator'
export interface Menu { label: string; items: MenuEntry[] }

export const isCommand = (entry: MenuEntry): entry is Command => entry !== 'separator'

/** Ranks commands for the title-bar search box: prefix matches first, then
 *  word matches, then substring matches anywhere in the label or keywords. */
export function searchCommands(commands: Command[], query: string, limit = 12): Command[] {
  const needle = query.trim().toLowerCase()
  if (!needle) return []
  const scored: { command: Command; score: number }[] = []
  const seen = new Set<string>()
  for (const command of commands) {
    if (seen.has(command.id) || command.disabled) continue
    const label = command.label.toLowerCase()
    const haystack = `${label} ${command.keywords?.toLowerCase() || ''}`
    const score = label.startsWith(needle) ? 0 : label.split(/\W+/).some(word => word.startsWith(needle)) ? 1 : haystack.includes(needle) ? 2 : -1
    if (score < 0) continue
    seen.add(command.id)
    scored.push({ command, score })
  }
  return scored.sort((a, b) => a.score - b.score || a.command.label.localeCompare(b.command.label)).slice(0, limit).map(item => item.command)
}
