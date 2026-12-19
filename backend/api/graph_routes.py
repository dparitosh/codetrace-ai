"""Provider-neutral source graph endpoints."""

from __future__ import annotations

import subprocess
import os
import hashlib
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Dict, List, Literal, Optional
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, status, Depends
from services.analysis_capacity import analysis_capacity, require_analysis_capacity
from pydantic import BaseModel, Field, HttpUrl, field_validator

from core.config import settings
from services.git_isolation import git_command, git_environment

graph_router = APIRouter(tags=["Graph Analysis"])
MAX_LOCAL_FILES = settings.MAX_LOCAL_FILES
MAX_LOCAL_PAYLOAD_BYTES = settings.MAX_LOCAL_PAYLOAD_BYTES


def source_scan_config(extensions=None):
    from graph.codegraph_integration import CodeGraph  # Initialize core import path.
    from codegraph_core import ScanConfig
    config = ScanConfig(extensions=set(extensions or settings.SOURCE_EXTENSIONS or []) or None,
                        max_file_size=settings.MAX_SOURCE_FILE_BYTES,
                        max_nodes=settings.MAX_GRAPH_NODES, max_edges=settings.MAX_GRAPH_EDGES)
    if settings.SOURCE_EXCLUDES is not None:
        config.excludes = set(settings.SOURCE_EXCLUDES)
    return config


@graph_router.get('/configuration', summary='Public source selection and display settings')
def source_configuration():
    config = source_scan_config()
    from codegraph_core.hdl_scanner import IPXACT_PATTERN, IPXACT_SNIFF_BYTES
    from codegraph_core.project_scanner import MANIFEST_EXTENSIONS, MANIFEST_NAMES
    detected = {'.xml': {'pattern': IPXACT_PATTERN, 'sniff_bytes': IPXACT_SNIFF_BYTES, 'format': 'IP-XACT'}} \
        if config.sniffs('detected.xml') else {}
    return {'extensions': sorted(config.allowed_extensions()), 'excludes': sorted(config.excludes),
            'content_detected_extensions': detected,
            'manifest_extensions': sorted(MANIFEST_EXTENSIONS) if config.include_manifests else [],
            'manifest_names': sorted(MANIFEST_NAMES) if config.include_manifests else [],
            'respect_gitignore': settings.SOURCE_RESPECT_GITIGNORE, 'skip_generated': settings.SOURCE_SKIP_GENERATED,
            'max_files': settings.MAX_LOCAL_FILES, 'max_payload_bytes': settings.MAX_LOCAL_PAYLOAD_BYTES,
            'max_file_bytes': config.max_file_size, 'graph_preview_nodes': settings.GRAPH_PREVIEW_NODES,
            'graph_preview_edges': settings.GRAPH_PREVIEW_EDGES,
            'request_timeout_seconds': settings.REQUEST_TIMEOUT_SECONDS,
            'max_trace_manifest_bytes': settings.MAX_TRACE_MANIFEST_BYTES}


class Node(BaseModel):
    id: str
    label: str
    type: str
    properties: Dict[str, Any] = Field(default_factory=dict)


class Edge(BaseModel):
    source: str
    target: str
    type: str
    properties: Dict[str, Any] = Field(default_factory=dict)


class GraphData(BaseModel):
    nodes: List[Node]
    edges: List[Edge]
    metadata: Dict[str, Any]
    source_assessments: Optional[Dict[str, Any]] = None


class LocalSourceFile(BaseModel):
    path: str = Field(..., min_length=1, max_length=2048, description="Relative source path")
    content: str = Field(..., description="UTF-8 source contents")
    size: Optional[int] = Field(default=None, ge=0)
    last_modified: Optional[int] = Field(default=None, ge=0)

    @field_validator("path")
    @classmethod
    def validate_relative_path(cls, value: str) -> str:
        raw = value.replace("\\", "/")
        path = PurePosixPath(raw)
        if (not path.name or path.is_absolute() or PureWindowsPath(raw).drive
                or ".." in path.parts or ":" in raw or "\x00" in raw):
            raise ValueError("path must be a non-empty relative source path")
        return path.as_posix()


class LocalGraphRequest(BaseModel):
    files: List[LocalSourceFile] = Field(..., min_length=1)
    extensions: Optional[List[str]] = None
    profile: Literal["standard", "strict"] = "standard"


class GitLabGraphRequest(BaseModel):
    project_url: HttpUrl = Field(..., description="HTTPS GitLab project URL")
    ref: Optional[str] = Field(default=None, description="Optional branch or tag")


def _serialize_graph(graph: Any, metadata: Dict[str, Any]) -> Dict[str, Any]:
    nodes = [{"id": node_id, "label": node.attrs.get("name", node_id), "type": node.type, "properties": node.attrs} for node_id, node in graph.g.nodes.items()]
    edges = [{"source": source, "target": target, "type": edge_type, "properties": attrs} for source, outgoing in graph.g.edges.items() for target, edge_type, attrs in outgoing]
    known = {node["id"] for node in nodes}
    for edge in edges:
        for endpoint in (edge["source"], edge["target"]):
            if endpoint not in known:
                if len(nodes) >= settings.MAX_GRAPH_NODES:
                    raise HTTPException(413, 'Graph node limit exceeded; analyze a smaller source selection')
                nodes.append({"id": endpoint, "label": endpoint, "type": "external_symbol", "properties": {"resolved": False}})
                known.add(endpoint)
    return {"nodes": nodes, "edges": edges, "metadata": {**metadata, "nodes": len(nodes), "edges": len(edges)}}


def validate_source_limits(request: LocalGraphRequest) -> int:
    payload_size = sum(len(file.content.encode("utf-8")) for file in request.files)
    if len(request.files) > settings.MAX_LOCAL_FILES or payload_size > settings.MAX_LOCAL_PAYLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"Local source is limited to {settings.MAX_LOCAL_FILES} files and {settings.MAX_LOCAL_PAYLOAD_BYTES} bytes")
    oversized = [file.path for file in request.files if len(file.content.encode('utf-8')) > settings.MAX_SOURCE_FILE_BYTES]
    if oversized:
        raise HTTPException(status_code=413, detail=f"Source files are limited to {settings.MAX_SOURCE_FILE_BYTES} bytes each: " + ', '.join(oversized[:5]))
    paths = [file.path for file in request.files]
    if len(paths) != len(set(paths)):
        raise HTTPException(status_code=422, detail="Duplicate source paths are not allowed")
    return payload_size


def build_graph_from_files(request: LocalGraphRequest) -> Dict[str, Any]:
    payload_size = validate_source_limits(request)
    from graph.codegraph_integration import CodeGraph
    scan_config = source_scan_config(request.extensions)
    if request.profile == "strict":
        unsupported = [file.path for file in request.files if not scan_config.accepts(file.path, file.content)]
        if unsupported:
            raise HTTPException(status_code=422, detail="Strict profile only accepts configured source extensions: " + ", ".join(unsupported[:5]))
    graph = CodeGraph(scan_config)
    from codegraph_core.core import GraphLimitExceeded
    try:
        summary = graph.scan_sources([file.model_dump() for file in request.files])
    except GraphLimitExceeded as exc:
        raise HTTPException(413, str(exc)) from exc
    if not summary['files']:
        raise HTTPException(422, 'No supported source files were selected')
    digest = hashlib.sha256(json.dumps(sorted((file.path, hashlib.sha256(file.content.encode()).hexdigest()) for file in request.files)).encode()).hexdigest()
    result = _serialize_graph(graph, {**summary, "source_digest": digest, "source": "local_folder", "analysis_profile": request.profile, "selected_files": len(request.files), "selected_bytes": payload_size, "source_paths": [file.path for file in request.files], "source_file_digests": {file.path: hashlib.sha256(file.content.encode()).hexdigest() for file in request.files}})
    from api.quality_routes import assess_graph_quality
    from api.security_routes import scan_local_source
    scanned_paths = {node['properties']['path'] for node in result['nodes'] if node['type'] == 'file'}
    result['source_assessments'] = {
        'source_digest': digest,
        'summary': {'total_files': summary['files'], 'total_lines': sum(
            int(node['properties'].get('loc', 0)) for node in result['nodes'] if node['type'] == 'file')},
        'quality': assess_graph_quality(result).model_dump(),
        'security': scan_local_source(LocalGraphRequest(files=[file for file in request.files
            if file.path in scanned_paths])).model_dump(),
    }
    result['metadata']['snapshot_id'] = hashlib.sha256(json.dumps(
        [result['nodes'], result['edges']], sort_keys=True).encode()).hexdigest()
    return result


def build_graph_from_directory(directory: Path, source: str, project_url: Optional[str] = None) -> Dict[str, Any]:
    from graph.codegraph_integration import CodeGraph
    from codegraph_core.source_filters import (GITIGNORE, HEADER_BYTES, IgnoreRules, IgnoreStack,
                                               generated_reason)
    from codegraph_core.hdl_scanner import IPXACT_SNIFF_BYTES, is_ipxact
    config = source_scan_config()
    files = []
    total = 0
    skipped = {'unsupported': 0, 'non_utf8': 0, 'symlinks': 0, 'excluded_directories': 0,
               'gitignored': 0, 'oversized': 0, 'generated': 0, 'unreadable': 0}
    unsupported_extensions = {}
    skipped_examples: Dict[str, List[str]] = {}
    ignores = IgnoreStack()
    if settings.SOURCE_RESPECT_GITIGNORE:
        # Git also honours the repository-local .git/info/exclude (often used for
        # machine-specific folders such as bundled runtimes). It has lower
        # precedence than .gitignore files, so it is added as the first layer.
        exclude_file = directory / '.git' / 'info' / 'exclude'
        try:
            if exclude_file.is_file() and not exclude_file.is_symlink() and exclude_file.stat().st_size <= 1_000_000:
                ignores.add('', IgnoreRules.from_text(exclude_file.read_text(encoding='utf-8', errors='ignore')))
        except OSError:
            pass

    def note(reason: str, relative: str) -> None:
        skipped[reason] += 1
        examples = skipped_examples.setdefault(reason, [])
        if len(examples) < 10:
            examples.append(relative)

    def unreadable_directory(error: OSError) -> None:
        # A locked sub-folder (another account's cache, a running database's data
        # directory) must not fail the whole scan: skip it and report it. Only an
        # unreadable root means there is nothing to analyse.
        failed = Path(error.filename) if error.filename else directory
        try:
            relative = failed.relative_to(directory).as_posix()
        except ValueError:
            relative = ''
        if relative in ('', '.'):
            raise HTTPException(422, 'Source folder is not readable') from error
        note('unreadable', relative + '/')
    for current, directories, names in os.walk(directory, followlinks=False, onerror=unreadable_directory):
        current_path = Path(current)
        relative_dir = current_path.relative_to(directory).as_posix()
        relative_dir = '' if relative_dir == '.' else relative_dir
        if settings.SOURCE_RESPECT_GITIGNORE and GITIGNORE in names:
            ignore_file = current_path / GITIGNORE
            try:
                if not ignore_file.is_symlink() and ignore_file.stat().st_size <= 1_000_000:
                    ignores.add(relative_dir, IgnoreRules.from_text(
                        ignore_file.read_text(encoding='utf-8', errors='ignore')))
            except OSError:
                pass
        original_count = len(directories)
        kept = []
        for name in sorted(directories):
            child = current_path / name
            if name in config.excludes or child.is_symlink() or (child / 'pyvenv.cfg').is_file():
                continue
            relative = f'{relative_dir}/{name}' if relative_dir else name
            if ignores.ignored(relative, True):
                skipped['gitignored'] += 1
                continue
            kept.append(name)
        directories[:] = kept
        skipped['excluded_directories'] += original_count - len(directories)
        for name in sorted(names):
            path = current_path / name
            relative = f'{relative_dir}/{name}' if relative_dir else name
            if path.is_symlink():
                skipped['symlinks'] += 1
                continue
            sniff = path.suffix.lower() not in config.allowed_extensions() and not config.is_manifest(path)
            if sniff and not config.sniffs(path):
                skipped['unsupported'] += 1
                extension = path.suffix.lower() or '(no extension)'
                # Counts only: never open or retain excluded configuration contents.
                unsupported_extensions[extension] = unsupported_extensions.get(extension, 0) + 1
                continue
            if ignores.ignored(relative, False):
                skipped['gitignored'] += 1
                continue
            try:
                if path.stat().st_size > config.max_file_size:
                    note('oversized', relative)
                    continue
                with path.open('rb') as stream:
                    data = stream.read(config.max_file_size + 1)
            except OSError:
                note('unreadable', relative)
                continue
            if len(data) > config.max_file_size:
                note('oversized', relative)
                continue
            head = data[:max(HEADER_BYTES, IPXACT_SNIFF_BYTES)].decode('utf-8', errors='ignore')
            if sniff and not is_ipxact(head[:IPXACT_SNIFF_BYTES]):
                skipped['unsupported'] += 1
                extension = path.suffix.lower() or '(no extension)'
                unsupported_extensions[extension] = unsupported_extensions.get(extension, 0) + 1
                continue
            if settings.SOURCE_SKIP_GENERATED and generated_reason(relative, head[:HEADER_BYTES]):
                note('generated', relative)
                continue
            try:
                content = data.decode('utf-8')
            except UnicodeDecodeError:
                note('non_utf8', relative)
                continue
            total += len(data)
            if total > settings.MAX_LOCAL_PAYLOAD_BYTES or len(files) >= settings.MAX_LOCAL_FILES:
                raise HTTPException(status_code=413, detail=(
                    f"Repository exceeds analysis limits ({settings.MAX_LOCAL_FILES} files, "
                    f"{settings.MAX_LOCAL_PAYLOAD_BYTES} bytes). Raise MAX_LOCAL_FILES / "
                    "MAX_LOCAL_PAYLOAD_BYTES in .env.local, add folders to SOURCE_EXCLUDES or "
                    "analyze a sub-folder."))
            files.append(LocalSourceFile(path=relative, content=content))
    if not files:
        raise HTTPException(status_code=422, detail="No supported UTF-8 source files found")
    graph = build_graph_from_files(LocalGraphRequest(files=files))
    graph['metadata'].update(source=source, project_url=project_url, skipped=skipped,
                             skipped_examples=skipped_examples)
    graph['metadata']['source_coverage'] = {
        'configured_extensions': sorted(config.allowed_extensions()),
        'captured_extensions': sorted({Path(file.path).suffix.lower() for file in files}),
        'unsupported_extension_counts': dict(sorted(unsupported_extensions.items())),
        'excluded_directories': sorted(config.excludes),
        'excluded_directory_contents_inventoried': False,
        'configuration_contract_analysis': 'not_performed; explicit OpenAPI artifacts are classified separately',
    }
    return graph


def _validate_gitlab_url(project_url: str) -> str:
    parsed = urlparse(project_url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise HTTPException(status_code=400, detail="GitLab project URLs must use HTTPS")
    if parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.port not in (None, 443):
        raise HTTPException(status_code=400, detail="Use a plain HTTPS project URL without credentials, query, fragment, or custom port")
    if parsed.hostname.lower() not in {host.lower() for host in settings.GITLAB_ALLOWED_HOSTS}:
        raise HTTPException(status_code=400, detail="GitLab host is not in GITLAB_ALLOWED_HOSTS")
    if len(parsed.path.strip("/").split("/")) < 2 or "/-/" in parsed.path:
        raise HTTPException(status_code=400, detail="A GitLab project path is required")
    return project_url.rstrip("/")


@graph_router.post("/local", response_model=GraphData, summary="Build a graph from local source files")
def generate_local_graph(request: LocalGraphRequest):
    with analysis_capacity():
        return build_graph_from_files(request)


@graph_router.post("/local/analyze", summary="Analyze local source files", dependencies=[Depends(require_analysis_capacity)])
def analyze_local_sources(request: LocalGraphRequest):
    graph = build_graph_from_files(request)
    total_lines = sum(int(node["properties"].get("loc", 0)) for node in graph["nodes"] if node["type"] == "file")
    return {"analysis_id": f"local-{int(datetime.now(timezone.utc).timestamp() * 1000)}", "status": "completed", "repository": "local-folder", "branch": "local", "results": {"summary": {"total_files": graph["metadata"].get("files", 0), "total_lines": total_lines}, "graph": graph}}


@graph_router.post("/gitlab", response_model=GraphData, summary="Build a graph from a GitLab project", dependencies=[Depends(require_analysis_capacity)])
def generate_gitlab_graph(request: GitLabGraphRequest):
    project_url = _validate_gitlab_url(str(request.project_url))
    clone_url = project_url if project_url.endswith(".git") else f"{project_url}.git"
    command = git_command() + ["clone", "--depth", "1"]
    if request.ref:
        command.extend(["--branch", request.ref])
    with tempfile.TemporaryDirectory(prefix="codetrace-gitlab-") as temp_dir:
        target = Path(temp_dir) / "project"
        try:
            completed = subprocess.run(command + ["--", clone_url, str(target)], capture_output=True, text=True, timeout=settings.GITLAB_CLONE_TIMEOUT_SECONDS, check=False,
                                       env=git_environment(Path(temp_dir) / 'git-home'))
        except FileNotFoundError as exc:
            raise HTTPException(status_code=503, detail="Git is required for GitLab project analysis") from exc
        except subprocess.TimeoutExpired as exc:
            raise HTTPException(status_code=504, detail="GitLab clone timed out") from exc
        if completed.returncode != 0:
            raise HTTPException(status_code=422, detail="GitLab project could not be cloned; verify project access and URL")
        return build_graph_from_directory(target, "gitlab", project_url)
