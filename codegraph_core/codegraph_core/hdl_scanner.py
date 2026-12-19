"""Hardware design facts from SystemVerilog/Verilog and IP-XACT sources.

This is a lexical/structural reader, not an elaborator: it never runs a
simulator, preprocessor or synthesis tool. Macros, `ifdef branches and
generate conditions are not evaluated. Module, interface and package names
are linked only when one unambiguous definition exists (a definition in the
same file wins); anything else stays an unresolved external symbol.
"""
import posixpath
import re
import xml.etree.ElementTree as ElementTree
from pathlib import PurePosixPath

HDL_LANGUAGES = {'.sv': 'systemverilog', '.svh': 'systemverilog', '.v': 'verilog', '.vh': 'verilog'}
IPXACT_EXTENSION = '.xml'
# Accellera IP-XACT (IEEE 1685-2009/2014/2022) and SPIRIT 1.x namespaces.
IPXACT_PATTERN = r'(?:accellera\.org/XMLSchema/(?:IPXACT|SPIRIT)|spiritconsortium\.org/XMLSchema/SPIRIT)'
_IPXACT = re.compile(IPXACT_PATTERN, re.IGNORECASE)
IPXACT_SNIFF_BYTES = 8192

UNITS = {'module': ('endmodule', 'hardware_module'), 'macromodule': ('endmodule', 'hardware_module'),
         'program': ('endprogram', 'hardware_module'), 'checker': ('endchecker', 'hardware_module'),
         'interface': ('endinterface', 'hardware_interface'), 'package': ('endpackage', 'package'),
         'class': ('endclass', 'class')}
CALLABLE = {'function': 'endfunction', 'task': 'endtask'}
DIRECTIONS = {'input', 'output', 'inout', 'ref'}
KEYWORDS = {
    'always', 'always_comb', 'always_ff', 'always_latch', 'and', 'assert', 'assign', 'assume', 'automatic',
    'begin', 'bind', 'bit', 'buf', 'bufif0', 'bufif1', 'byte', 'case', 'casex', 'casez', 'chandle', 'class',
    'clocking', 'const', 'constraint', 'cover', 'covergroup', 'default', 'defparam', 'disable', 'do', 'else',
    'end', 'endcase', 'endgenerate', 'enum', 'event', 'export', 'extern', 'final', 'for', 'force', 'foreach',
    'forever', 'fork', 'function', 'generate', 'genvar', 'if', 'import', 'initial', 'inout', 'input', 'int',
    'integer', 'interface', 'join', 'join_any', 'join_none', 'let', 'localparam', 'logic', 'longint', 'modport',
    'nand', 'nor', 'not', 'notif0', 'notif1', 'or', 'output', 'parameter', 'property', 'pulldown', 'pullup',
    'rand', 'randc', 'real', 'reg', 'release', 'repeat', 'return', 'sequence', 'shortint', 'signed', 'specify',
    'static', 'string', 'struct', 'supply0', 'supply1', 'task', 'time', 'tran', 'tri', 'tri0', 'tri1', 'triand',
    'trior', 'type', 'typedef', 'union', 'unique', 'unsigned', 'var', 'virtual', 'void', 'wait', 'wand', 'while',
    'wire', 'wor', 'xnor', 'xor', 'timeunit', 'timeprecision', 'uwire', 'priority', 'restrict', 'expect',
}
_IDENT = r'[A-Za-z_][A-Za-z0-9_$]*'
_UNIT = re.compile(r'\b(module|macromodule|program|checker|interface|package|class|endmodule|endprogram|endchecker|'
                   r'endinterface|endpackage|endclass|function|endfunction|task|endtask)\b')
_INSTANCE = re.compile(rf'^\s*({_IDENT}(?:::{_IDENT})?)(?![A-Za-z0-9_$])\s*(#\s*\((?P<params>.*?)\))?\s*(?<![A-Za-z0-9_$])(?P<names>{_IDENT}\s*(?:\[[^\]]*\]\s*)*\(.*)$', re.S)
_NAMED = re.compile(rf'\.\s*({_IDENT})\s*(?:\(\s*([^()]*(?:\([^()]*\)[^()]*)*)\s*\))?')


def is_ipxact(source):
    return bool(_IPXACT.search(source[:IPXACT_SNIFF_BYTES]))


def line_of(source, offset):
    return source.count('\n', 0, offset) + 1


def mask(source):
    """Blank comments, strings and preprocessor directives, preserving offsets."""
    out = list(source)
    pattern = re.compile(r'/\*[\s\S]*?(?:\*/|$)|//[^\n]*|"(?:\\.|[^"\\\n])*"|`[A-Za-z_]\w*(?:[ \t]*\((?:[^()]|\([^()]*\))*\))?'
                         r'|^[ \t]*`define(?:[^\n]*\\\n)*[^\n]*', re.M)
    for match in pattern.finditer(source):
        for index in range(match.start(), match.end()):
            if source[index] not in '\r\n':
                out[index] = ' '
    return ''.join(out)


def split_top(text, separator):
    """Split on a separator outside (), [] and {}."""
    parts, depth, start = [], 0, 0
    for index, char in enumerate(text):
        if char in '([{':
            depth += 1
        elif char in ')]}':
            depth = max(0, depth - 1)
        elif char == separator and depth == 0:
            parts.append((start, text[start:index]))
            start = index + 1
    parts.append((start, text[start:]))
    return parts


def matching(text, start):
    """Index after the bracket that closes text[start]."""
    pairs = {'(': ')', '[': ']', '{': '}'}
    stack = []
    for index in range(start, len(text)):
        char = text[index]
        if char in pairs:
            stack.append(pairs[char])
        elif stack and char == stack[-1]:
            stack.pop()
            if not stack:
                return index + 1
    return len(text)


def previous_words(code, offset, count=2):
    return re.findall(r'[A-Za-z_]\w*|::|[;)(]', code[max(0, offset - 80):offset])[-count:]


def header_terminator(code, start):
    """First ';' outside brackets, after any `import pkg::*;` items that precede the header lists."""
    skip = re.compile(rf'\s*(?:(?:static|automatic|virtual)\s+)*{_IDENT}(?:\s*import\b[^;]*;)*').match(code, start)
    index, depth = (skip.end() if skip else start), 0
    while index < len(code):
        char = code[index]
        if char in '([{':
            depth += 1
        elif char in ')]}':
            depth = max(0, depth - 1)
        elif char == ';' and depth == 0:
            return index
        index += 1
    return -1


def design_units(code):
    """Return nested design units/callables as dicts with span and nesting parent."""
    units, stack = [], []
    for match in _UNIT.finditer(code):
        word = match.group(1)
        before = previous_words(code, match.start())
        if word in UNITS or word in CALLABLE:
            if word == 'interface' and (before[-1:] == ['virtual'] or re.match(r'\s*class\b', code[match.end():])):
                continue
            if word == 'class' and before[-1:] == ['typedef']:
                continue
            if word in CALLABLE and (set(before) & {'extern', 'pure', 'import', 'export'}):
                continue
            header_end = header_terminator(code, match.end())
            if header_end < 0:
                break
            if word in CALLABLE:
                paren = code.find('(', match.end(), header_end)
                head = code[match.end():paren if paren >= 0 else header_end]
                names = re.findall(rf'{_IDENT}(?:\s*::\s*{_IDENT})*', head)
                if not names:
                    continue
                raw = re.sub(r'\s+', '', names[-1])
                scope, _, name = raw.rpartition('::')
            else:
                found = re.match(rf'\s*(?:(?:static|automatic|virtual)\s+)*({_IDENT})', code[match.end():header_end])
                if not found:
                    continue
                name, scope = found.group(1), ''
            unit = {'kind': word, 'name': name, 'scope': scope, 'start': match.start(), 'header_end': header_end,
                    'end': len(code), 'parent': stack[-1] if stack else None}
            units.append(unit)
            stack.append(unit)
        else:
            opener = word[3:]
            opener = {'module': ('module', 'macromodule')}.get(opener, (opener,))
            for depth in range(len(stack) - 1, -1, -1):
                if stack[depth]['kind'] in opener:
                    stack[depth]['end'] = match.end()
                    del stack[depth:]
                    break
    return units


def parse_ports(text, offset, inherited=None):
    """ANSI port list entries: name, direction, declared type."""
    ports, direction, data_type = [], inherited, ''
    for start, entry in split_top(text, ','):
        value = entry.strip()
        if not value:
            continue
        value = re.sub(r'=.*$', '', value, flags=re.S).strip()
        names = list(re.finditer(rf'({_IDENT})\s*(?:\[[^\]]*\]\s*)*$', value))
        if not names:
            continue
        name = names[-1].group(1)
        prefix = value[:names[-1].start()].strip()
        words = prefix.split()
        if words and words[0] in DIRECTIONS:
            direction, prefix = words[0], ' '.join(words[1:])
            data_type = prefix
        elif prefix:
            data_type = prefix
            if '.' in prefix or (words and words[0] not in KEYWORDS and not prefix.startswith('[')):
                direction = 'interface'
        ports.append({'name': name, 'direction': direction or 'unspecified', 'data_type': data_type,
                      'offset': offset + start + len(entry) - len(entry.lstrip())})
    return ports


def body_statements(code, unit, children):
    """Top-level statements of a unit body, excluding nested callables/classes."""
    body = list(code[unit['header_end'] + 1:unit['end']])
    base = unit['header_end'] + 1
    for child in children:
        for index in range(child['start'] - base, min(len(body), child['end'] - base)):
            if index >= 0 and body[index] not in '\r\n':
                body[index] = ' '
    text = ''.join(body)
    return [(base + start, statement) for start, statement in split_top(text, ';')]


def strip_leading_blocks(statement):
    """Drop block keywords, labels and if/for conditions ahead of an instantiation."""
    leading = re.compile(r'\s*(?:(?:begin|end|fork|join|join_any|join_none|generate|endgenerate|else|default)\b'
                         r'(?:\s*:\s*\w+)?|\w+\s*:(?!:))', re.S)
    condition = re.compile(r'\s*(?:if|for|foreach|while|case|casex|casez|repeat)\s*\(', re.S)
    while True:
        found = leading.match(statement)
        if found and found.end():
            statement = statement[found.end():]
            continue
        found = condition.match(statement)
        if found:
            statement = statement[matching(statement, found.end() - 1):]
            continue
        return statement


def scan_hdl(graph, path, source, file_id):
    language = HDL_LANGUAGES[path.suffix.lower()]
    code = mask(source.removeprefix('\ufeff'))
    file_node = graph.g.nodes[file_id]
    file_node.attrs.update(parse_status='structural', language=language)
    module_id = graph._module_id(path)
    graph.g.upsert_node(module_id, 'module', name=path.name, path=path.as_posix(), language=language)
    graph.g.add_edge(file_id, module_id, 'defines')
    for match in re.finditer(r'^[ \t]*`include\s+"([^"]+)"', source, re.M):
        graph.g.add_edge(module_id, 'module:' + match.group(1), 'imports', name=match.group(1), kind='include')
    units = design_units(code)
    ids = {}
    pending = graph._hdl_pending
    for unit in units:
        parent = unit['parent']
        parent_id = ids.get(id(parent)) if parent else module_id
        start_line = line_of(source, unit['start'])
        common = {'name': unit['name'], 'path': path.as_posix(), 'start': start_line,
                  'end': line_of(source, unit['end']), 'language': language, 'hdl_kind': unit['kind']}
        if unit['kind'] in CALLABLE:
            owner = parent_id or module_id
            node_type = 'method' if parent and parent['kind'] == 'class' or unit['scope'] else 'function'
            node_id = f'{owner}::{unit["kind"]}:{unit["name"]}' if not unit['scope'] else f'{owner}::{unit["scope"]}::{unit["name"]}'
            graph.g.upsert_node(node_id, node_type, **common, declaration_kind=unit['kind'],
                                **({'qualified_scope': unit['scope']} if unit['scope'] else {}))
            graph.g.add_edge(owner, node_id, 'defines')
            ids[id(unit)] = node_id
            continue
        end_keyword, node_type = UNITS[unit['kind']]
        node_id = f'hdl:{path.as_posix()}::{unit["name"]}' if not parent else f'{parent_id}::{unit["name"]}'
        graph.g.upsert_node(node_id, node_type, **common)
        graph.g.add_edge(parent_id, node_id, 'defines')
        ids[id(unit)] = node_id
        if not parent or parent['kind'] == 'package':
            pending['definitions'].setdefault(unit['name'], []).append((node_id, path.as_posix(), unit['kind']))
        header = code[unit['start']:unit['header_end']]
        header_offset = unit['start']
        if unit['kind'] == 'class':
            base = re.search(rf'\bextends\s+({_IDENT}(?:::{_IDENT})?)', header)
            if base:
                pending['references'].append((node_id, base.group(1), 'inherits', path.as_posix(), {}))
            continue
        for found in re.finditer(rf'\bimport\s+((?:{_IDENT}\s*::\s*(?:\*|{_IDENT})\s*,?\s*)+)', header):
            for package in re.findall(rf'({_IDENT})\s*::', found.group(1)):
                pending['references'].append((node_id, package, 'imports', path.as_posix(), {}))
        cursor = re.match(rf'\s*\w+\s+(?:(?:static|automatic)\s+)*{_IDENT}', header)
        cursor = cursor.end() if cursor else 0
        parameter_block = re.compile(r'\s*(?:import\b[^;]*?;\s*)*#\s*\(').match(header, cursor)
        if parameter_block:
            open_at = header.index('(', parameter_block.end() - 1)
            close_at = matching(header, open_at)
            for start, entry in split_top(header[open_at + 1:close_at - 1], ','):
                found = re.search(rf'({_IDENT})\s*(?:\[[^\]]*\]\s*)*(?:=\s*(.+))?$', entry.strip(), re.S)
                if found:
                    add_parameter(graph, node_id, found.group(1), (found.group(2) or '').strip(), 'parameter',
                                  path, line_of(source, header_offset + open_at + 1 + start), language)
            cursor = close_at
        port_open = header.find('(', cursor)
        children = [child for child in units if child['parent'] is unit]
        statements = body_statements(code, unit, children)
        directions = {}
        for offset, statement in statements:
            words = statement.split()
            if words and words[0] in DIRECTIONS:
                for port in parse_ports(statement.strip(), offset):
                    directions[port['name']] = port
        if port_open >= 0:
            close_at = matching(header, port_open)
            for port in parse_ports(header[port_open + 1:close_at - 1], header_offset + port_open + 1):
                declared = directions.get(port['name'])
                if declared and port['direction'] in {'unspecified', 'interface'} and not port['data_type']:
                    port = {**port, 'direction': declared['direction'], 'data_type': declared['data_type']}
                add_port(graph, node_id, port, path, source, language)
        for offset, statement in statements:
            stripped = statement.strip()
            words = stripped.split()
            if not words:
                continue
            if words[0] in {'parameter', 'localparam'}:
                for start, entry in split_top(stripped[len(words[0]):], ','):
                    found = re.search(rf'({_IDENT})\s*(?:\[[^\]]*\]\s*)*=\s*(.+)$', entry.strip(), re.S)
                    if found:
                        add_parameter(graph, node_id, found.group(1), found.group(2).strip(), words[0], path,
                                      line_of(source, offset), language)
                continue
            if words[0] == 'import':
                for package in re.findall(rf'({_IDENT})\s*::', stripped):
                    pending['references'].append((node_id, package, 'imports', path.as_posix(), {}))
                continue
            if words[0] == 'modport':
                names = re.findall(rf'(?:^|,)\s*({_IDENT})\s*\(', stripped[len('modport'):])
                node = graph.g.nodes[node_id]
                node.attrs['modports'] = sorted(set(node.attrs.get('modports', [])) | set(names))
                continue
            if unit['kind'] in {'package'}:
                continue
            add_instances(graph, node_id, strip_leading_blocks(statement), offset, path, source, language)
    return True


def add_parameter(graph, owner, name, value, kind, path, line, language):
    node_id = f'{owner}::param:{name}'
    graph.g.upsert_node(node_id, 'variable', name=name, path=path.as_posix(), start=line, language=language,
                        declaration_kind=kind, default_value=value[:200])
    graph.g.add_edge(owner, node_id, 'declares')


def add_port(graph, owner, port, path, source, language):
    node_id = f'{owner}::port:{port["name"]}'
    graph.g.upsert_node(node_id, 'hardware_port', name=port['name'], path=path.as_posix(),
                        start=line_of(source, port['offset']), language=language, direction=port['direction'],
                        data_type=re.sub(r'\s+', ' ', port['data_type'])[:200])
    graph.g.add_edge(owner, node_id, 'declares')
    if port['direction'] == 'interface' and port['data_type']:
        interface = port['data_type'].split('.')[0].split()[-1]
        graph._hdl_pending['references'].append((node_id, interface, 'typed_by', path.as_posix(), {}))


def add_instances(graph, owner, statement, offset, path, source, language):
    found = _INSTANCE.match(statement)
    if not found:
        return
    target = found.group(1)
    if target.split('::')[-1] in KEYWORDS or target.startswith('$'):
        return
    for start, part in split_top(found.group('names'), ','):
        instance = re.match(rf'\s*({_IDENT})\s*((?:\[[^\]]*\]\s*)*)\(', part)
        if not instance:
            continue
        open_at = part.index('(', instance.end() - 1)
        connections_text = part[open_at + 1:matching(part, open_at) - 1]
        connections = []
        for position, (_, item) in enumerate(split_top(connections_text, ',')):
            item = item.strip()
            if not item:
                continue
            named = _NAMED.match(item)
            if named:
                connections.append({'port': named.group(1), 'signal': (named.group(2) or named.group(1)).strip()})
            elif item == '.*':
                connections.append({'port': '*', 'signal': '*'})
            else:
                connections.append({'position': position, 'signal': re.sub(r'\s+', ' ', item)[:120]})
        name = instance.group(1)
        node_id = f'{owner}::inst:{name}'
        absolute = statement_offset(source, offset, name)
        graph.g.upsert_node(node_id, 'hardware_instance', name=name, path=path.as_posix(), start=line_of(source, absolute),
                            language=language, module_type=target, array=instance.group(2).strip() or None,
                            parameter_overrides=re.sub(r'\s+', ' ', found.group('params') or '')[:300] or None,
                            connections=connections[:200])
        graph.g.add_edge(owner, node_id, 'contains')
        graph._hdl_pending['references'].append((node_id, target.split('::')[-1], 'instance_of', path.as_posix(),
                                                 {'connections': connections}))


def statement_offset(source, offset, name):
    found = re.compile(rf'\b{re.escape(name)}\b').search(source, offset)
    return found.start() if found else offset


def local(tag):
    return tag.rsplit('}', 1)[-1] if isinstance(tag, str) else ''


def child(element, name):
    for item in element:
        if local(item.tag) == name:
            return item
    return None


def children(element, *names):
    current = [element]
    for name in names:
        current = [item for parent in current for item in parent if local(item.tag) == name]
    return current


def value(element, name, default=''):
    found = child(element, name) if element is not None else None
    return (found.text or '').strip() if found is not None and found.text else default


def attributes(element):
    return {local(key): text for key, text in element.attrib.items()} if element is not None else {}


def vlnv_of(element):
    return ':'.join(value(element, part) for part in ('vendor', 'library', 'name', 'version'))


def vlnv_ref(element):
    values = attributes(element)
    return ':'.join(values.get(part, '') for part in ('vendor', 'library', 'name', 'version'))


def scan_ipxact(graph, path, source, file_id):
    file_node = graph.g.nodes[file_id]
    file_node.attrs.update(language='ipxact')
    if re.search(r'<!(?:DOCTYPE|ENTITY)', source, re.I):
        file_node.attrs.update(parse_status='failed', parser_warning='DTD/entity declarations are not accepted in IP-XACT input')
        return True
    try:
        root = ElementTree.fromstring(source.removeprefix('\ufeff').encode('utf-8'))
    except ElementTree.ParseError as exc:
        file_node.attrs.update(parse_status='failed', parser_warning=f'XML parse error: {exc}'[:200])
        return True
    kind = local(root.tag)
    module_id = graph._module_id(path)
    graph.g.upsert_node(module_id, 'module', name=path.name, path=path.as_posix(), language='ipxact')
    graph.g.add_edge(file_id, module_id, 'defines')
    vlnv = vlnv_of(root)
    name = value(root, 'name') or path.stem
    node_type = {'component': 'hardware_module', 'design': 'hardware_module', 'busDefinition': 'hardware_interface',
                 'abstractionDefinition': 'hardware_interface'}.get(kind)
    if node_type is None:
        file_node.attrs.update(parse_status='structural', ipxact_document=kind)
        return True
    file_node.attrs.update(parse_status='structural', ipxact_document=kind)
    node_id = 'ipxact:' + vlnv
    graph.g.upsert_node(node_id, node_type, name=name, path=path.as_posix(), language='ipxact',
                        hdl_kind='ipxact_' + re.sub(r'(?<!^)(?=[A-Z])', '_', kind).lower(), vlnv=vlnv,
                        description=value(root, 'description')[:500] or None)
    graph.g.add_edge(module_id, node_id, 'defines')
    pending = graph._hdl_pending
    pending['vlnv'].setdefault(vlnv, node_id)
    for parameter in children(root, 'parameters', 'parameter'):
        add_parameter(graph, node_id, value(parameter, 'name') or attributes(parameter).get('parameterId', ''),
                      value(parameter, 'value'), 'ipxact_parameter', path, 0, 'ipxact')
    if kind == 'abstractionDefinition':
        bus = child(root, 'busType')
        if bus is not None:
            pending['ipxact'].append((node_id, vlnv_ref(bus), 'abstracts', {}))
    if kind == 'component':
        for port in children(root, 'model', 'ports', 'port'):
            wire = child(port, 'wire')
            wire = wire if wire is not None else child(port, 'transactional')
            vector = child(wire, 'vectors') if wire is not None else None
            vector = child(vector, 'vector') if vector is not None else (child(wire, 'vector') if wire is not None else None)
            width = f'[{value(vector, "left")}:{value(vector, "right")}]' if vector is not None else ''
            add_port(graph, node_id, {'name': value(port, 'name'), 'direction': value(wire, 'direction', 'unspecified') if wire is not None else 'unspecified',
                                      'data_type': width, 'offset': 0}, path, source, 'ipxact')
        for bus in children(root, 'busInterfaces', 'busInterface'):
            bus_name = value(bus, 'name')
            bus_id = f'{node_id}::bus:{bus_name}'
            mode = next((local(item.tag) for item in bus if local(item.tag) in {
                'master', 'slave', 'system', 'mirroredMaster', 'mirroredSlave', 'mirroredSystem', 'monitor',
                'initiator', 'target', 'mirroredInitiator', 'mirroredTarget'}), 'unspecified')
            bus_type = child(bus, 'busType')
            graph.g.upsert_node(bus_id, 'hardware_interface', name=bus_name, path=path.as_posix(), language='ipxact',
                                hdl_kind='ipxact_bus_interface', interface_mode=mode,
                                bus_type=vlnv_ref(bus_type) if bus_type is not None else None)
            graph.g.add_edge(node_id, bus_id, 'declares')
            if bus_type is not None:
                pending['ipxact'].append((bus_id, vlnv_ref(bus_type), 'conforms_to', {}))
            maps = [port_map for port_map in bus.iter() if local(port_map.tag) == 'portMap']
            for port_map in maps:
                logical = value(child(port_map, 'logicalPort'), 'name')
                physical = value(child(port_map, 'physicalPort'), 'name')
                if physical:
                    graph.g.add_edge(bus_id, f'{node_id}::port:{physical}', 'maps', logical_port=logical)
        for view in children(root, 'model', 'views', 'view') + children(root, 'model', 'instantiations', 'componentInstantiation'):
            hdl_name = value(view, 'moduleName') or value(view, 'modelName')
            if hdl_name:
                graph.g.nodes[node_id].attrs.setdefault('hdl_modules', [])
                if hdl_name not in graph.g.nodes[node_id].attrs['hdl_modules']:
                    graph.g.nodes[node_id].attrs['hdl_modules'].append(hdl_name)
                pending['references'].append((node_id, hdl_name, 'implemented_by', path.as_posix(), {}))
        base = PurePosixPath(path.as_posix()).parent
        for file_entry in children(root, 'fileSets', 'fileSet', 'file'):
            file_name = value(file_entry, 'name')
            if file_name and '://' not in file_name and not file_name.startswith('$'):
                target = posixpath.normpath((base / file_name).as_posix())
                pending['files'].append((node_id, target, file_name))
    if kind == 'design':
        instances = {}
        for instance in children(root, 'componentInstances', 'componentInstance'):
            instance_name = value(instance, 'instanceName') or value(instance, 'name')
            reference = child(instance, 'componentRef')
            target = vlnv_ref(reference) if reference is not None else ''
            instance_id = f'{node_id}::inst:{instance_name}'
            instances[instance_name] = instance_id
            graph.g.upsert_node(instance_id, 'hardware_instance', name=instance_name, path=path.as_posix(),
                                language='ipxact', module_type=target)
            graph.g.add_edge(node_id, instance_id, 'contains')
            if target:
                pending['ipxact'].append((instance_id, target, 'instance_of', {}))
        for connection in [item for item in root.iter() if local(item.tag) == 'interconnection']:
            ends = [attributes(item) for item in connection if local(item.tag) == 'activeInterface']
            if len(ends) >= 2 and ends[0].get('componentRef') in instances and ends[1].get('componentRef') in instances:
                graph.g.add_edge(instances[ends[0]['componentRef']], instances[ends[1]['componentRef']], 'interconnects',
                                 name=value(connection, 'name'), from_bus=ends[0].get('busRef'), to_bus=ends[1].get('busRef'))
    return True


def resolve_hdl(graph):
    """Link pending references only when the target is unambiguous."""
    pending = graph._hdl_pending
    definitions = pending['definitions']
    for source_id, name, relation, path, extra in pending['references']:
        candidates = definitions.get(name, [])
        # Prefer the same file, then the same directory (files compiled together), then a unique global name.
        same_file = [item for item in candidates if item[1] == path]
        directory = posixpath.dirname(path)
        same_directory = [item for item in candidates if posixpath.dirname(item[1]) == directory]
        chosen = same_file if len(same_file) == 1 else same_directory if len(same_directory) == 1 else candidates
        if relation == 'implemented_by':
            chosen = [item for item in chosen if item[2] in {'module', 'macromodule', 'program', 'interface'}]
        if len(chosen) == 1:
            target = chosen[0][0]
            graph.g.add_edge(source_id, target, relation, name=name)
            if relation == 'instance_of':
                for connection in extra.get('connections', []):
                    port = connection.get('port')
                    port_id = f'{target}::port:{port}'
                    if port and port != '*' and port_id in graph.g.nodes:
                        graph.g.add_edge(source_id, port_id, 'connects', signal=connection.get('signal'))
                ports = [dst for dst, etype, _ in graph.g.edges.get(target, [])
                         if etype == 'declares' and graph.g.nodes.get(dst) and graph.g.nodes[dst].type == 'hardware_port']
                for connection in extra.get('connections', []):
                    position = connection.get('position')
                    if position is not None and position < len(ports):
                        graph.g.add_edge(source_id, ports[position], 'connects', signal=connection.get('signal'))
        else:
            target = f'hdl-external:{name}'
            if target not in graph.g.nodes:
                graph.g.upsert_node(target, 'external_symbol', name=name, resolved=False,
                                    ambiguity=len(chosen) if len(chosen) > 1 else 0, language='systemverilog')
            graph.g.add_edge(source_id, target, relation, name=name, resolved=False)
    vlnvs = pending['vlnv']
    for source_id, vlnv, relation, _ in pending['ipxact']:
        target = vlnvs.get(vlnv)
        if target is None:
            target = 'ipxact:' + vlnv
            if target not in graph.g.nodes:
                graph.g.upsert_node(target, 'external_symbol', name=vlnv.split(':')[2] if vlnv.count(':') >= 2 else vlnv,
                                    vlnv=vlnv, resolved=False, language='ipxact')
        graph.g.add_edge(source_id, target, relation, vlnv=vlnv)
    file_ids = {node.attrs.get('path'): node_id for node_id, node in graph.g.nodes.items() if node.type == 'file'}
    for source_id, target, declared in pending['files']:
        matches = [file_id for file_path, file_id in file_ids.items()
                   if file_path and (file_path == target or file_path.endswith('/' + target.lstrip('./')))]
        if len(matches) == 1:
            graph.g.add_edge(source_id, matches[0], 'implemented_in', declared_path=declared)
        else:
            node = graph.g.nodes[source_id]
            node.attrs['unresolved_files'] = sorted(set(node.attrs.get('unresolved_files', [])) | {declared})
    for key in pending:
        pending[key].clear()
