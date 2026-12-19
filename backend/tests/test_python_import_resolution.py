"""Python import edges point at the analysed modules they name."""
from codegraph_core.core import CodeGraph


def imports_of(graph, owner):
    return {(target, attrs.get('resolution')) for target, kind, attrs in graph.g.edges.get(owner, []) if kind == 'imports'}


def scan(files):
    graph = CodeGraph()
    graph.scan_sources([{'path': path, 'content': content} for path, content in files.items()])
    return graph


def test_absolute_package_imports_resolve_to_module_paths():
    graph = scan({
        'backend/__init__.py': '',
        'backend/app/__init__.py': '',
        'backend/app/db.py': 'def connect():\n    return 1\n',
        'backend/app/main.py': 'import backend.app.db\nfrom backend.app import db\nimport os\nimport fastapi\n',
    })
    edges = imports_of(graph, 'module:backend/app/main')
    assert ('module:backend/app/db', 'python_module') in edges
    # `from backend.app import db`: the package and the db submodule.
    assert ('module:backend/app/__init__', 'python_module') in edges
    assert ('module:backend/app/db', 'python_submodule') in edges
    # Standard library and third-party imports stay external.
    assert ('module:os', None) in edges and ('module:fastapi', None) in edges


def test_relative_imports_resolve_from_the_file_folder():
    graph = scan({
        'pkg/__init__.py': '',
        'pkg/util.py': 'X = 1\n',
        'pkg/sub/__init__.py': '',
        'pkg/sub/worker.py': 'from . import helpers\nfrom ..util import X\nfrom .missing import y\n',
        'pkg/sub/helpers.py': 'Y = 2\n',
    })
    edges = imports_of(graph, 'module:pkg/sub/worker')
    assert ('module:pkg/sub/helpers', 'python_submodule') in edges or ('module:pkg/sub/helpers', 'python_module') in edges
    assert ('module:pkg/util', 'python_module') in edges
    assert ('module:.missing', None) in edges


def test_src_layout_resolves_by_unique_suffix_only():
    graph = scan({
        'src/mylib/__init__.py': '',
        'src/mylib/core.py': 'def run():\n    return 1\n',
        'tests/test_core.py': 'from mylib.core import run\nimport config\n',
        'a/config.py': 'A = 1\n',
        'b/config.py': 'B = 1\n',
    })
    edges = imports_of(graph, 'module:tests/test_core')
    assert ('module:src/mylib/core', 'python_module') in edges
    # Two folders define `config`: ambiguous, so it is not guessed.
    assert ('module:config', None) in edges


def test_function_scoped_import_keeps_its_owner():
    graph = scan({
        'app/__init__.py': '',
        'app/models.py': 'class User:\n    pass\n',
        'app/views.py': 'def view():\n    from app.models import User\n    return User\n',
    })
    owner = next(key for key in graph.g.nodes if key.startswith('function:app/views.py'))
    assert ('module:app/models', 'python_module') in imports_of(graph, owner)
