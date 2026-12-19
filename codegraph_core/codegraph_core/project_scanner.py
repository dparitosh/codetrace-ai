"""Build-system manifests: MSBuild projects, Visual Studio solutions and CMake.

Manifests turn a flat set of files into components: which project owns a source
file, which projects depend on each other, which external packages they use and
which include directories C/C++ sources are compiled with. Nothing is executed;
MSBuild conditions, CMake generator expressions and variables other than the
common source-directory ones are not evaluated, and are reported as such.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ElementTree
from pathlib import PurePosixPath, PureWindowsPath
from typing import Dict, List, Optional

MSBUILD_EXTENSIONS = {'.csproj', '.vbproj', '.fsproj', '.vcxproj'}
SOLUTION_EXTENSIONS = {'.sln'}
MANIFEST_EXTENSIONS = MSBUILD_EXTENSIONS | SOLUTION_EXTENSIONS
MANIFEST_NAMES = {'cmakelists.txt', 'compile_commands.json', 'package.json', 'tsconfig.json', 'jsconfig.json',
                  'go.mod', 'cargo.toml', 'composer.json'}
SDK_SOURCE_EXTENSIONS = {'.csproj': {'.cs'}, '.vbproj': {'.vb'}, '.fsproj': {'.fs', '.fsi'}}


def is_manifest(name) -> bool:
    path = PurePosixPath(str(name).replace('\\', '/'))
    return path.suffix.lower() in MANIFEST_EXTENSIONS or path.name.lower() in MANIFEST_NAMES


def _dir(path: str) -> str:
    parent = str(PurePosixPath(path).parent)
    return '' if parent == '.' else parent


def _join(base: str, relative: str) -> Optional[str]:
    relative = relative.strip().strip('"').replace('\\', '/')
    if not relative or PureWindowsPath(relative).drive or relative.startswith('/'):
        return None
    out: List[str] = [part for part in base.split('/') if part]
    for part in relative.split('/'):
        if part == '..':
            if not out:
                return None
            out.pop()
        elif part not in {'', '.'}:
            out.append(part)
    return ('/' if base.startswith('/') else '') + '/'.join(out)


def _pending(graph) -> Dict[str, list]:
    return graph.__dict__.setdefault('_project_pending', {'projects': [], 'solutions': [], 'compile_commands': []})


def _local(tag: str) -> str:
    return tag.rsplit('}', 1)[-1]


def scan_manifest(graph, path: PurePosixPath, source: str, file_id: str) -> None:
    name = path.as_posix()
    graph.g.nodes[file_id].attrs.update(parse_status='manifest', classification='build_manifest')
    lowered = path.name.lower()
    try:
        if path.suffix.lower() in MSBUILD_EXTENSIONS:
            _scan_msbuild(graph, name, source, file_id, path.suffix.lower())
        elif path.suffix.lower() in SOLUTION_EXTENSIONS:
            _scan_solution(graph, name, source, file_id)
        elif lowered == 'cmakelists.txt':
            _scan_cmake(graph, name, source, file_id)
        elif lowered == 'compile_commands.json':
            _pending(graph)['compile_commands'].append((name, source))
    except (ElementTree.ParseError, ValueError) as error:
        graph.g.nodes[file_id].attrs.update(parse_status='partial', parser_warning=f'Manifest not parsed: {error}'[:300])


def _project_node(graph, name, file_id, kind, title, **attrs):
    key = f'project:{name}'
    graph.g.upsert_node(key, 'project', name=title, path=name, build_system=kind,
                        extraction='manifest', **attrs)
    graph.g.add_edge(file_id, key, 'defines')
    return key


def _scan_msbuild(graph, name, source, file_id, extension):
    if re.search(r'<!(?:DOCTYPE|ENTITY)', source, re.I):
        raise ValueError('DTDs and entities are not accepted in project files')
    root = ElementTree.fromstring(source)
    base = _dir(name)
    properties: Dict[str, str] = {}
    items: Dict[str, List[Dict[str, str]]] = {}
    for element in root.iter():
        tag = _local(element.tag)
        if tag in {'AssemblyName', 'RootNamespace', 'TargetFramework', 'TargetFrameworks', 'OutputType',
                   'ConfigurationType', 'EnableDefaultCompileItems', 'PlatformToolset'} and element.text:
            properties.setdefault(tag, element.text.strip())
        include = element.get('Include')
        if include is not None and tag in {'ProjectReference', 'PackageReference', 'Compile', 'ClCompile',
                                           'ClInclude', 'Reference', 'None', 'Content'}:
            version = element.get('Version') or next((_child.text or '' for _child in element
                                                      if _local(_child.tag) == 'Version'), '')
            items.setdefault(tag, []).append({'include': include, 'version': version.strip()})
        if tag == 'AdditionalIncludeDirectories' and element.text:
            items.setdefault('IncludeDirectory', []).extend(
                {'include': value} for value in element.text.split(';') if value.strip())
    title = properties.get('AssemblyName') or PurePosixPath(name).stem
    sdk = root.get('Sdk') is not None or any(_local(e.tag) == 'Sdk' for e in root)
    key = _project_node(graph, name, file_id, 'msbuild', title, project_type=extension.lstrip('.'),
                        sdk_style=sdk, **{k.lower(): v for k, v in properties.items()})
    _pending(graph)['projects'].append({
        'key': key, 'path': name, 'base': base, 'extension': extension, 'sdk': sdk,
        'default_items': properties.get('EnableDefaultCompileItems', 'true').lower() != 'false',
        'references': [_join(base, i['include']) for i in items.get('ProjectReference', [])],
        'packages': [(i['include'], i['version']) for i in items.get('PackageReference', [])],
        'sources': [_join(base, i['include']) for tag in ('Compile', 'ClCompile', 'ClInclude')
                    for i in items.get(tag, []) if '*' not in i['include'] and '$(' not in i['include']],
        'include_dirs': [_join(base, value) for value in (_msbuild_dir(i['include']) for i in items.get('IncludeDirectory', []))
                         if value is not None],
        'link_targets': [],
    })


def _msbuild_dir(raw: str) -> Optional[str]:
    value = raw.strip()
    if value.startswith('%(') or not value:
        return None
    value = value.replace('$(ProjectDir)', '').replace('$(MSBuildThisFileDirectory)', '')
    if '$(' in value:
        return None
    return value


SOLUTION_PROJECT = re.compile(r'^Project\("\{[^}]+\}"\)\s*=\s*"([^"]+)"\s*,\s*"([^"]+)"', re.M)


def _scan_solution(graph, name, source, file_id):
    key = f'solution:{name}'
    graph.g.upsert_node(key, 'project', name=PurePosixPath(name).stem, path=name, build_system='visual_studio_solution',
                        extraction='manifest')
    graph.g.add_edge(file_id, key, 'defines')
    projects = []
    for title, relative in SOLUTION_PROJECT.findall(source):
        target = _join(_dir(name), relative)
        if target and PurePosixPath(target).suffix.lower() in MSBUILD_EXTENSIONS:
            projects.append((title, target))
    _pending(graph)['solutions'].append({'key': key, 'projects': projects})


CMAKE_COMMAND = re.compile(r'\b([A-Za-z_][A-Za-z0-9_]*)\s*\(', re.M)


def _cmake_commands(source: str):
    code = re.sub(r'#\[(=*)\[.*?\]\1\]', '', source, flags=re.S)
    code = re.sub(r'#[^\n]*', '', code)
    position = 0
    while True:
        match = CMAKE_COMMAND.search(code, position)
        if not match:
            return
        depth, index = 1, match.end()
        while index < len(code) and depth:
            depth += {'(': 1, ')': -1}.get(code[index], 0)
            index += 1
        body = code[match.end():index - 1]
        args = re.findall(r'"(?:[^"\\]|\\.)*"|[^\s"]+', body)
        yield match.group(1).lower(), [arg.strip('"') for arg in args]
        position = index


CMAKE_KEYWORDS = {'PUBLIC', 'PRIVATE', 'INTERFACE', 'SYSTEM', 'BEFORE', 'AFTER', 'STATIC', 'SHARED', 'MODULE',
                  'OBJECT', 'WIN32', 'MACOSX_BUNDLE', 'EXCLUDE_FROM_ALL', 'IMPORTED', 'ALIAS', 'GLOBAL',
                  'DEBUG', 'OPTIMIZED', 'GENERAL'}


def _cmake_path(base: str, value: str) -> Optional[str]:
    for variable in ('${CMAKE_CURRENT_SOURCE_DIR}', '${CMAKE_CURRENT_LIST_DIR}', '${PROJECT_SOURCE_DIR}',
                     '${CMAKE_SOURCE_DIR}'):
        if value.startswith(variable):
            root = base if 'CURRENT' in variable else ''
            return _join(root, value[len(variable):].lstrip('/'))
    if '$' in value or value.upper() in CMAKE_KEYWORDS:
        return None
    return _join(base, value)


def _scan_cmake(graph, name, source, file_id):
    base = _dir(name)
    directory_includes: List[str] = []
    targets = []
    unresolved_variables = 0
    for command, args in _cmake_commands(source):
        if command == 'include_directories':
            for arg in args:
                path = _cmake_path(base, arg)
                if path is not None:
                    directory_includes.append(path)
                elif arg.upper() not in CMAKE_KEYWORDS:
                    unresolved_variables += 1
        elif command in {'add_library', 'add_executable'} and args:
            if 'ALIAS' in args or 'IMPORTED' in args:
                continue
            sources = [path for path in (_cmake_path(base, arg) for arg in args[1:]) if path]
            targets.append({'name': args[0], 'kind': 'library' if command == 'add_library' else 'executable',
                            'sources': sources, 'include_dirs': [], 'links': []})
        elif command in {'target_include_directories', 'target_link_libraries', 'target_sources'} and args:
            target = next((t for t in targets if t['name'] == args[0]), None)
            if target is None:
                target = {'name': args[0], 'kind': 'target', 'sources': [], 'include_dirs': [], 'links': [],
                          'declared_elsewhere': True}
                targets.append(target)
            for arg in args[1:]:
                if arg.upper() in CMAKE_KEYWORDS:
                    continue
                if command == 'target_link_libraries':
                    target['links'].append(arg)
                    continue
                path = _cmake_path(base, arg)
                if path is None:
                    unresolved_variables += 1
                elif command == 'target_include_directories':
                    target['include_dirs'].append(path)
                else:
                    target['sources'].append(path)
    graph.g.nodes[file_id].attrs.update(cmake_unevaluated_arguments=unresolved_variables)
    for target in targets:
        key = f'project:{name}#{target["name"]}'
        graph.g.upsert_node(key, 'project', name=target['name'], path=name, build_system='cmake',
                            target_kind=target['kind'], extraction='manifest')
        graph.g.add_edge(file_id, key, 'defines')
        _pending(graph)['projects'].append({
            'key': key, 'path': name, 'base': base, 'extension': 'cmake', 'sdk': False, 'default_items': False,
            'references': [], 'packages': [], 'sources': target['sources'],
            'include_dirs': target['include_dirs'] + directory_includes, 'link_targets': target['links'],
            'cmake_target': target['name'], 'directory_includes': directory_includes,
        })
    if not targets and directory_includes:
        _pending(graph)['projects'].append({
            'key': None, 'path': name, 'base': base, 'extension': 'cmake', 'sdk': False, 'default_items': False,
            'references': [], 'packages': [], 'sources': [], 'include_dirs': directory_includes,
            'link_targets': [], 'directory_includes': directory_includes,
        })


def _compile_command_dirs(source: str, known_dirs: List[str]) -> Dict[str, List[str]]:
    """Map compile_commands.json entries back to repository-relative paths."""
    try:
        entries = json.loads(source)
    except json.JSONDecodeError as error:
        raise ValueError(str(error)) from error
    if not isinstance(entries, list):
        return {}
    result: Dict[str, List[str]] = {}

    def relative(path: str) -> Optional[str]:
        path = path.replace('\\', '/').rstrip('/')
        for known in sorted(known_dirs, key=len, reverse=True):
            if known and (path == known or path.endswith('/' + known)):
                return known
        return None

    for entry in entries[:200000]:
        if not isinstance(entry, dict):
            continue
        arguments = entry.get('arguments') or str(entry.get('command', '')).split()
        file_path = str(entry.get('file', '')).replace('\\', '/')
        dirs = []
        for index, argument in enumerate(arguments):
            argument = str(argument)
            value = None
            if argument in {'-I', '-isystem', '-iquote', '/I'} and index + 1 < len(arguments):
                value = str(arguments[index + 1])
            elif argument.startswith(('-I', '/I')) and len(argument) > 2:
                value = argument[2:]
            elif argument.startswith('-isystem') and len(argument) > 8:
                value = argument[8:]
            if value:
                mapped = relative(value)
                if mapped is not None:
                    dirs.append(mapped)
        if dirs:
            result[file_path] = dirs
    return result


def resolve_projects(graph) -> None:
    """Attach files to projects, link project references and record include dirs."""
    pending = graph.__dict__.pop('_project_pending', None)
    if not pending:
        return
    files = {node.attrs['path']: key for key, node in graph.g.nodes.items() if node.type == 'file'}
    modules = {node.attrs['path']: key for key, node in graph.g.nodes.items()
               if node.type == 'module' and 'path' in node.attrs}
    projects_by_path = {p['path']: p for p in pending['projects'] if p['key'] and p['extension'] != 'cmake'}
    cmake_targets = {p['cmake_target']: p for p in pending['projects'] if p.get('cmake_target')}
    include_dirs: Dict[str, List[str]] = graph.__dict__.setdefault('_include_directories', {})
    msbuild_roots = sorted((p['base'] for p in projects_by_path.values()), key=len, reverse=True)

    def owner_root(path: str) -> Optional[str]:
        for root in msbuild_roots:
            if not root or path.startswith(root + '/'):
                return root
        return None

    for project in pending['projects']:
        key = project['key']
        members = set()
        if project['sdk'] and project['default_items']:
            extensions = SDK_SOURCE_EXTENSIONS.get(project['extension'], set())
            for path in files:
                if PurePosixPath(path).suffix.lower() in extensions and owner_root(path) == project['base']:
                    members.add(path)
        members.update(path for path in project['sources'] if path in files)
        for path in sorted(members):
            if key:
                graph.g.add_edge(key, modules.get(path, files[path]), 'contains', extraction='manifest')
            if project['include_dirs']:
                include_dirs.setdefault(path, []).extend(project['include_dirs'])
        if project.get('directory_includes'):
            for path in files:
                if not project['base'] or path.startswith(project['base'] + '/'):
                    include_dirs.setdefault(path, []).extend(project['directory_includes'])
        if not key:
            continue
        for reference in project['references']:
            target = projects_by_path.get(reference or '')
            if target:
                graph.g.add_edge(key, target['key'], 'depends_on', kind='project_reference', resolved=True)
            elif reference:
                graph.g.add_edge(key, f'external_project:{reference}', 'depends_on', kind='project_reference', resolved=False)
        for name, version in project['packages']:
            package = f'package:nuget:{name.lower()}'
            graph.g.upsert_node(package, 'external_package', name=name, ecosystem='nuget')
            graph.g.add_edge(key, package, 'depends_on', kind='package_reference', version=version)
        for link in project['link_targets']:
            target = cmake_targets.get(link)
            if target and target['key'] != key:
                graph.g.add_edge(key, target['key'], 'depends_on', kind='cmake_link', resolved=True)
                # PUBLIC/INTERFACE include dirs propagate; we do not know the
                # visibility keyword per directory, so share them conservatively
                # as additional search paths only.
                for path in project['sources']:
                    if path in files:
                        include_dirs.setdefault(path, []).extend(target['include_dirs'])
    for solution in pending['solutions']:
        for title, path in solution['projects']:
            target = projects_by_path.get(path)
            if target:
                graph.g.add_edge(solution['key'], target['key'], 'contains', extraction='manifest')
    known_dirs = sorted({str(PurePosixPath(path).parent) for path in files} - {'.'})
    by_name: Dict[str, List[str]] = {}
    for path in files:
        by_name.setdefault(PurePosixPath(path).name, []).append(path)
    for name, source in pending['compile_commands']:
        try:
            mapping = _compile_command_dirs(source, known_dirs)
        except ValueError as error:
            if 'file:' + name in graph.g.nodes:
                graph.g.nodes['file:' + name].attrs.update(parse_status='partial', parser_warning=str(error)[:300])
            continue
        for absolute, dirs in mapping.items():
            for path in by_name.get(PurePosixPath(absolute).name, []):
                if absolute == path or absolute.endswith('/' + path):
                    include_dirs.setdefault(path, []).extend(dirs)
    for path, dirs in include_dirs.items():
        include_dirs[path] = list(dict.fromkeys(dirs))
