"""Configurable, language-tolerant software graph construction."""

import ast
import copy
import hashlib
import re
import symtable
import time
import warnings
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, List, Optional, Set, Tuple


@dataclass
class Node:
    id: str
    type: str
    attrs: Dict[str, Any] = field(default_factory=dict)


class GraphLimitExceeded(ValueError):
    """Extraction exceeded the caller's configured graph budget."""


class InMemoryGraph:
    """Small graph API used by the core; NetworkX remains an optional adapter."""
    def __init__(self, max_nodes=None, max_edges=None):
        self.nodes: Dict[str, Node] = {}
        self.edges: Dict[str, List[Tuple[str, str, Dict[str, Any]]]] = {}
        self.max_nodes = max_nodes
        self.max_edges = max_edges
        self.edge_count = 0

    def upsert_node(self, id: str, type: str, **attrs):
        if id in self.nodes:
            self.nodes[id].attrs.update(attrs)
        else:
            if self.max_nodes is not None and len(self.nodes) >= self.max_nodes:
                raise GraphLimitExceeded('Graph node limit exceeded; analyze a smaller source selection')
            self.nodes[id] = Node(id=id, type=type, attrs=attrs)
        return self.nodes[id]

    def add_edge(self, src: str, dst: str, etype: str, **attrs):
        if self.max_edges is not None and self.edge_count >= self.max_edges:
            raise GraphLimitExceeded('Graph edge limit exceeded; analyze a smaller source selection')
        self.edges.setdefault(src, []).append((dst, etype, attrs))
        self.edge_count += 1

    def neighbors(self, id: str) -> List[str]:
        return [dst for dst, _, _ in self.edges.get(id, [])]


@dataclass
class ScanConfig:
    extensions: Optional[Set[str]] = None
    excludes: Set[str] = field(default_factory=lambda: {
        ".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build",
        "target", "bin", "obj", ".idea", ".pytest_cache",
        ".runtime", ".vs", ".vscode", ".gradle", ".mvn", ".tox", ".nox", ".mypy_cache",
        ".ruff_cache", ".next", ".nuxt", ".svelte-kit", ".angular", ".turbo", ".parcel-cache",
        ".cache", "coverage", "htmlcov", "bower_components", "jspm_packages", "vendor", "Pods",
        "DerivedData", ".terraform", "site-packages", "__generated__", "CMakeFiles",
        "cmake-build-debug", "cmake-build-release", "TestResults", "ipch",
    })
    max_file_size: int = 2_000_000
    include_tests: bool = True
    max_nodes: Optional[int] = None
    max_edges: Optional[int] = None
    # Accept `.xml` files whose content declares an IP-XACT namespace even when
    # `.xml` itself is not a configured extension (other XML is not analysed).
    detect_ipxact: bool = True
    # Build manifests (.csproj/.vcxproj/.sln/CMakeLists.txt/compile_commands.json)
    # supply project membership, references and C/C++ include directories.
    include_manifests: bool = True

    def allowed_extensions(self) -> Set[str]:
        return {'.' + value.lower().lstrip('.') for value in (self.extensions or DEFAULT_EXTENSIONS)}

    def sniffs(self, name) -> bool:
        """True when the file's content must be inspected before it is accepted."""
        from .hdl_scanner import IPXACT_EXTENSION
        return (self.detect_ipxact and Path(str(name)).suffix.lower() == IPXACT_EXTENSION
                and IPXACT_EXTENSION not in self.allowed_extensions())

    def is_manifest(self, name) -> bool:
        from .project_scanner import is_manifest
        return self.include_manifests and is_manifest(name)

    def accepts(self, name, content: Optional[str] = None) -> bool:
        if Path(str(name)).suffix.lower() in self.allowed_extensions() or self.is_manifest(name):
            return True
        if content is None or not self.sniffs(name):
            return False
        from .hdl_scanner import is_ipxact
        return is_ipxact(content)


GENERIC_NON_NAMES = {'if', 'for', 'while', 'switch', 'catch', 'return', 'new', 'else', 'super', 'this'}

DEFAULT_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".kt", ".go", ".rs",
    ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".rb", ".php", ".swift",
    ".cxx", ".c++", ".hh", ".hxx", ".ipp", ".inl", ".tpp", ".ixx",
    ".scala", ".sh", ".sql", ".vue", ".svelte", ".mjs", ".cjs", ".mts", ".cts", ".kts", ".groovy",
    ".sv", ".svh", ".v", ".vh",
}


class CodeGraph:
    def __init__(self, config: Optional[ScanConfig] = None):
        self.config = config or ScanConfig()
        self.g = InMemoryGraph(self.config.max_nodes, self.config.max_edges)
        self.last_scan_time: Optional[float] = None
        self.index: Dict[str, Set[str]] = {}
        self._scanners: Dict[str, Callable[[Path, str, str], None]] = {".py": self._scan_python_file}
        self._native_pending = []
        self._hdl_pending = {'definitions': {}, 'references': [], 'vlnv': {}, 'ipxact': [], 'files': []}
        from .native_scanner import LANGUAGES
        from .hdl_scanner import HDL_LANGUAGES, IPXACT_EXTENSION
        self.register_scanner(list(LANGUAGES), self._scan_native_file)
        self.register_scanner(list(HDL_LANGUAGES), self._scan_hdl_file)
        self.register_scanner(IPXACT_EXTENSION, self._scan_ipxact_file)

    def register_scanner(self, extensions, scanner: Callable[[Path, str, str], None]):
        """Register a parser/scanner for one or more extensions."""
        values = [extensions] if isinstance(extensions, str) else extensions
        for extension in values:
            key = extension.lower() if extension.startswith(".") else "." + extension.lower()
            self._scanners[key] = scanner

    def _dispatch(self, path: Path, source: str, file_id: str) -> None:
        if self.config.is_manifest(path):
            from .project_scanner import scan_manifest
            from .generic_scanner import CONFIG_NAMES, collect_config
            if path.name.lower() in CONFIG_NAMES:
                self.g.nodes[file_id].attrs.update(parse_status='manifest', classification='build_manifest')
                collect_config(self, PurePosixPath(path.as_posix()), source)
            else:
                scan_manifest(self, path, source, file_id)
            return
        self._scanners.get(path.suffix.lower(), self._scan_generic_file)(path, source, file_id)

    def _resolve(self) -> None:
        from .project_scanner import resolve_projects
        from .generic_scanner import resolve_generic
        from .native_scanner import resolve_native
        from .hdl_scanner import resolve_hdl
        from .python_resolver import resolve_python
        self.__dict__.pop('_include_directories', None)
        resolve_python(self)
        resolve_projects(self)
        resolve_generic(self)
        resolve_native(self)
        resolve_hdl(self)
        self.__dict__.pop('_include_directories', None)
        self.__dict__.pop('_macro_table', None)

    def scan(self, paths: List[str], excludes: Optional[List[str]] = None, *, reset: bool = True):
        excluded = set(self.config.excludes) | set(excludes or [])
        if reset:
            self.g = InMemoryGraph(self.config.max_nodes, self.config.max_edges)
            self.index.clear()
            self._native_pending.clear()
            for pending in self._hdl_pending.values():
                pending.clear()
            for transient in ('_project_pending', '_native_usings', '_include_directories', '_macro_table', '_generic_pending'):
                self.__dict__.pop(transient, None)
        start = time.time()
        files_scanned = 0
        for base in paths:
            root = Path(base).resolve()
            candidates = [root] if root.is_file() else (p for p in root.rglob("*") if p.is_file())
            for path in candidates:
                if any(part in excluded for part in path.parts):
                    continue
                if (path.suffix.lower() not in self.config.allowed_extensions() and not self.config.sniffs(path)
                        and not self.config.is_manifest(path)):
                    continue
                if not self.config.include_tests and ("test" in path.stem.lower() or "tests" in path.parts):
                    continue
                try:
                    if path.stat().st_size > self.config.max_file_size:
                        continue
                    source = path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                if not self.config.accepts(path, source):
                    continue
                file_id = "file:" + path.as_posix()
                self.g.upsert_node(file_id, "file", path=path.as_posix(), extension=path.suffix.lower(),
                                   file_text_sha256=hashlib.sha256((source.removeprefix("\ufeff") if path.suffix.lower()==".py" else source).encode("utf-8")).hexdigest(),
                                   loc=source.count("\n") + 1, nonempty=bool(source.lstrip('\ufeff').strip()))
                self._dispatch(path, source, file_id)
                files_scanned += 1
        self._resolve()
        self.last_scan_time = time.time()
        return {"seconds": round(self.last_scan_time - start, 3), "files": files_scanned,
                "nodes": len(self.g.nodes), "edges": sum(len(e) for e in self.g.edges.values())}

    def scan_sources(self, sources: List[Dict[str, str]], *, reset: bool = True):
        """Scan source files supplied by a client without requiring server paths."""
        if reset:
            self.g = InMemoryGraph(self.config.max_nodes, self.config.max_edges)
            self.index.clear()
            self._native_pending.clear()
            for pending in self._hdl_pending.values():
                pending.clear()
            for transient in ('_project_pending', '_native_usings', '_include_directories', '_macro_table', '_generic_pending'):
                self.__dict__.pop(transient, None)
        start = time.time()
        files_scanned = 0
        from .native_scanner import LANGUAGES, MacroTable
        table = MacroTable(str(item.get('content', '')) for item in sources
                           if Path(str(item.get('path', ''))).suffix.lower() in LANGUAGES
                           and Path(str(item.get('path', ''))).suffix.lower() != '.cs')
        if table:
            self._macro_table = table
        for source_file in sources:
            name = str(source_file.get("path", "untitled"))
            content = str(source_file.get("content", ""))
            extension = Path(name).suffix.lower()
            if not self.config.accepts(name, content):
                continue
            path = Path(name)
            if any(part in self.config.excludes for part in path.parts):
                continue
            if not self.config.include_tests and ("test" in path.stem.lower() or "tests" in path.parts):
                continue
            if len(content.encode('utf-8')) > self.config.max_file_size:
                raise ValueError(f'Source file exceeds {self.config.max_file_size} bytes: {name}')
            file_id = "file:" + path.as_posix()
            self.g.upsert_node(file_id, "file", path=path.as_posix(), extension=extension,
                               file_text_sha256=hashlib.sha256((content.removeprefix("\ufeff") if extension==".py" else content).encode("utf-8")).hexdigest(),
                               loc=content.count("\n") + 1, nonempty=bool(content.lstrip('\ufeff').strip()))
            self._dispatch(path, content, file_id)
            files_scanned += 1
        self._resolve()
        self.last_scan_time = time.time()
        return {"seconds": round(self.last_scan_time - start, 3), "files": files_scanned,
                "nodes": len(self.g.nodes), "edges": sum(len(e) for e in self.g.edges.values())}

    def prompt_context(self, question: str, top_k: int = 5) -> Dict[str, Any]:
        scores: List[Tuple[str, float]] = []
        q = question.lower().strip()
        tokens = [t for t in re.split(r"[^a-zA-Z0-9_]+", q) if t]
        for nid, node in self.g.nodes.items():
            text = " ".join((nid, str(node.attrs.get("name", "")), str(node.attrs.get("path", "")))).lower()
            score = (3.0 if q and q in text else 0.0) + sum(1.0 for token in tokens if token in text)
            if score:
                scores.append((nid, score))
        scores.sort(key=lambda item: (-item[1], item[0]))
        picked = [nid for nid, _ in scores[:max(0, top_k)]]
        pid = "prompt:" + str(int(time.time() * 1000))
        self.g.upsert_node(pid, "prompt", question=question, ts=time.time())
        for nid in picked:
            self.g.add_edge(pid, nid, "prompted_by")
        return {"question": question, "topK": len(picked), "symbols": picked,
                "snippets": [snippet for nid in picked if (snippet := self._snippet_for(nid))]}

    def _module_id(self, path: Path) -> str:
        # Keep Python import identities compatible with `import package.module`;
        # other languages retain their extension to avoid same-stem collisions.
        return "module:" + (path.with_suffix("") if path.suffix == '.py' else path).as_posix()

    def _scan_python_file(self, p: Path, source: str, file_id: str):
        # A UTF-8 BOM is valid Python source; preserve raw input/digests while
        # matching Python's byte-source decoding before parsing its text.
        source = source.removeprefix('\ufeff')
        try:
            with warnings.catch_warnings():
                # Analysed code is not executed; its SyntaxWarnings (e.g. invalid
                # escape sequences) are not CodeTrace diagnostics.
                warnings.simplefilter('ignore', SyntaxWarning)
                tree = ast.parse(source)
                symbol_table = symtable.symtable(source, str(p), 'exec')
        except (SyntaxError, ValueError):
            self.g.nodes[file_id].attrs['parse_status'] = 'failed'
            self._scan_generic_file(p, source, file_id)
            return
        self.g.nodes[file_id].attrs['parse_status'] = 'parsed'
        module_id = self._module_id(p)
        self.g.upsert_node(module_id, "module", name=p.stem, path=p.as_posix(), language="python")
        self.g.add_edge(file_id, module_id, "defines")
        functions: List[Tuple[str, ast.AST]] = []
        function_by_name: Dict[str, str] = {}
        lexical_owners = {id(tree): module_id}

        def add_variable(owner: str, name: str, line: int, scope: str) -> None:
            variable_id = f"variable:{p.as_posix()}::{owner}::{name}"
            self.g.upsert_node(variable_id, "variable", name=name, path=p.as_posix(), start=line,
                               language="python", scope=scope, owner=owner)
            self.g.add_edge(owner, variable_id, "defines")

        def add_function(node: Any, owner: str, scope: str) -> str:
            function_id = f"function:{p.as_posix()}::{scope}::{node.name}"
            if function_id in self.g.nodes:
                function_id += f'@{node.lineno}'
            # Rename in place for the dump instead of deep-copying the subtree:
            # identical fingerprint, but deepcopy was ~40% of scan time on large repos.
            original_name = node.name
            node.name = '__operation__'
            try:
                fingerprint = hashlib.sha256(ast.dump(node, include_attributes=False).encode()).hexdigest()
            finally:
                node.name = original_name
            self.g.upsert_node(function_id, "function", name=node.name, path=p.as_posix(), start=node.lineno,
                               end=node.end_lineno, implementation_sha256=fingerprint, fingerprint_basis='python_ast_name_normalized',
                               declaration_lines=node.end_lineno - node.lineno + 1,
                               language="python", owner=owner, scope=scope,
                               docstring=ast.get_docstring(node) or "")
            self.g.add_edge(owner, function_id, "defines")
            if owner == module_id:
                function_by_name[node.name] = function_id
            functions.append((function_id, node))
            lexical_owners[id(node)] = function_id
            for argument in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
                add_variable(function_id, argument.arg, argument.lineno, "parameter")
            if node.args.vararg:
                add_variable(function_id, node.args.vararg.arg, node.args.vararg.lineno, "parameter")
            if node.args.kwarg:
                add_variable(function_id, node.args.kwarg.arg, node.args.kwarg.lineno, "parameter")
            for child in _function_body_nodes(node):
                if isinstance(child, (ast.Assign, ast.AnnAssign)):
                    for name in _assigned_names(child):
                        add_variable(function_id, name, child.lineno, 'local')
            return function_id

        for node in _scope_statements(tree.body):
            if isinstance(node, ast.ClassDef):
                class_id = f"class:{p.as_posix()}::{node.name}"
                self.g.upsert_node(class_id, "class", name=node.name, path=p.as_posix(), start=node.lineno,
                                   language="python", owner=module_id, docstring=ast.get_docstring(node) or "")
                self.g.add_edge(module_id, class_id, "defines")
                lexical_owners[id(node)] = class_id
                for base in node.bases:
                    if isinstance(base, ast.Name):
                        self.g.add_edge(class_id, "symbol:" + base.id, "inherits_from", name=base.id)
                for child in _scope_statements(node.body):
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        add_function(child, class_id, f"{node.name}.")
                    elif isinstance(child, (ast.Assign, ast.AnnAssign)):
                        for target in _assigned_names(child):
                            add_variable(class_id, target, child.lineno, "class")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                add_function(node, module_id, "")
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                for target in _assigned_names(node):
                    add_variable(module_id, target, node.lineno, "module")

        # Imports are static dependencies even when lazy or conditional. Traverse
        # every lexical scope without attributing nested imports to module execution.
        class ImportVisitor(ast.NodeVisitor):
            def __init__(visitor):
                visitor.owner = module_id
                visitor.scope = 'module'
                visitor.conditional = 0
                visitor.function_depth = 0
                visitor.lexical_scope = []

            def generic_visit(visitor, node):
                previous = visitor.owner, visitor.scope, visitor.conditional, visitor.function_depth, visitor.lexical_scope
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                    visitor.owner = lexical_owners.get(id(node), visitor.owner)
                    visitor.scope = 'class' if isinstance(node, ast.ClassDef) else 'function'
                    visitor.function_depth += int(not isinstance(node, ast.ClassDef))
                    visitor.lexical_scope = visitor.lexical_scope + [getattr(node, 'name', '<lambda>')]
                conditional = isinstance(node, (ast.If, ast.Try, ast.For, ast.AsyncFor, ast.While, ast.Match, ast.ExceptHandler))
                if conditional:
                    visitor.conditional += 1
                super().generic_visit(node)
                visitor.owner, visitor.scope, visitor.conditional, visitor.function_depth, visitor.lexical_scope = previous

            def visit_Import(visitor, node):
                for item in node.names:
                    visitor.record(node, item.name, 0, [], item.asname or item.name.split('.')[0])

            def visit_ImportFrom(visitor, node):
                visitor.record(node, node.module or '', node.level, [item.name for item in node.names], None)

            def record(visitor, node, name, level, imported, alias):
                self.g.add_edge(visitor.owner, 'module:' + '.' * level + name, 'imports', name=name,
                                relative_level=level, imported_names=imported, start=node.lineno,
                                import_scope=visitor.scope, lazy=visitor.function_depth>0,
                                lexical_scope='.'.join(visitor.lexical_scope) or '<module>',
                                conditional=bool(visitor.conditional), execution='static_not_observed', alias=alias)

        ImportVisitor().visit(tree)

        # Recognize only routes on statically constructed FastAPI/APIRouter objects;
        # arbitrary @object.get decorators are not evidence of an API entrypoint.
        factories = set()
        namespaces = set()
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and node.module == 'fastapi' and not node.level:
                factories.update(item.asname or item.name for item in node.names if item.name in {'FastAPI','APIRouter'})
            elif isinstance(node, ast.Import):
                namespaces.update(item.asname or item.name for item in node.names if item.name == 'fastapi')
        routers = set()
        for node in tree.body:
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(node.value, ast.Call):
                factory = node.value.func
                recognized = (isinstance(factory, ast.Name) and factory.id in factories) or (
                    isinstance(factory, ast.Attribute) and isinstance(factory.value, ast.Name)
                    and factory.value.id in namespaces and factory.attr in {'FastAPI','APIRouter'})
                if recognized:
                    routers.update(_assigned_names(node))
        for function_id, function in functions:
            for decorator in function.decorator_list:
                target = decorator.func if isinstance(decorator, ast.Call) else decorator
                if (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                        and target.value.id in routers and target.attr in {'get','post','put','patch','delete','options','head','api_route','websocket'}):
                    self.g.nodes[function_id].attrs['static_entrypoint'] = 'fastapi_route_declaration'
        for statement in tree.body:
            if (isinstance(statement, ast.If) and isinstance(statement.test, ast.Compare)
                    and isinstance(statement.test.left, ast.Name) and statement.test.left.id == '__name__'
                    and len(statement.test.ops) == 1 and isinstance(statement.test.ops[0], ast.Eq)
                    and len(statement.test.comparators) == 1 and isinstance(statement.test.comparators[0], ast.Constant)
                    and statement.test.comparators[0].value == '__main__'):
                for call in _function_body_nodes(statement):
                    if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id in function_by_name:
                        self.g.nodes[function_by_name[call.func.id]].attrs['static_entrypoint'] = 'python_main_guard_call'

        scopes = {}
        def collect_scopes(table):
            for child in table.get_children():
                scopes[(child.get_name(), child.get_lineno())] = child
                collect_scopes(child)
        collect_scopes(symbol_table)
        module_bindings = {symbol.get_name() for symbol in symbol_table.get_symbols()
                           if symbol.is_assigned() or symbol.is_imported() or symbol.is_namespace()}
        for function_id, function_node in functions:
            scope = scopes[(function_node.name, function_node.lineno)]
            for call in _function_body_nodes(function_node):
                if isinstance(call, ast.Call) and isinstance(call.func, ast.Name):
                    binding = scope.lookup(call.func.id)
                    # A parameter/local/import shadows any same-named module function.
                    target = (function_by_name.get(call.func.id, "symbol:" + call.func.id)
                              if binding.is_global() else f'symbol:{function_id}::{call.func.id}')
                    if target not in self.g.nodes:
                        self.g.upsert_node(target, "external_symbol", name=call.func.id, language="python")
                    self.g.add_edge(function_id, target, "calls", name=call.func.id,
                                    binding='import' if binding.is_imported() else 'local' if binding.is_local() else 'global',
                                    builtin_candidate=binding.is_global() and call.func.id not in module_bindings)



    def _scan_native_file(self, p: Path, source: str, file_id: str):
        from .native_scanner import scan_native
        if not scan_native(self, p, source, file_id):
            self._scan_generic_file(p, source, file_id)

    def _scan_hdl_file(self, p: Path, source: str, file_id: str):
        from .hdl_scanner import scan_hdl
        scan_hdl(self, p, source, file_id)

    def _scan_ipxact_file(self, p: Path, source: str, file_id: str):
        from .hdl_scanner import is_ipxact, scan_ipxact
        if is_ipxact(source):
            scan_ipxact(self, p, source, file_id)
        else:
            self._scan_generic_file(p, source, file_id)

    def _scan_generic_file(self, p: Path, source: str, file_id: str):
        """Best-effort scanner for languages without an installed parser."""
        self.g.nodes[file_id].attrs.setdefault('parse_status', 'heuristic')
        source, code = _mask_source_comments(source, p.suffix.lower())
        module_id = self._module_id(p)
        self.g.upsert_node(module_id, "module", name=p.stem, path=p.as_posix(), language=p.suffix.lstrip("."))
        self.g.add_edge(file_id, module_id, "defines")
        from .generic_scanner import collect_imports, definition_patterns
        if not collect_imports(self, p, source, code, module_id):
            for pattern in (r"\b(?:import|include|require|from)\s+[\"']?([A-Za-z0-9_./@:-]+)",
                            r"#include\s*[<\"]([^>\"]+)"):
                for match in re.finditer(pattern, source):
                    if not code[match.start():match.start() + 1].strip():
                        continue
                    name = match.group(1)
                    self.g.add_edge(module_id, "module:" + name, "imports", name=name)
        seen = set()
        for definition in definition_patterns(p):
            for match in definition.finditer(code):
                name = match.group(1)
                if name in seen or name in GENERIC_NON_NAMES:
                    continue
                seen.add(name)
                symbol_id = f"symbol:{p.as_posix()}::{name}"
                self.g.upsert_node(symbol_id, "symbol", name=name, path=p.as_posix(),
                                   start=source.count("\n", 0, match.start(1)) + 1,
                                   language=p.suffix.lstrip("."))
                self.g.add_edge(module_id, symbol_id, "defines")

    def _snippet_for(self, nid: str) -> Optional[Dict[str, Any]]:
        node = self.g.nodes.get(nid)
        if not node or not node.attrs.get("path"):
            return None
        try:
            lines = Path(node.attrs["path"]).read_text(encoding="utf-8", errors="ignore").splitlines()
            start = max(1, int(node.attrs.get("start", 1)) - 2)
            end = min(len(lines), start + 12)
            return {"id": nid, "path": node.attrs["path"], "start": start, "end": end,
                    "code": "\n".join(lines[start - 1:end])}
        except (OSError, ValueError):
            return None


def _mask_source_comments(source, extension):
    """Mask comments for evidence extraction; keep literals only for import targets.

    This is a lexical guard for the heuristic scanner, not a language parser.
    Preserve offsets/newlines so symbol source locations remain accurate.
    """
    strings = r'''"""[\s\S]*?(?:"""|$)|\x27\x27\x27[\s\S]*?(?:\x27\x27\x27|$)|"(?:\\[\s\S]|[^"\\])*"|\x27(?:\\[\s\S]|[^\x27\\])*\x27|`(?:\\[\s\S]|[^`\\])*`'''
    comments = r'/\*[\s\S]*?(?:\*/|$)|//[^\n]*|<!--[\s\S]*?(?:-->|$)'
    if extension in {'.py', '.rb', '.sh', '.php'}:
        comments += r'|\#[^\n]*'
    if extension == '.sql':
        comments = r'/\*[\s\S]*?(?:\*/|$)|--[^\n]*'
    if extension in {'.py', '.rb', '.sh'}:
        comments = r'\#[^\n]*'
    evidence, code = list(source), list(source)
    for match in re.finditer(f'(?P<literal>{strings})|(?P<comment>{comments})', source):
        for index in range(match.start(), match.end()):
            if source[index] not in '\r\n':
                code[index] = ' '
                if match.lastgroup == 'comment':
                    evidence[index] = ' '
    return ''.join(evidence), ''.join(code)


def _scope_statements(body):
    """Visit conditional/loop/try statements without crossing lexical scopes."""
    pending = list(reversed(body))
    while pending:
        node = pending.pop()
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            pending.extend(reversed([child for child in ast.iter_child_nodes(node)
                                     if isinstance(child, (ast.stmt, ast.ExceptHandler, ast.match_case))]))


def _function_body_nodes(node):
    """Do not attribute calls in a nested scope to its enclosing function."""
    pending = list(reversed(node.body))
    scopes = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda,
              ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
    while pending:
        child = pending.pop()
        if isinstance(child, scopes):
            continue
        yield child
        pending.extend(reversed(list(ast.iter_child_nodes(child))))


def _assigned_names(node: Any) -> List[str]:
    """Extract simple assignment targets without treating attribute writes as variables."""
    values = node.targets if isinstance(node, ast.Assign) else [node.target]
    names: List[str] = []
    for value in values:
        for child in ast.walk(value):
            if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
                names.append(child.id)
    return names
