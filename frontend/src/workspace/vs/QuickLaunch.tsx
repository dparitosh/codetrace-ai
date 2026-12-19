import { forwardRef, useMemo, useState } from 'react'
import { Search } from 'lucide-react'
import { Command, searchCommands } from './commands'

/** The "Search (Ctrl+Q)" box in the Visual Studio title bar. */
const QuickLaunch = forwardRef<HTMLInputElement, { commands: Command[] }>(function QuickLaunch({ commands }, ref) {
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const [focused, setFocused] = useState(false)
  const results = useMemo(() => searchCommands(commands, query), [commands, query])
  const run = (command: Command | undefined) => {
    if (!command) return
    setQuery(''); setActive(0)
    command.run()
  }
  const open = focused && query.trim().length > 0
  return <div className="vs-quick-launch" role="search">
    <Search size={13} aria-hidden="true" />
    <input ref={ref} type="search" placeholder="Search (Ctrl+Q)" aria-label="Search commands and pages" value={query}
      role="combobox" aria-expanded={open} aria-controls="vs-quick-launch-results" aria-autocomplete="list"
      aria-activedescendant={open && results[active] ? `vs-ql-${results[active].id}` : undefined}
      onFocus={() => setFocused(true)} onBlur={() => setTimeout(() => setFocused(false), 120)}
      onChange={event => { setQuery(event.target.value); setActive(0) }}
      onKeyDown={event => {
        if (event.key === 'ArrowDown') { event.preventDefault(); setActive(value => Math.min(results.length - 1, value + 1)) }
        else if (event.key === 'ArrowUp') { event.preventDefault(); setActive(value => Math.max(0, value - 1)) }
        else if (event.key === 'Enter') { event.preventDefault(); run(results[active]); event.currentTarget.blur() }
        else if (event.key === 'Escape') { setQuery(''); event.currentTarget.blur() }
      }} />
    {open && <ul className="vs-quick-launch-results" id="vs-quick-launch-results" role="listbox" aria-label="Search results">
      {results.length ? results.map((command, index) => <li key={command.id} id={`vs-ql-${command.id}`} role="option" aria-selected={index === active}
        className={index === active ? 'active' : ''} onMouseDown={event => { event.preventDefault(); run(command) }} onMouseEnter={() => setActive(index)}>
        <span className="vs-menu-icon" aria-hidden="true">{command.icon}</span><span>{command.label}</span>{command.shortcut && <kbd>{command.shortcut}</kbd>}
      </li>) : <li className="empty" role="option" aria-selected={false} aria-disabled="true">No matching commands</li>}
    </ul>}
  </div>
})
export default QuickLaunch
