import ast
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Set, Optional, Any

from archmap.graph import Node, Edge, SymbolChunk, CallEdge, ArchitectureGraph


@dataclass
class ScanResult:
    nodes: Dict[str, Node] = field(default_factory=dict)
    edges: List[Edge] = field(default_factory=list)


GITHUB_URL_RE = re.compile(r"^https?://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$")
GITHUB_SHORTHAND_RE = re.compile(r"^gh:([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)$")


def normalize_github_url(target: str) -> Optional[str]:
    """Return canonical https://github.com/owner/repo URL if target is a GitHub repo ref."""
    t = target.strip()
    m = GITHUB_URL_RE.match(t) or GITHUB_SHORTHAND_RE.match(t)
    if not m:
        return None
    return f"https://github.com/{m.group(1)}.git"


@contextmanager
def open_target(target: str) -> Iterator[str]:
    """Yield a local directory path, cloning a public GitHub repo ephemerally when given a URL."""
    gh_url = normalize_github_url(target)
    if not gh_url:
        yield target
        return
    with tempfile.TemporaryDirectory(prefix="archmap_repo_") as tmpdir:
        proc = subprocess.run(
            ["git", "clone", "--depth", "1", "--quiet", gh_url, tmpdir],
            capture_output=True,
            text=True,
            timeout=90,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "git clone failed").strip()
            raise RuntimeError(f"Failed to clone {gh_url}: {err}")
        yield tmpdir


class CodeScanner:
    def __init__(self, root_dir: str, ignore_dirs: Optional[Set[str]] = None):
        self.root_dir = Path(os.path.abspath(root_dir))
        self.ignore_dirs = ignore_dirs or {
            ".git", "node_modules", "__pycache__", ".venv", "venv",
            "dist", "build", "target", "env", ".hermes", "assets"
        }
        self.nodes: Dict[str, Node] = {}
        self.edges: List[Edge] = []
        self.symbols: List[SymbolChunk] = []
        self.internal_modules: Set[str] = set()

    def _get_module_name(self, file_path: Path) -> str:
        rel = file_path.relative_to(self.root_dir)
        parts = list(rel.with_suffix("").parts)
        if parts and parts[-1] == "__init__":
            parts = parts[:-1]
        return ".".join(parts)

    def _determine_layer(self, file_path: Path, content: str) -> str:
        path_str = str(file_path.relative_to(self.root_dir)).lower()
        if "test" in path_str or "tests/" in path_str:
            return "Test"
        if "cli" in path_str or "main.py" in path_str or "cmd/" in path_str:
            return "CLI / UI"
        if "service" in path_str or "logic" in path_str or "engine" in path_str:
            return "Service / Logic"
        if "model" in path_str or "db" in path_str or "storage" in path_str or "schema" in path_str:
            return "Data / Model"
        if "util" in path_str or "common" in path_str or "helper" in path_str:
            return "Utils / Shared"
        return "Core / App"

    @staticmethod
    def _extract_calls(node: ast.AST) -> List[str]:
        calls: Set[str] = set()
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                fn = sub.func
                if isinstance(fn, ast.Name):
                    calls.add(fn.id)
                elif isinstance(fn, ast.Attribute):
                    calls.add(fn.attr)
        return sorted(calls)

    def scan_python_file(self, file_path: Path) -> Node:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()

        lines = content.splitlines()
        loc = len(lines)
        rel_path = str(file_path.relative_to(self.root_dir))
        module_name = self._get_module_name(file_path)

        node = Node(
            id=module_name,
            label=module_name.split(".")[-1] or module_name,
            path=rel_path,
            kind="module",
            layer=self._determine_layer(file_path, content),
            loc=loc,
            exports=[],
            metadata={"language": "python"}
        )

        # Top-of-module chunk captures module docstrings, constants, and imports
        top_end = min(len(lines), 60)
        if top_end > 0:
            self.symbols.append(SymbolChunk(
                id=f"{rel_path}:(module):1",
                file=rel_path,
                module=module_name,
                name="(module)",
                kind="module",
                start=1,
                end=top_end,
                text="\n".join(lines[:top_end]),
                calls=[],
            ))

        try:
            tree = ast.parse(content)
            for item in tree.body:
                if isinstance(item, (ast.Import, ast.ImportFrom)):
                    self._process_py_import(module_name, item)
                elif isinstance(item, ast.ClassDef):
                    node.exports.append(f"class {item.name}")
                elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    node.exports.append(f"func {item.name}")

            # Walk all classes and functions (including methods) for symbol & call graph
            for sub in ast.walk(tree):
                if isinstance(sub, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    end = getattr(sub, "end_lineno", None) or sub.lineno
                    kind = "class" if isinstance(sub, ast.ClassDef) else "function"
                    calls = self._extract_calls(sub) if kind == "function" else []
                    self.symbols.append(SymbolChunk(
                        id=f"{rel_path}:{sub.name}:{sub.lineno}",
                        file=rel_path,
                        module=module_name,
                        name=sub.name,
                        kind=kind,
                        start=sub.lineno,
                        end=end,
                        text="\n".join(lines[sub.lineno - 1:end]),
                        calls=calls,
                    ))
        except SyntaxError:
            imports = re.findall(r"^import\s+([\w\.]+)", content, re.M)
            from_imports = re.findall(r"^from\s+([\w\.]+)\s+import", content, re.M)
            for imp in imports + from_imports:
                self.edges.append(Edge(source=module_name, target=imp, kind="dependency"))

        return node

    def _process_py_import(self, source: str, item: Any):
        if isinstance(item, ast.Import):
            for name in item.names:
                self.edges.append(Edge(source=source, target=name.name, kind="import"))
        elif isinstance(item, ast.ImportFrom):
            if item.module:
                target = item.module
                if item.level > 0:
                    source_parts = source.split(".")
                    target = ".".join(source_parts[:-(item.level - 1)]) + "." + item.module
                self.edges.append(Edge(source=source, target=target, kind="import_from"))

    def _build_call_edges(self, unique_module_edges: List[Edge]) -> List[CallEdge]:
        by_name: Dict[str, List[SymbolChunk]] = {}
        for sym in self.symbols:
            if sym.kind != "module":
                by_name.setdefault(sym.name, []).append(sym)

        imported_targets: Dict[str, Set[str]] = {}
        for edge in unique_module_edges:
            imported_targets.setdefault(edge.source, set()).add(edge.target)

        seen: Set[tuple] = set()
        call_edges: List[CallEdge] = []
        for sym in self.symbols:
            if not sym.calls:
                continue
            allowed_modules = imported_targets.get(sym.module, set()) | {sym.module}
            for callee_name in sym.calls:
                candidates = by_name.get(callee_name, [])
                if not candidates:
                    continue
                # Prefer same module or imported module targets to reduce name collisions
                scoped = [c for c in candidates if c.module in allowed_modules]
                targets = scoped if scoped else candidates
                for tgt in targets:
                    if tgt.id == sym.id:
                        continue
                    key = (sym.id, tgt.id)
                    if key not in seen:
                        seen.add(key)
                        call_edges.append(CallEdge(source=sym.id, target=tgt.id))
        return call_edges

    def scan(self) -> ArchitectureGraph:
        python_files = []
        for root, dirs, files in os.walk(self.root_dir):
            dirs[:] = [d for d in dirs if d not in self.ignore_dirs and not d.startswith(".")]
            for f in files:
                if f.endswith(".py"):
                    python_files.append(Path(root) / f)

        for f in sorted(python_files):
            self.internal_modules.add(self._get_module_name(f))

        for f in sorted(python_files):
            node = self.scan_python_file(f)
            self.nodes[node.id] = node

        final_edges = []
        for edge in self.edges:
            target = edge.target
            match = False
            for internal in sorted(self.internal_modules, key=len, reverse=True):
                if target == internal or target.startswith(internal + "."):
                    edge.target = internal
                    match = True
                    break
            if match:
                final_edges.append(edge)
            else:
                edge.kind = "external"

        seen_edges = set()
        unique_edges = []
        for e in final_edges:
            key = (e.source, e.target)
            if key not in seen_edges and e.source != e.target:
                unique_edges.append(e)
                seen_edges.add(key)

        call_edges = self._build_call_edges(unique_edges)
        return ArchitectureGraph(
            nodes=list(self.nodes.values()),
            edges=unique_edges,
            root_path=str(self.root_dir),
            symbols=self.symbols,
            call_edges=call_edges,
        )


def scan_directory(path: str) -> ArchitectureGraph:
    with open_target(path) as local_path:
        scanner = CodeScanner(local_path)
        return scanner.scan()
