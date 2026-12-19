import { API_CONFIG } from './config/api'
import { requestJson } from './reviewSession'
import { generatedReason, HEADER_BYTES, IgnoreStack } from './sourceFilters'

export interface SourceConfiguration {
  extensions: string[]
  excludes: string[]
  request_timeout_seconds: number
  max_files: number
  max_payload_bytes: number
  max_file_bytes: number
  graph_preview_nodes: number
  graph_preview_edges: number
  max_trace_manifest_bytes: number
  content_detected_extensions?: Record<string, { pattern: string; sniff_bytes: number; format: string }>
  manifest_extensions?: string[]
  manifest_names?: string[]
  respect_gitignore?: boolean
  skip_generated?: boolean
}

export async function loadSourceConfiguration(): Promise<SourceConfiguration> {
  return requestJson(API_CONFIG.GRAPH.CONFIGURATION)
}

function describeSkipped(skipped: Record<string, string[]>) {
  const labels: Record<string, string> = {
    unsupported: 'excluded or unsupported', gitignored: 'ignored by .gitignore', generated: 'generated or minified',
    oversized: 'over the per-file size limit', non_utf8: 'not UTF-8 text',
  }
  return Object.entries(skipped).filter(([, paths]) => paths.length)
    .map(([reason, paths]) => {
      const examples = ['oversized', 'non_utf8'].includes(reason) ? ` (e.g. ${paths.slice(0, 3).join(', ')})` : ''
      return `${paths.length} ${labels[reason] || reason}${examples}`
    })
}

export async function readSourceFiles(
  files: File[],
  onNotice: (notice: string) => void,
  config?: SourceConfiguration,
) {
  const settings = config || await loadSourceConfiguration()
  const detected = settings.content_detected_extensions || {}
  const manifestExtensions = settings.manifest_extensions || []
  const manifestNames = (settings.manifest_names || []).map(name => name.toLowerCase())
  const respectGitignore = settings.respect_gitignore !== false
  const skipGenerated = settings.skip_generated !== false
  const pathOf = (file: File) => (file.webkitRelativePath || file.name).replace(/\\/g, '/')
  const included = files.filter(file => !pathOf(file).split('/').some(part => settings.excludes.includes(part)))
  const ignores = new IgnoreStack()
  if (respectGitignore) {
    for (const file of included) {
      const path = pathOf(file)
      if (path.split('/').pop() === '.gitignore' && file.size <= 1_000_000) {
        ignores.add(path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '', await file.slice(0, file.size).text())
      }
    }
  }
  const skipped: Record<string, string[]> = { unsupported: [], gitignored: [], generated: [], oversized: [], non_utf8: [] }
  const candidates: File[] = []
  for (const file of included) {
    const path = pathOf(file)
    const name = path.split('/').pop() || path
    const extension = name.includes('.') ? name.slice(name.lastIndexOf('.')).toLowerCase() : ''
    const manifest = manifestExtensions.includes(extension) || manifestNames.includes(name.toLowerCase())
    if (settings.extensions.includes(extension) || manifest) candidates.push(file)
    else if (detected[extension]) {
      // Content-detected formats (IP-XACT XML) are selected only when their header matches.
      const rule = detected[extension]
      const head = await file.slice(0, rule.sniff_bytes).text()
      if (new RegExp(rule.pattern, 'i').test(head)) candidates.push(file)
      else skipped.unsupported.push(path)
    } else skipped.unsupported.push(path)
  }
  const unsupportedTotal = files.length - included.length + skipped.unsupported.length
  const selected: File[] = []
  for (const file of candidates) {
    const path = pathOf(file)
    if (ignores.size && ignores.ignored(path)) { skipped.gitignored.push(path); continue }
    // Oversized files are skipped and reported before their contents are read.
    if (file.size > settings.max_file_bytes) { skipped.oversized.push(path); continue }
    if (skipGenerated && generatedReason(path, await file.slice(0, HEADER_BYTES).text())) {
      skipped.generated.push(path); continue
    }
    selected.push(file)
  }
  if (selected.length > settings.max_files) throw new Error(`Select at most ${settings.max_files} source files (found ${selected.length}). Select a sub-folder or raise MAX_LOCAL_FILES.`)
  if (selected.reduce((sum, file) => sum + file.size, 0) > settings.max_payload_bytes) {
    throw new Error(`Selected source exceeds the ${settings.max_payload_bytes}-byte request limit. Select a sub-folder or raise MAX_LOCAL_PAYLOAD_BYTES.`)
  }
  // Validate before reading; sequential decoding keeps peak memory bounded.
  const result = []
  let bytes = 0
  for (const file of selected) {
    let content: string
    try {
      content = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer())
    } catch {
      skipped.non_utf8.push(pathOf(file))
      continue
    }
    const size = new TextEncoder().encode(content).length
    bytes += size
    if (size > settings.max_file_bytes || bytes > settings.max_payload_bytes) throw new Error('Decoded source exceeds the configured byte limits.')
    result.push({ path: file.webkitRelativePath || file.name, content, size, last_modified: file.lastModified })
  }
  const details = describeSkipped({ ...skipped, unsupported: Array(unsupportedTotal).fill('') })
  onNotice(details.length ? `Skipped ${details.join('; ')}; selected ${result.length} source file(s).` : '')
  if (!result.length) throw new Error('No supported source files were selected.')
  return result
}
