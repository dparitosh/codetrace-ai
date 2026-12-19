import { KeyboardEvent, useEffect, useRef, useState } from 'react'
import { Check } from 'lucide-react'
import { Command, isCommand, Menu } from './commands'

/** Visual Studio style menu bar (File, View, ...). Click a title to open its
 *  menu; while one is open, hovering another title switches to it. Arrow
 *  keys move between items and menus; Escape closes. */
export default function MenuBar({ menus }: { menus: Menu[] }) {
  const [open, setOpen] = useState<number | null>(null)
  const root = useRef<HTMLElement>(null)
  const titles = useRef<(HTMLButtonElement | null)[]>([])
  useEffect(() => {
    if (open === null) return
    const close = (event: MouseEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(null) }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [open])
  const items = () => Array.from(root.current?.querySelectorAll<HTMLButtonElement>('.vs-menu-popup [role=menuitem]:not([disabled]), .vs-menu-popup [role=menuitemcheckbox]:not([disabled])') || [])
  const focusItem = (index: number) => { const list = items(); list[(index + list.length) % list.length]?.focus() }
  const openMenu = (index: number, focusFirst = false) => {
    const next = (index + menus.length) % menus.length
    setOpen(next)
    titles.current[next]?.focus()
    if (focusFirst) requestAnimationFrame(() => focusItem(0))
  }
  const onTitleKey = (event: KeyboardEvent, index: number) => {
    if (event.key === 'ArrowDown' || event.key === 'Enter' || event.key === ' ') { event.preventDefault(); openMenu(index, true) }
    else if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
      event.preventDefault()
      const step = event.key === 'ArrowRight' ? 1 : -1
      if (open !== null) openMenu(index + step)
      else titles.current[(index + step + menus.length) % menus.length]?.focus()
    }
    else if (event.key === 'Escape') setOpen(null)
  }
  const onPopupKey = (event: KeyboardEvent) => {
    const list = items()
    const current = list.indexOf(document.activeElement as HTMLButtonElement)
    if (event.key === 'ArrowDown') { event.preventDefault(); focusItem(current + 1) }
    else if (event.key === 'ArrowUp') { event.preventDefault(); focusItem(current - 1) }
    else if (event.key === 'Home') { event.preventDefault(); focusItem(0) }
    else if (event.key === 'End') { event.preventDefault(); focusItem(-1) }
    else if (event.key === 'ArrowRight' && open !== null) { event.preventDefault(); openMenu(open + 1, true) }
    else if (event.key === 'ArrowLeft' && open !== null) { event.preventDefault(); openMenu(open - 1, true) }
    else if (event.key === 'Escape' && open !== null) { event.preventDefault(); titles.current[open]?.focus(); setOpen(null) }
    else if (event.key === 'Tab') setOpen(null)
  }
  const run = (command: Command) => { setOpen(null); command.run() }
  return <nav className="vs-menubar" role="menubar" aria-label="Main menu" ref={root}>
    {menus.map((menu, index) => <div className="vs-menu" key={menu.label}>
      <button ref={element => { titles.current[index] = element }} role="menuitem" aria-haspopup="menu" aria-expanded={open === index}
        className={'vs-menu-title' + (open === index ? ' open' : '')} tabIndex={index === 0 ? 0 : -1}
        onClick={() => setOpen(open === index ? null : index)} onMouseEnter={() => { if (open !== null && open !== index) setOpen(index) }}
        onKeyDown={event => onTitleKey(event, index)}>{menu.label}</button>
      {open === index && <div className="vs-menu-popup" role="menu" aria-label={menu.label} onKeyDown={onPopupKey}>
        {menu.items.map((entry, position) => isCommand(entry)
          ? <button key={entry.id} role={entry.checked === undefined ? 'menuitem' : 'menuitemcheckbox'} aria-checked={entry.checked} disabled={entry.disabled}
            className="vs-menu-item" onClick={() => run(entry)}>
            <span className="vs-menu-icon" aria-hidden="true">{entry.checked ? <Check size={13} /> : entry.icon}</span>
            <span className="vs-menu-label">{entry.label}</span>
            <span className="vs-menu-shortcut">{entry.shortcut}</span>
          </button>
          : <div key={`separator-${position}`} role="separator" className="vs-menu-separator" />)}
      </div>}
    </div>)}
  </nav>
}
