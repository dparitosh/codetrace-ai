"""Import extraction and file-level resolution for languages without a parser.

JavaScript/TypeScript, Java/Kotlin/Scala/Groovy, Go, Rust, Ruby and PHP imports
are extracted lexically (comments and string contents masked) and then resolved
against the analysed file set the way each ecosystem's tooling does:

* JS/TS: relative specifiers with extension and ``index`` inference, the
  ``.js``-for-``.ts`` ESM convention, ``tsconfig``/``jsconfig`` ``baseUrl`` and
  ``paths``, and monorepo workspace packages by their ``package.json`` name.
* JVM: ``package`` declarations plus file names give fully-qualified types;
  wildcard imports link to a package node.
* Go: ``go.mod`` module paths map import paths to package directories.
* Rust: ``mod`` declarations and ``crate::``/``super::``/``self::`` paths.
* Ruby ``require_relative`` and PHP includes / PSR-4 ``use`` via ``composer.json``.

Anything that does not resolve to an analysed file becomes one shared
``external`` node per package, so platform and third-party usage stays visible.
"""

from __future__ import annotations

import json
import re
from pathlib import PurePosixPath
from typing import Dict, Iterable, List, Optional, Tuple

JS_EXTENSIONS = ('.ts', '.tsx', '.mts', '.cts', '.js', '.jsx', '.mjs', '.cjs', '.vue', '.svelte', '.d.ts')
JS_FILES = {'.ts', '.tsx', '.mts', '.cts', '.js', '.jsx', '.mjs', '.cjs', '.vue', '.svelte'}
JVM_FILES = {'.java', '.kt', '.kts', '.scala', '.groovy'}
LANGUAGE_OF = {**{ext: 'js' for ext in JS_FILES}, **{ext: 'jvm' for ext in JVM_FILES},
               '.go': 'go', '.rs': 'rust', '.rb': 'ruby', '.php': 'php'}
ASSET_EXTENSIONS = {'.css', '.scss', '.sass', '.less', '.styl', '.svg', '.png', '.jpg', '.jpeg', '.gif', '.webp',
                    '.ico', '.bmp', '.woff', '.woff2', '.ttf', '.otf', '.eot', '.mp3', '.mp4', '.wav', '.webm',
                    '.json', '.md', '.mdx', '.html', '.txt', '.wasm', '.glsl', '.graphql', '.gql', '.yaml', '.yml'}
CONFIG_NAMES = {'package.json', 'tsconfig.json', 'jsconfig.json', 'go.mod', 'cargo.toml', 'composer.json'}

JS_IMPORTS = [
    re.compile(r'\bimport\s+(?:type\s+)?(?:[\w*${}\s,]+?\s+from\s+)?([\'"])([^\'"\n]+)\1'),
    re.compile(r'\bexport\s+(?:type\s+)?(?:\*(?:\s+as\s+\w+)?|\{[^}]*\})\s+from\s+([\'"])([^\'"\n]+)\1'),
    re.compile(r'\brequire\s*\(\s*([\'"])([^\'"\n]+)\1\s*\)'),
    re.compile(r'\bimport\s*\(\s*([\'"])([^\'"\n]+)\1\s*\)'),
]
JVM_PACKAGE = re.compile(r'^\s*package\s+([\w.]+)', re.M)
JVM_IMPORT = re.compile(r'^\s*import\s+(static\s+)?([\w.]+?)(\.\*|\._)?\s*(?:as\s+\w+)?\s*;?\s*$', re.M)
GO_IMPORT_SINGLE = re.compile(r'^[ \t]*import\s+(?:[\w.]+\s+)?"([^"]+)"', re.M)
GO_IMPORT_BLOCK = re.compile(r'^[ \t]*import\s*\(([^)]*)\)', re.M)
GO_PATH = re.compile(r'"([^"]+)"')
RUST_MOD = re.compile(r'^\s*(?:pub(?:\([^)]*\))?\s+)?mod\s+(\w+)\s*;', re.M)
RUST_USE = re.compile(r'\buse\s+((?:crate|super|self)(?:::\w+)+)')
RUST_EXTERN = re.compile(r'\buse\s+(\w+)::')
RUBY_REQUIRE = re.compile(r'\b(require_relative|require)\s*\(?\s*([\'"])([^\'"\n]+)\2')
PHP_INCLUDE = re.compile(r'\b(?:require|include)(?:_once)?\s*\(?\s*(__DIR__\s*\.\s*)?([\'"])([^\'"\n]+)\2')
PHP_USE = re.compile(r'^\s*use\s+(?:function\s+|const\s+)?\\?([A-Za-z_][\w\\]*)', re.M)

DEFINITIONS = {
    'js': [r'\b(?:class|interface|enum|function\*?)\s+([A-Za-z_$][\w$]*)',
           r'\btype\s+([A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*=',
           r'\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s+)?(?:function\b|\([^()]*\)\s*(?::[^=]+)?=>|[A-Za-z_$][\w$]*\s*=>)'],
    'jvm': [r'\b(?:class|interface|enum|record|object|trait)\s+([A-Za-z_][\w]*)',
            r'\bfun\s+(?:<[^>]*>\s*)?(?:[\w.]+\.)?([A-Za-z_][\w]*)\s*\(',
            r'\bdef\s+([A-Za-z_][\w]*)',
            r'^[ \t]*(?:(?:public|private|protected|static|final|abstract|synchronized|native|default)\s+)+'
            r'(?:<[^>]*>\s*)?[\w.<>\[\],? ]+\s+([a-zA-Z_][\w]*)\s*\([^;{]*\)\s*(?:throws\s+[\w., ]+)?\{'],
    'go': [r'^func\s+(?:\([^)]*\)\s*)?([A-Za-z_][\w]*)', r'^type\s+([A-Za-z_][\w]*)\s+(?:struct|interface)\b'],
    'rust': [r'\b(?:fn|struct|enum|trait|union|type)\s+([A-Za-z_][\w]*)', r'\bmacro_rules!\s*([A-Za-z_][\w]*)'],
    'ruby': [r'^\s*(?:class|module|def)\s+(?:self\.)?([A-Za-z_][\w?!]*)'],
    'php': [r'\b(?:class|interface|trait|enum|function)\s+([A-Za-z_][\w]*)'],
}
DEFAULT_DEFINITION = r'\b(?:class|interface|struct|enum|function|func|def)\s+([A-Za-z_][A-Za-z0-9_]*)'


def language_of(path: PurePosixPath) -> Optional[str]:
    name = path.name.lower()
    return 'js' if name.endswith('.d.ts') else LANGUAGE_OF.get(path.suffix.lower())


def definition_patterns(path: PurePosixPath) -> List[re.Pattern]:
    language = language_of(path)
    return [re.compile(pattern, re.M) for pattern in DEFINITIONS.get(language, [DEFAULT_DEFINITION])]


def _pending(graph) -> Dict[str, list]:
    return graph.__dict__.setdefault('_generic_pending', {'imports': [], 'configs': [], 'jvm_packages': {}})


def _in_code(code: str, index: int, evidence: Optional[str] = None) -> bool:
    if evidence is not None:
        while index < len(evidence) and evidence[index] in ' \t':
            index += 1  # Patterns anchored at line start may begin with indentation.
    return bool(code[index:index + 1].strip())


def collect_imports(graph, path: PurePosixPath, evidence: str, code: str, module_id: str) -> bool:
    """Record import facts; False when the language is not handled here."""
    language = language_of(path)
    if language is None:
        return False
    pending = _pending(graph)
    filename = path.as_posix()

    def add(name, line_offset, **extra):
        pending['imports'].append({'source': module_id, 'path': filename, 'language': language, 'name': name,
                                   'line': evidence.count('\n', 0, line_offset) + 1, **extra})

    if language == 'js':
        seen = set()
        for pattern in JS_IMPORTS:
            for match in pattern.finditer(evidence):
                if _in_code(code, match.start(), evidence) and match.start(2) not in seen:
                    seen.add(match.start(2))
                    add(match.group(2), match.start())
    elif language == 'jvm':
        package = JVM_PACKAGE.search(code)
        pending['jvm_packages'][filename] = package.group(1) if package else ''
        for match in JVM_IMPORT.finditer(code):
            add(match.group(2), match.start(), wildcard=bool(match.group(3)), static=bool(match.group(1)))
    elif language == 'go':
        for match in GO_IMPORT_SINGLE.finditer(evidence):
            if _in_code(code, match.start(), evidence):
                add(match.group(1), match.start())
        for block in GO_IMPORT_BLOCK.finditer(evidence):
            if _in_code(code, block.start(), evidence):
                for item in GO_PATH.finditer(block.group(1)):
                    add(item.group(1), block.start(1) + item.start())
    elif language == 'rust':
        for match in RUST_MOD.finditer(code):
            add(match.group(1), match.start(), kind='mod')
        for match in RUST_USE.finditer(code):
            add(match.group(1), match.start(), kind='use')
        for match in RUST_EXTERN.finditer(code):
            if match.group(1) not in {'crate', 'super', 'self', 'std', 'core', 'alloc'}:
                add(match.group(1), match.start(), kind='crate')
            elif match.group(1) in {'std', 'core', 'alloc'}:
                add(match.group(1), match.start(), kind='crate')
    elif language == 'ruby':
        for match in RUBY_REQUIRE.finditer(evidence):
            if _in_code(code, match.start(), evidence):
                add(match.group(3), match.start(), relative=match.group(1) == 'require_relative')
    elif language == 'php':
        for match in PHP_INCLUDE.finditer(evidence):
            if _in_code(code, match.start(), evidence):
                add(match.group(3), match.start(), kind='include')
        for match in PHP_USE.finditer(code):
            add(match.group(1), match.start(), kind='use')
    return True


def collect_config(graph, path: PurePosixPath, source: str) -> None:
    _pending(graph)['configs'].append((path.as_posix(), source))


def _loads_jsonc(text: str):
    """Parse JSON with comments and trailing commas (tsconfig/jsconfig)."""
    out, i, n, in_string = [], 0, len(text), False
    while i < n:
        char = text[i]
        if in_string:
            out.append(char)
            if char == '\\' and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if char == '"':
                in_string = False
        elif char == '"':
            in_string = True
            out.append(char)
        elif text.startswith('//', i):
            while i < n and text[i] != '\n':
                i += 1
            continue
        elif text.startswith('/*', i):
            end = text.find('*/', i + 2)
            i = n if end == -1 else end + 2
            continue
        else:
            out.append(char)
        i += 1
    return json.loads(re.sub(r',(\s*[}\]])', r'\1', ''.join(out)))


def _normalize(parts: Iterable[str]) -> Optional[str]:
    out: List[str] = []
    for part in parts:
        if part == '..':
            if not out:
                return None
            out.pop()
        elif part not in {'', '.'}:
            out.append(part)
    return '/'.join(out)


def _dir(path: str) -> str:
    parent = str(PurePosixPath(path).parent)
    return '' if parent == '.' else parent


def _join(base: str, relative: str) -> Optional[str]:
    return _normalize(base.split('/') + relative.replace('\\', '/').split('/'))


class _Context:
    def __init__(self, graph, files: Dict[str, str], configs: List[Tuple[str, str]], jvm_packages: Dict[str, str]):
        self.graph = graph
        self.files = files  # path -> module id
        self.dirs: Dict[str, List[str]] = {}
        for path in files:
            self.dirs.setdefault(_dir(path), []).append(path)
        self.ts_configs: List[Tuple[str, str, Dict[str, List[str]]]] = []  # (dir, baseUrl dir, paths)
        self.workspaces: Dict[str, Tuple[str, Optional[str]]] = {}  # package name -> (dir, entry)
        self.go_modules: List[Tuple[str, str]] = []  # (module path, dir)
        self.cargo_roots: List[str] = []
        self.cargo_crates: Dict[str, str] = {}
        self.psr4: List[Tuple[str, str]] = []  # (namespace prefix, dir)
        for path, source in configs:
            name = PurePosixPath(path).name.lower()
            base = _dir(path)
            try:
                if name in {'tsconfig.json', 'jsconfig.json'}:
                    options = (_loads_jsonc(source) or {}).get('compilerOptions') or {}
                    base_url = _join(base, options.get('baseUrl', '.')) if isinstance(options.get('baseUrl', '.'), str) else base
                    paths = {key: [value for value in values if isinstance(value, str)]
                             for key, values in (options.get('paths') or {}).items() if isinstance(values, list)}
                    self.ts_configs.append((base, base_url if base_url is not None else base, paths))
                elif name == 'package.json':
                    data = json.loads(source)
                    if isinstance(data, dict) and isinstance(data.get('name'), str):
                        entry = next((data[key] for key in ('source', 'module', 'main', 'types')
                                      if isinstance(data.get(key), str)), None)
                        self.workspaces[data['name']] = (base, entry)
                elif name == 'go.mod':
                    module = re.search(r'^\s*module\s+(\S+)', source, re.M)
                    if module:
                        self.go_modules.append((module.group(1).strip('"'), base))
                elif name == 'cargo.toml':
                    self.cargo_roots.append(base)
                    package = re.search(r'^\[package\][^\[]*?^\s*name\s*=\s*"([^"]+)"', source, re.M | re.S)
                    if package:
                        self.cargo_crates[package.group(1).replace('-', '_')] = base
                elif name == 'composer.json':
                    data = json.loads(source)
                    for section in ('autoload', 'autoload-dev'):
                        for prefix, dirs in ((data.get(section) or {}).get('psr-4') or {}).items():
                            for directory in (dirs if isinstance(dirs, list) else [dirs]):
                                if isinstance(directory, str):
                                    joined = _join(base, directory)
                                    if joined is not None:
                                        self.psr4.append((prefix.rstrip('\\'), joined))
            except (ValueError, AttributeError, TypeError):
                file_id = 'file:' + path
                if file_id in graph.g.nodes:
                    graph.g.nodes[file_id].attrs.update(parse_status='partial', parser_warning='Configuration not parsed')
        self.ts_configs.sort(key=lambda item: -len(item[0]))
        self.go_modules.sort(key=lambda item: -len(item[0]))
        self.psr4.sort(key=lambda item: -len(item[0]))
        self.jvm_types: Dict[str, str] = {}
        self.jvm_packages: Dict[str, List[str]] = {}
        for path, package in jvm_packages.items():
            stem = PurePosixPath(path).stem
            self.jvm_types[(package + '.' if package else '') + stem] = path
            self.jvm_packages.setdefault(package, []).append(path)

    # --- JavaScript / TypeScript ---------------------------------------------
    def js_file(self, candidate: Optional[str]) -> Optional[str]:
        if candidate is None:
            return None
        if candidate in self.files and PurePosixPath(candidate).suffix.lower() in JS_FILES | {'.json'}:
            return candidate
        stem = candidate
        for ext in ('.js', '.jsx', '.mjs', '.cjs'):
            if candidate.endswith(ext):
                stem = candidate[:-len(ext)]  # ESM: import './a.js' from a.ts source
                break
        for base in dict.fromkeys([candidate, stem]):
            for ext in JS_EXTENSIONS:
                if base + ext in self.files:
                    return base + ext
            for ext in JS_EXTENSIONS:
                if f'{base}/index{ext}' in self.files:
                    return f'{base}/index{ext}'
        return None

    def resolve_js(self, fact) -> Tuple[Optional[str], str, str]:
        name = fact['name'].split('?', 1)[0]
        if name.startswith('.'):
            joined = _join(_dir(fact['path']), name)
            found = self.js_file(joined)
            if found is None and PurePosixPath(name).suffix.lower() in ASSET_EXTENSIONS:
                return None, 'asset', name
            return found, 'relative', name
        for base, base_url, paths in self.ts_configs:
            if base and not fact['path'].startswith(base + '/'):
                continue
            for pattern, targets in paths.items():
                if pattern.endswith('*'):
                    if not name.startswith(pattern[:-1]):
                        continue
                    rest = name[len(pattern) - 1:]
                elif pattern != name:
                    continue
                else:
                    rest = ''
                for target in targets:
                    found = self.js_file(_join(base_url, target.replace('*', rest)))
                    if found:
                        return found, 'tsconfig_paths', name
            if paths or base_url != base:
                found = self.js_file(_join(base_url, name))
                if found:
                    return found, 'tsconfig_base_url', name
        package = '/'.join(name.split('/')[:2]) if name.startswith('@') else name.split('/')[0]
        if package in self.workspaces:
            directory, entry = self.workspaces[package]
            rest = name[len(package):].lstrip('/')
            options = [_join(directory, rest)] if rest else []
            options += [_join(directory, 'src/' + rest)] if rest else []
            if not rest:
                options += [_join(directory, entry)] if entry else []
                options += [_join(directory, 'src/index'), _join(directory, 'index')]
            for option in options:
                found = self.js_file(option)
                if found:
                    return found, 'workspace_package', package
        if PurePosixPath(name).suffix.lower() in ASSET_EXTENSIONS:
            return None, 'asset', name
        return None, 'external_package', package.removeprefix('node:')

    # --- JVM ----------------------------------------------------------------
    def resolve_jvm(self, fact) -> Tuple[Optional[str], str, str]:
        name = fact['name']
        if fact.get('wildcard'):
            if name in self.jvm_packages:
                return 'package:' + name, 'package', name
            if name in self.jvm_types:  # import pkg.Outer.* (nested members)
                return self.jvm_types[name], 'type', name
            return None, 'external_package', name
        parts = name.split('.')
        for end in range(len(parts), 0, -1):
            candidate = '.'.join(parts[:end])
            if candidate in self.jvm_types:
                return self.jvm_types[candidate], 'type', candidate
        return None, 'external_package', '.'.join(parts[:-1]) or name

    # --- Go -----------------------------------------------------------------
    def resolve_go(self, fact) -> Tuple[Optional[str], str, str]:
        name = fact['name']
        for module, directory in self.go_modules:
            if name == module or name.startswith(module + '/'):
                rest = name[len(module):].lstrip('/')
                target = '/'.join(part for part in (directory, rest) if part)
                go_files = [p for p in self.dirs.get(target, []) if p.endswith('.go')]
                if go_files:
                    return 'gopackage:' + target, 'go_module', name
                return None, 'not_found', name
        return None, 'external_package', name

    # --- Rust ---------------------------------------------------------------
    def rust_module_dir(self, path: str) -> str:
        stem = PurePosixPath(path).stem
        directory = _dir(path)
        return directory if stem in {'mod', 'lib', 'main'} else '/'.join(p for p in (directory, stem) if p)

    def rust_file(self, directory: str, segments: List[str]) -> Optional[str]:
        for end in range(len(segments), 0, -1):
            base = '/'.join(p for p in [directory] + segments[:end] if p)
            for candidate in (base + '.rs', base + '/mod.rs'):
                if candidate in self.files:
                    return candidate
        return None

    def rust_module_file(self, directory: str) -> Optional[str]:
        """The file that defines the module whose children live in ``directory``."""
        for candidate in (f'{directory}/mod.rs', f'{directory}/lib.rs', f'{directory}/main.rs',
                          f'{directory}.rs'):
            candidate = candidate.lstrip('/')
            if candidate in self.files:
                return candidate
        return None

    def resolve_rust(self, fact) -> Tuple[Optional[str], str, str]:
        name = fact['name']
        if fact.get('kind') == 'crate':
            if name in self.cargo_crates:
                root = self.cargo_crates[name]
                for candidate in ('src/lib.rs', 'lib.rs', 'src/main.rs'):
                    path = '/'.join(p for p in (root, candidate) if p)
                    if path in self.files:
                        return path, 'workspace_crate', name
            return None, 'external_package', name
        if fact.get('kind') == 'mod':
            return self.rust_file(self.rust_module_dir(fact['path']), [name]), 'mod', name
        segments = name.split('::')
        head, rest = segments[0], segments[1:]
        if head == 'crate':
            # The crate root is the nearest ancestor lib.rs/main.rs (Cargo's
            # default src/ layout or an explicit [lib]/[[bin]] path).
            directory = _dir(fact['path'])
            while True:
                if any(f'{directory}/{root}'.lstrip('/') in self.files for root in ('lib.rs', 'main.rs')):
                    break
                if not directory:
                    break
                directory = _dir(directory)
        else:
            directory = self.rust_module_dir(fact['path'])
            if head == 'super':
                directory = _dir(directory)
                while rest and rest[0] == 'super':
                    directory, rest = _dir(directory), rest[1:]
        found = self.rust_file(directory, rest)
        if found is None:
            # `use self::Item` / `use crate::Item`: the item is declared in the module file itself.
            found = fact['path'] if head == 'self' and directory == self.rust_module_dir(fact['path']) \
                else self.rust_module_file(directory)
        return found, 'crate_path', name

    # --- Ruby / PHP -----------------------------------------------------------
    def resolve_ruby(self, fact) -> Tuple[Optional[str], str, str]:
        name = fact['name']
        options = ([_join(_dir(fact['path']), name)] if fact.get('relative') else
                   [_join('lib', name), _join('', name), _join(_dir(fact['path']), name)])
        for option in options:
            for candidate in (option, (option or '') + '.rb'):
                if candidate in self.files:
                    return candidate, 'relative' if fact.get('relative') else 'load_path', name
        return None, 'not_found' if fact.get('relative') else 'external_package', name

    def resolve_php(self, fact) -> Tuple[Optional[str], str, str]:
        name = fact['name']
        if fact.get('kind') == 'include':
            candidate = _join(_dir(fact['path']), name.lstrip('/'))
            return (candidate if candidate in self.files else None), 'relative', name
        for prefix, directory in self.psr4:
            if name == prefix or name.startswith(prefix + '\\'):
                rest = name[len(prefix):].lstrip('\\').replace('\\', '/')
                candidate = '/'.join(p for p in (directory, rest) if p) + '.php'
                if candidate in self.files:
                    return candidate, 'psr4', name
        return None, 'external_package', name.split('\\')[0]


def resolve_generic(graph) -> None:
    pending = graph.__dict__.pop('_generic_pending', None)
    if not pending:
        return
    files = {}
    for key, node in graph.g.nodes.items():
        if node.type == 'module' and 'path' in node.attrs:
            files.setdefault(node.attrs['path'], key)
    context = _Context(graph, files, pending['configs'], pending['jvm_packages'])
    resolvers = {'js': context.resolve_js, 'jvm': context.resolve_jvm, 'go': context.resolve_go,
                 'rust': context.resolve_rust, 'ruby': context.resolve_ruby, 'php': context.resolve_php}
    for fact in pending['imports']:
        target_path, method, label = resolvers[fact['language']](fact)
        if target_path and target_path.startswith(('package:', 'gopackage:')):
            target = _package_node(graph, context, target_path)
            resolved = True
        elif target_path and target_path in files:
            target, resolved = files[target_path], True
        else:
            reason = method if method in {'external_package', 'asset'} else 'not_resolved'
            target = (f"external:{fact['language']}:package:{label}" if reason == 'external_package'
                      else f"asset:{fact['language']}:{label}" if reason == 'asset'
                      else f"external:{fact['language']}:{fact['path']}:{fact['name']}")
            graph.g.upsert_node(target, 'external_symbol', name=label, language=fact['language'],
                                resolved=False, reason=reason)
            resolved = False
        graph.g.add_edge(fact['source'], target, 'imports', name=fact['name'], start=fact['line'],
                         resolved=resolved, resolution=method if resolved else 'unresolved', extraction='heuristic')


def _package_node(graph, context: _Context, reference: str) -> str:
    kind, name = reference.split(':', 1)
    if kind == 'package':
        key, members, language = f'package:jvm:{name}', context.jvm_packages.get(name, []), 'jvm'
    else:
        key, language = f'package:go:{name}', 'go'
        members = [p for p in context.dirs.get(name, []) if p.endswith('.go')]
    if key not in graph.g.nodes:
        graph.g.upsert_node(key, 'namespace', name=name.rsplit('/', 1)[-1].rsplit('.', 1)[-1],
                            qualified_name=name, language=language, declarations=len(members))
        for path in members:
            if path in context.files:
                graph.g.add_edge(context.files[path], key, 'part_of')
    return key
