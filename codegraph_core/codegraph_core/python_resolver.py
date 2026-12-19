"""Resolve Python import edges to the analysed modules they name.

The Python scanner records ``import a.b`` / ``from .x import y`` as edges to a
provisional ``module:<dotted name>`` target, while analysed modules are keyed
by path (``module:a/b`` or ``module:a/b/__init__``). This pass maps each import
to a module in the snapshot when exactly one matches, the way the interpreter
would for a source root at the repository root or at any parent folder
(``src/`` layouts, nested projects). Anything else (standard library,
third-party packages, ambiguous names) keeps its provisional target and is
reported as external.
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Dict, List, Optional, Set


def _dotted(path: str) -> Optional[str]:
    pure = PurePosixPath(path)
    if pure.suffix not in ('.py', '.pyi'):
        return None
    parts = list(pure.with_suffix('').parts)
    if parts and parts[-1] == '__init__':
        parts = parts[:-1]
    if not parts or not all(part.isidentifier() for part in parts):
        return None
    return '.'.join(parts)


def resolve_python(graph) -> None:
    nodes = graph.g.nodes
    exact: Dict[str, str] = {}
    suffix: Dict[str, Set[str]] = {}
    for key, node in nodes.items():
        if node.type != 'module' or node.attrs.get('language') != 'python':
            continue
        dotted = _dotted(str(node.attrs.get('path', '')))
        if not dotted:
            continue
        # A module and a package of the same name: the package (__init__) wins,
        # as it does for the interpreter.
        if dotted not in exact or str(node.attrs.get('path', '')).endswith('__init__.py'):
            exact[dotted] = key
        parts = dotted.split('.')
        for start in range(1, len(parts)):
            suffix.setdefault('.'.join(parts[start:]), set()).add(key)
    if not exact:
        return

    def lookup(name: str) -> Optional[str]:
        if not name:
            return None
        if name in exact:
            return exact[name]
        matches = suffix.get(name)
        if matches and len(matches) == 1:
            return next(iter(matches))
        return None

    def source_path(owner: str) -> Optional[str]:
        node = nodes.get(owner)
        return str(node.attrs['path']) if node is not None and node.attrs.get('path') else None

    for owner, outgoing in graph.g.edges.items():
        rewritten: List = []
        changed = False
        for target, kind, attrs in outgoing:
            if kind != 'imports' or 'relative_level' not in attrs or not target.startswith('module:'):
                rewritten.append((target, kind, attrs))
                continue
            name = str(attrs.get('name', ''))
            level = int(attrs.get('relative_level') or 0)
            if level:
                path = source_path(owner)
                if not path:
                    rewritten.append((target, kind, attrs))
                    continue
                package = list(PurePosixPath(path).parent.parts)
                if level - 1 > len(package):
                    rewritten.append((target, kind, attrs))
                    continue
                base = package[:len(package) - (level - 1)]
                absolute = '.'.join([*base, *([name] if name else [])])
                # Relative imports are anchored to the file's own folder, so only
                # an exact path match is correct (no suffix guessing).
                resolved = exact.get(absolute)
                candidates = [f'{absolute}.{item}' if absolute else item for item in attrs.get('imported_names') or []]
                children = [exact[c] for c in candidates if c in exact]
            else:
                absolute = name
                resolved = lookup(name)
                children = [found for item in attrs.get('imported_names') or []
                            if (found := lookup(f'{name}.{item}'))]
            if resolved is None and children:
                # `from pkg import module` with a namespace package (no __init__).
                resolved, children = children[0], children[1:]
            if resolved is None:
                rewritten.append((target, kind, attrs))
                continue
            changed = True
            rewritten.append((resolved, kind, {**attrs, 'resolved': True, 'resolution': 'python_module',
                                               'qualified_name': absolute}))
            for child in children:
                if child != resolved:
                    if graph.g.max_edges is not None and graph.g.edge_count >= graph.g.max_edges:
                        break
                    graph.g.edge_count += 1
                    rewritten.append((child, kind, {**attrs, 'resolved': True, 'resolution': 'python_submodule',
                                                    'qualified_name': absolute}))
        if changed:
            graph.g.edges[owner] = rewritten
