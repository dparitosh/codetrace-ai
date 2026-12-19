"""C-family syntax facts. Never executes builds, preprocessors or source code.

Tree-sitter provides syntax, not compiler binding. Only unique lexical call targets
are linked; receivers, ambiguous overloads and macro/build configuration stay unknown.
"""
import importlib
import hashlib
import re
from functools import lru_cache
from pathlib import PurePosixPath

LANGUAGES = {'.c': 'c', '.h': 'cpp', '.cc': 'cpp', '.cpp': 'cpp', '.cxx': 'cpp',
             '.c++': 'cpp', '.hpp': 'cpp', '.hh': 'cpp', '.hxx': 'cpp', '.ipp': 'cpp',
             '.inl': 'cpp', '.tpp': 'cpp', '.ixx': 'cpp', '.cs': 'csharp'}
GRAMMARS = {'c': 'tree_sitter_c', 'cpp': 'tree_sitter_cpp', 'csharp': 'tree_sitter_c_sharp'}
TYPES = {'class_specifier', 'struct_specifier', 'union_specifier', 'enum_specifier',
         'class_declaration', 'struct_declaration', 'interface_declaration', 'enum_declaration', 'record_declaration'}
CALLABLES = {'method_declaration', 'constructor_declaration', 'destructor_declaration', 'local_function_statement'}


@lru_cache(maxsize=3)
def grammar(language):
    from tree_sitter import Language
    return Language(importlib.import_module(GRAMMARS[language]).language())


def text(node):
    return node.text.decode('utf-8', errors='replace') if node is not None else ''


def qualified(value):
    return value.replace('::', '.').replace('global.', '').strip('.')


def declarator(node):
    while node is not None and node.type != 'function_declarator':
        node = node.child_by_field_name('declarator')
    return node


def identifier(node):
    while node is not None:
        if node.type in {'identifier', 'field_identifier', 'type_identifier'}:
            return text(node)
        node = node.child_by_field_name('declarator') or node.child_by_field_name('name')
    return ''


# C++-only syntax: the C grammar can recover such headers without reporting an
# error (e.g. ``namespace x {`` parses as a declaration), losing the scope.
CPP_HEADER_MARKERS = re.compile(r'^\s*(?:namespace\b|template\s*<|class\s+\w+[^;]*\{|using\s|extern\s+"C\+\+")|::|\b(?:public|private|protected)\s*:', re.M)


RECEIVER_NAMES = {'identifier', 'qualified_name', 'member_access_expression', 'generic_name'}


def generic_free(value):
    """Drop generic/template arguments: ``List<int>`` -> ``List``."""
    out, depth = [], 0
    for char in value or '':
        if char == '<':
            depth += 1
        elif char == '>':
            depth = max(0, depth - 1)
        elif not depth:
            out.append(char)
    return ''.join(out).strip()


def parse_using(raw, language):
    """Parse C# ``using`` directives and C++ ``using`` declarations."""
    value = ' '.join(raw.replace(';', ' ').split())
    if value.startswith('global '):
        value = value[len('global '):]
    if not value.startswith('using '):
        return None
    value = value[len('using '):].strip()
    if value.startswith('(') or value.startswith('var ') or '(' in value:
        return None  # C# using statements/declarations for disposables.
    result = {'alias': None, 'static': False, 'namespace': False, 'name': ''}
    if language == 'csharp':
        if value.startswith('static '):
            result['static'] = True
            value = value[len('static '):].strip()
        if '=' in value:
            alias, target = (part.strip() for part in value.split('=', 1))
            result.update(alias=alias, name=generic_free(qualified(target)))
            return result
        result.update(namespace=not result['static'], name=generic_free(qualified(value)))
        return result
    if value.startswith('namespace '):
        result.update(namespace=True, name=qualified(value[len('namespace '):].strip()))
        return result
    if '=' in value:  # C++ type alias: using Name = Type;
        alias, target = (part.strip() for part in value.split('=', 1))
        result.update(alias=alias, name=generic_free(qualified(target)))
        return result
    target = qualified(value.removeprefix('typename ').strip())
    result.update(alias=target.rsplit('.', 1)[-1], name=target)
    return result


def family(language):
    """C and C++ share one linkage namespace (headers, extern "C")."""
    return 'cpp' if language in {'c', 'cpp'} else language


def parameter_type(parameter):
    """Keep declarator shape (arrays/references/pointers), excluding its name."""
    modifiers = ' '.join(text(c) for c in parameter.named_children if c.type in {'modifier', 'type_qualifier'})
    value = parameter.child_by_field_name('declarator')
    name = value
    while name is not None and name.type not in {'identifier', 'field_identifier'}:
        name = name.child_by_field_name('declarator')
    shape = value.text if value is not None else b''
    if name is not None:
        start, end = name.start_byte - value.start_byte, name.end_byte - value.start_byte
        shape = shape[:start] + shape[end:]
    return ' '.join(re.findall(r'\w+|[^\w\s]', modifiers + ' ' + text(parameter.child_by_field_name('type')) + shape.decode('utf-8')))


def scan_native(graph, path, source, file_id):
    """Return False when optional grammars are absent; caller reports fallback."""
    language = LANGUAGES[path.suffix.lower()]
    try:
        from tree_sitter import Parser
        parser = Parser(grammar(language))
    except (ImportError, ValueError):
        graph.g.nodes[file_id].attrs.update(language=language, parser_warning='Tree-sitter runtime/grammar unavailable or incompatible; install backend/requirements-local.txt')
        return False
    tree = parser.parse(source.encode('utf-8'))
    root = tree.root_node
    if path.suffix.lower() == '.h' and not CPP_HEADER_MARKERS.search(source):
        # Prefer C for C-compatible headers; C++ constructs select the C++ grammar.
        from tree_sitter import Parser
        try:
            c_tree = Parser(grammar('c')).parse(source.encode('utf-8'))
        except (ImportError, ValueError):
            c_tree = None
        if c_tree is not None and not c_tree.root_node.has_error:
            language, tree, root = 'c', c_tree, c_tree.root_node
    graph.g.nodes[file_id].attrs.update(language=language, extraction='tree_sitter',
        parse_status='partial' if root.has_error else 'parsed', syntax_errors=root.has_error)
    module = graph._module_id(path)
    filename = path.as_posix()
    graph.g.upsert_node(module, 'module', name=path.stem, path=filename, language=language, extraction='tree_sitter')
    graph.g.add_edge(file_id, module, 'defines')
    file_namespace = next((qualified(text(n.child_by_field_name('name'))) for n in root.named_children
                           if n.type == 'file_scoped_namespace_declaration'), '')

    def add(kind, name, node, owner, scope, **props):
        full = '.'.join(part for part in (scope, qualified(name)) if part)
        key = f'{kind}:{filename}::{full}'
        if kind == 'function':
            if props.get('generic_arity'):
                key += f"<{props['generic_arity']}>"
            key += '(' + ','.join(props.get('parameter_types', [])) + ')' + props.get('qualifiers', '')
        elif kind == 'variable':
            key += f'@{node.start_point.row + 1}:{owner}'
        old = graph.g.nodes.get(key)
        if not old or not old.attrs.get('has_body'):
            graph.g.upsert_node(key, kind, name=name.split('::')[-1], qualified_name=full,
                path=filename, start=node.start_point.row + 1, end=node.end_point.row + 1,
                language=language, extraction='tree_sitter', owner=owner, scope=scope, **props)
        if not old:
            graph._native_pending.append({'kind': 'owns', 'source': owner, 'target': key})
        return key, full

    def walk(node, owner=module, scope=file_namespace, function=None, selected_declarator=None):
        if node.type in {'comment', 'string_literal', 'raw_string_literal', 'verbatim_string_literal', 'interpolated_string_expression', 'character_literal'}:
            return
        if node.type in {'lambda_expression', 'anonymous_method_expression'}:
            # These have their own execution scope. Do not attribute their deferred
            # calls to the containing named function without delegate/closure binding.
            return
        if node.type == 'preproc_include':
            target = text(node.child_by_field_name('path'))
            if target.startswith(('"', '<')):
                graph._native_pending.append({'kind': 'import', 'source': module, 'name': target[1:-1], 'path': filename,
                    'local': target.startswith('"'), 'language': language, 'line': node.start_point.row + 1})
            return
        if node.type in {'using_directive', 'using_declaration'}:
            using = parse_using(text(node), language)
            if using is None:
                return
            usings = graph.__dict__.setdefault('_native_usings', {})
            entry = usings.setdefault(filename, {'namespaces': [], 'aliases': {}, 'static': []})
            if using['alias']:
                entry['aliases'][using['alias']] = using['name']
            elif using['static']:
                entry['static'].append(using['name'])
            elif using['namespace']:
                entry['namespaces'].append(using['name'])
            if using['namespace'] or language == 'csharp':
                graph._native_pending.append({'kind': 'using', 'source': module, 'name': using['name'],
                    'language': language, 'path': filename, 'line': node.start_point.row + 1,
                    'static': using['static'], 'alias': using['alias']})
            return
        if node.type in {'object_creation_expression', 'new_expression'}:
            created = generic_free(qualified(text(node.child_by_field_name('type'))))
            if created:
                graph._native_pending.append({'kind': 'instantiates', 'source': function or owner,
                    'name': created, 'scope': scope, 'path': filename, 'language': language,
                    'line': node.start_point.row + 1})
        if node.type in {'namespace_definition', 'namespace_declaration'}:
            name = text(node.child_by_field_name('name')) or '(anonymous)'
            child_owner, child_scope = add('package', name, node, owner, scope, classification='namespace')
            body = node.child_by_field_name('body')
            if body is not None:
                for child in body.named_children:
                    walk(child, child_owner, child_scope)
            return
        if node.type in TYPES:
            name = text(node.child_by_field_name('name')) or f'(anonymous@{node.start_point.row + 1})'
            child_owner, child_scope = add('class', name, node, owner, scope, declaration_kind=node.type)
            for child in node.named_children:
                if child.type in {'base_list', 'base_class_clause'}:
                    for base in child.named_children:
                        if base.type not in {'access_specifier', 'virtual'}:
                            graph._native_pending.append({'kind': 'inherits_from', 'source': child_owner,
                                'name': qualified(text(base)), 'scope': scope, 'path': filename, 'language': language})
            body = node.child_by_field_name('body')
            if body is not None:
                for child in body.named_children:
                    walk(child, child_owner, child_scope)
            return
        if node.type in {'declaration', 'field_declaration'} and selected_declarator is None:
            declarations = node.children_by_field_name('declarator')
            if len(declarations) > 1:
                for value in declarations:
                    walk(node, owner, scope, function, value)
                return
        decl = declarator(selected_declarator or node.child_by_field_name('declarator')) if node.type in {'function_definition', 'declaration', 'field_declaration'} else None
        native_callable = node.type in CALLABLES or (decl is not None and
            decl.child_by_field_name('declarator') is not None and
            decl.child_by_field_name('declarator').type in {'identifier', 'field_identifier', 'qualified_identifier', 'destructor_name', 'operator_name'})
        if native_callable:
            name = text(node.child_by_field_name('name')) if node.type in CALLABLES else text(decl.child_by_field_name('declarator'))
            parameters = node.child_by_field_name('parameters') if node.type in CALLABLES else decl.child_by_field_name('parameters')
            params = [p for p in (parameters.named_children if parameters is not None else [])
                      if p.type in {'parameter', 'parameter_declaration', 'optional_parameter_declaration', 'variadic_parameter'}]
            types = [parameter_type(p) for p in params]
            if language != 'csharp' and len(types) == 1 and types[0] == 'void':
                params, types = [], []
            body = node.child_by_field_name('body')
            # Qualified out-of-class definitions retain their explicit lexical owner.
            name_parts = qualified(name).split('.')
            explicit_scope = '.'.join(name_parts[:-1])
            owner_scope = (explicit_scope if not scope or explicit_scope == scope or explicit_scope.startswith(scope + '.')
                           else scope + '.' + explicit_scope) if len(name_parts) > 1 else scope
            function_id, full = add('function', name_parts[-1], node, owner, owner_scope,
                parameter_types=types, parameter_count=len(params), has_body=body is not None,
                declaration_lines=node.end_point.row - node.start_point.row + 1,
                implementation_sha256=hashlib.sha256(node.text).hexdigest() if body is not None and not root.has_error else None,
                fingerprint_basis='native_exact_declaration',
                generic_arity=sum(len(c.named_children) for c in node.named_children if c.type == 'type_parameter_list'),
                qualifiers=' '.join(text(c) for c in decl.named_children if c.type in {'type_qualifier', 'ref_qualifier'}) if decl is not None else '',
                internal_linkage=language != 'csharp' and bool(re.search(r'\bstatic\b', text(node)[:max(0, (body.start_byte - node.start_byte) if body else len(text(node)))])))
            for param in params:
                param_name = text(param.child_by_field_name('name')) or identifier(param.child_by_field_name('declarator'))
                if param_name:
                    add('variable', param_name, param, function_id, full, classification='parameter')
            if body is not None:
                walk(body, function_id, full, function_id)
            return
        if node.type in {'call_expression', 'invocation_expression'} and function:
            target = node.child_by_field_name('function')
            name = qualified(text(target))
            call_scope = scope
            member_this = False
            receiver_name = member_name = None
            if target is not None and target.type in {'field_expression', 'member_access_expression'}:
                receiver = target.child_by_field_name('argument') or target.child_by_field_name('expression')
                field = target.child_by_field_name('field') or target.child_by_field_name('name')
                name = qualified(text(field)) if text(receiver) == 'this' else name
                member_this = text(receiver) == 'this'
                if member_this:
                    # Explicit this bypasses local functions and parameter bindings.
                    lexical_owner = function
                    while graph.g.nodes[lexical_owner].type == 'function':
                        call_scope = graph.g.nodes[lexical_owner].attrs['scope']
                        lexical_owner = graph.g.nodes[lexical_owner].attrs['owner']
                if text(receiver) != 'this':
                    name = '?' + name  # Receiver type is not established by syntax alone.
                    if receiver is not None and receiver.type in RECEIVER_NAMES:
                        # A receiver that names a type (static call) is bound later
                        # only when it resolves to exactly one class.
                        receiver_name = generic_free(qualified(text(receiver)))
                        member_name = text(field)
            args = node.child_by_field_name('arguments')
            receiver_fact = {'receiver': receiver_name, 'member': member_name} if name.startswith('?') and receiver_name else {}
            graph._native_pending.append({**receiver_fact, 'kind': 'calls', 'source': function, 'name': name,
                'scope': call_scope, 'path': filename, 'member_this': member_this,
                'absolute': text(target).startswith(('::', 'global::')),
                'language': language, 'arity': len(args.named_children) if args is not None else 0,
                'line': node.start_point.row + 1})
        if node.type == 'variable_declarator':
            name = text(node.child_by_field_name('name'))
            if name:
                add('variable', name, node, owner, scope, classification='local' if function else 'field')
        elif node.type in {'declaration', 'field_declaration'}:
            for value in ([selected_declarator] if selected_declarator is not None else node.children_by_field_name('declarator')):
                name = identifier(value)
                if name:
                    add('variable', name, value, owner, scope, classification='local' if function else 'field')
        elif node.type == 'property_declaration':
            name = text(node.child_by_field_name('name'))
            if name:
                add('variable', name, node, owner, scope, classification='property')
        for child in ([selected_declarator] if selected_declarator is not None else node.named_children):
            walk(child, owner, scope, function)

    try:
        if file_namespace:
            namespace_node = next(n for n in root.named_children if n.type == 'file_scoped_namespace_declaration')
            namespace_id, _ = add('package', file_namespace, namespace_node, module, '', classification='namespace')
            walk(root, namespace_id, file_namespace)
        else:
            walk(root)
    except RecursionError:
        graph.g.nodes[file_id].attrs.update(parse_status='partial',
            parser_warning='Syntax nesting exceeded traversal capacity; extracted structure is partial.')
    return True


def _normalize(parts):
    """Lexically normalize path parts; None when the path escapes the root."""
    out = []
    for part in parts:
        if part == '..':
            if not out:
                return None
            out.pop()
        elif part not in {'.', ''}:
            out.append(part)
    return '/'.join(out)


def _common_prefix(left, right):
    count = 0
    for a, b in zip(left.split('/'), right.split('/')):
        if a != b:
            break
        count += 1
    return count


def resolve_include(fact, modules, include_dirs, suffix_index):
    """Resolve ``#include`` like a compiler, then by unique path suffix.

    Returns ``(module_ids, method)``. Relative includes that escape the analysed
    root never fall back to same-named files elsewhere.
    """
    name = fact['name'].replace('\\', '/')
    including_dir = str(PurePosixPath(fact['path']).parent)
    including_dir = '' if including_dir == '.' else including_dir
    if fact['local']:
        relative = _normalize((including_dir + '/' + name).split('/'))
        if relative is None:
            return [], 'escapes_root'
        if relative in modules:
            return [modules[relative]], 'relative'
    direct = _normalize(name.split('/'))
    if direct is None:
        return [], 'escapes_root'
    if direct in modules:
        return [modules[direct]], 'root'
    for directory in include_dirs.get(fact['path'], []) + include_dirs.get('*', []):
        candidate = _normalize(((directory + '/') if directory else '').split('/') + direct.split('/'))
        if candidate and candidate in modules:
            return [modules[candidate]], 'include_directory'
    found = suffix_index.get(direct, [])
    if len(found) == 1:
        return [modules[found[0]]], 'unique_suffix'
    if len(found) > 1:
        # Prefer the header that shares the longest directory prefix with the
        # includer (same component), as IDE indexers do; ties stay ambiguous.
        ranked = sorted(found, key=lambda path: -_common_prefix(path, fact['path']))
        best = _common_prefix(ranked[0], fact['path'])
        if best > 0 and _common_prefix(ranked[1], fact['path']) < best:
            return [modules[ranked[0]]], 'nearest_suffix'
        return [modules[path] for path in found], 'ambiguous'
    return [], 'system_or_external' if not fact['local'] else 'not_found'


def resolve_native(graph):
    """Link only unique lexical identities, leaving unresolved facts explicit."""
    facts = graph._native_pending
    graph._native_pending = []
    usings = graph.__dict__.pop('_native_usings', {})
    include_dirs = graph.__dict__.get('_include_directories', {})
    symbols = {}
    bindings = {}
    modules = {}
    namespaces = {}
    for key, node in list(graph.g.nodes.items()):
        if node.attrs.get('extraction') != 'tree_sitter':
            continue
        if node.type == 'module':
            modules[node.attrs['path']] = key
        if node.type == 'variable':
            bindings.setdefault(node.attrs['owner'], set()).add(node.attrs['name'])
        if node.type in {'function', 'class', 'package'}:
            symbols.setdefault((family(node.attrs['language']), node.attrs['qualified_name'], node.type), []).append(key)
        if node.type == 'package':
            namespaces.setdefault((family(node.attrs['language']), node.attrs['qualified_name']), []).append(key)
    suffix_index = {}
    for path in modules:
        parts = path.split('/')
        for depth in range(len(parts)):
            suffix_index.setdefault('/'.join(parts[depth:]), []).append(path)

    def namespace_node(language, name):
        """One canonical node per namespace; per-file declarations are parts of it."""
        parts = namespaces.get((family(language), name))
        if not parts:
            return None
        key = f'namespace:{family(language)}:{name}'
        if key not in graph.g.nodes:
            graph.g.upsert_node(key, 'namespace', name=name.rsplit('.', 1)[-1], qualified_name=name,
                                language=family(language), declarations=len(parts))
            for part in parts:
                graph.g.add_edge(part, key, 'part_of')
        return key

    def visible_bindings(owner):
        names = set()
        while owner in graph.g.nodes and graph.g.nodes[owner].type == 'function':
            names |= bindings.get(owner, set())
            owner = graph.g.nodes[owner].attrs.get('owner')
        return names

    def lookup(language, full, kind):
        return symbols.get((family(language), full, kind), [])

    def candidates(fact, kind):
        name, scope = fact['name'], fact.get('scope', '')
        if name.startswith('?'):
            return []
        if kind == 'function' and not fact.get('member_this') and name in bindings.get(fact['source'], set()):
            return []
        file_usings = usings.get(fact.get('path'), {})
        head, _, rest = name.partition('.')
        if head in file_usings.get('aliases', {}):
            name = file_usings['aliases'][head] + ('.' + rest if rest else '')
        scopes = ['' if fact.get('absolute') else scope]
        while scopes[-1]:
            scopes.append(scopes[-1].rsplit('.', 1)[0] if '.' in scopes[-1] else '')

        def filtered(found):
            if kind == 'function':
                found = [key for key in found if not graph.g.nodes[key].attrs.get('internal_linkage') or graph.g.nodes[key].attrs['path'] == fact['path']]
                # Lookup chooses the nearest name before overload compatibility.
                # An incompatible inner declaration still hides outer functions.
                if found:
                    compatible = [key for key in found if graph.g.nodes[key].attrs['parameter_count'] == fact['arity']]
                    if not compatible:
                        return None
                    found = compatible
                definitions = [key for key in found if graph.g.nodes[key].attrs.get('has_body')]
                found = definitions or found
            return found

        for prefix in scopes:
            found = filtered(lookup(fact['language'], '.'.join(filter(None, [prefix, name])), kind))
            if found is None:
                return []
            local = [key for key in found if graph.g.nodes[key].attrs['path'] == fact['path']]
            if local or found:
                return local or found
        if fact.get('absolute'):
            return []
        # Names imported by using directives / using namespace, then static usings.
        imported = []
        for namespace in file_usings.get('namespaces', []) + file_usings.get('static', []):
            found = filtered(lookup(fact['language'], namespace + '.' + name, kind)) or []
            imported.extend(key for key in found if key not in imported)
        return imported

    for fact in facts:
        if fact['kind'] == 'owns':
            target = graph.g.nodes[fact['target']]
            owner = fact['source']
            if target.type == 'function' and target.attrs['scope']:
                match = candidates({'name': target.attrs['scope'], 'language': target.attrs['language'],
                                    'path': target.attrs['path']}, 'class')
                if len(match) == 1:
                    owner = match[0]; target.attrs['owner'] = owner
            graph.g.add_edge(owner, fact['target'], 'defines')
            continue
        method = 'unique_lexical'
        if fact['kind'] == 'import':
            match, method = resolve_include(fact, modules, include_dirs, suffix_index)
        elif fact['kind'] == 'using':
            canonical = namespace_node(fact['language'], fact['name'])
            match = [canonical] if canonical else (candidates({**fact, 'absolute': True}, 'class')
                                                   if fact.get('static') or fact.get('alias') else [])
            method = 'namespace' if canonical else 'type'
        elif fact['kind'] == 'calls' and fact.get('receiver'):
            match = []
            receiver = fact['receiver']
            if receiver.split('.', 1)[0] not in visible_bindings(fact['source']):
                owner_class = candidates({**fact, 'name': receiver}, 'class')
                if len(owner_class) == 1:
                    qualified_name = graph.g.nodes[owner_class[0]].attrs['qualified_name']
                    match = candidates({**fact, 'name': qualified_name + '.' + fact['member'], 'absolute': True}, 'function')
                    method = 'static_receiver'
        else:
            kind = {'calls': 'function', 'inherits_from': 'class', 'instantiates': 'class'}.get(fact['kind'], 'package')
            match = candidates(fact, kind)
        resolved = len(match) == 1
        if resolved:
            target = match[0]
        else:
            target = f"external:{fact['language']}:{fact['path']}:{fact['name']}"
            reason = 'ambiguous' if len(match) > 1 else ('system_or_external' if method == 'system_or_external' else 'not_resolved')
            graph.g.upsert_node(target, 'external_symbol', name=fact['name'].lstrip('?'),
                language=fact['language'], resolved=False, reason=reason)
        graph.g.add_edge(fact['source'], target, 'imports' if fact['kind'] in {'import', 'using'} else fact['kind'],
                         name=fact['name'].lstrip('?'), start=fact.get('line'), resolved=resolved,
                         resolution=method if resolved else 'unresolved', extraction='tree_sitter')
    link_declarations(graph)


def link_declarations(graph):
    """Connect C/C++ prototypes to their unique definition (header -> source)."""
    definitions = {}
    declarations = []
    for key, node in graph.g.nodes.items():
        attrs = node.attrs
        if node.type != 'function' or attrs.get('extraction') != 'tree_sitter' or family(attrs.get('language')) != 'cpp':
            continue
        identity = (attrs['qualified_name'], tuple(attrs.get('parameter_types', [])), attrs.get('qualifiers', ''))
        if attrs.get('has_body'):
            definitions.setdefault(identity, []).append(key)
        else:
            declarations.append((key, identity))
    for key, identity in declarations:
        found = [d for d in definitions.get(identity, [])
                 if not graph.g.nodes[d].attrs.get('internal_linkage') or graph.g.nodes[d].attrs['path'] == graph.g.nodes[key].attrs['path']]
        if len(found) == 1 and found[0] != key:
            graph.g.add_edge(key, found[0], 'implemented_by', resolution='unique_signature', extraction='tree_sitter')
