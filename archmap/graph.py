from collections import deque
from dataclasses import dataclass, field
from typing import Dict, List, Set, Optional, Any
import json


@dataclass
class Node:
    id: str
    label: str
    path: str
    kind: str = "module"
    layer: str = "Core"
    loc: int = 0
    exports: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "path": self.path,
            "kind": self.kind,
            "layer": self.layer,
            "loc": self.loc,
            "exports": self.exports,
            "metadata": self.metadata
        }


@dataclass
class Edge:
    source: str
    target: str
    kind: str = "import"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "target": self.target,
            "kind": self.kind
        }


@dataclass
class SymbolChunk:
    """AST-extracted code unit (module header, class, or function) with call metadata."""
    id: str
    file: str
    module: str
    name: str
    kind: str
    start: int
    end: int
    text: str
    calls: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "file": self.file,
            "module": self.module,
            "name": self.name,
            "kind": self.kind,
            "start": self.start,
            "end": self.end,
            "calls": self.calls,
        }


@dataclass
class CallEdge:
    """Directed call relationship between two SymbolChunk IDs."""
    source: str
    target: str
    kind: str = "calls"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "target": self.target,
            "kind": self.kind,
        }


class ArchitectureGraph:
    def __init__(
        self,
        nodes: List[Node],
        edges: List[Edge],
        root_path: str = "",
        symbols: Optional[List[SymbolChunk]] = None,
        call_edges: Optional[List[CallEdge]] = None,
    ):
        self.nodes = {n.id: n for n in nodes}
        self.edges = edges
        self.root_path = root_path
        self.symbols: List[SymbolChunk] = symbols or []
        self.symbol_map: Dict[str, SymbolChunk] = {s.id: s for s in self.symbols}
        self.call_edges: List[CallEdge] = call_edges or []

    def get_layers(self) -> Dict[str, List[Node]]:
        layers: Dict[str, List[Node]] = {}
        for node in self.nodes.values():
            layers.setdefault(node.layer, []).append(node)
        return layers

    def in_degrees(self) -> Dict[str, int]:
        degrees = {nid: 0 for nid in self.nodes}
        for e in self.edges:
            if e.target in degrees:
                degrees[e.target] += 1
        return degrees

    def out_degrees(self) -> Dict[str, int]:
        degrees = {nid: 0 for nid in self.nodes}
        for e in self.edges:
            if e.source in degrees:
                degrees[e.source] += 1
        return degrees

    def detect_cycles(self) -> List[List[str]]:
        adj: Dict[str, List[str]] = {nid: [] for nid in self.nodes}
        for e in self.edges:
            if e.source in adj and e.target in adj:
                adj[e.source].append(e.target)

        visited: Set[str] = set()
        rec_stack: Set[str] = set()
        cycles: List[List[str]] = []

        def dfs(node: str, path: List[str]):
            visited.add(node)
            rec_stack.add(node)
            path.append(node)

            for neighbor in adj.get(node, []):
                if neighbor not in visited:
                    dfs(neighbor, path)
                elif neighbor in rec_stack:
                    idx = path.index(neighbor)
                    cycles.append(path[idx:] + [neighbor])

            path.pop()
            rec_stack.remove(node)

        for nid in self.nodes:
            if nid not in visited:
                dfs(nid, [])

        return cycles

    def communities(self, max_groups: int = 12) -> List[Dict[str, Any]]:
        """Group tightly connected modules via undirected connected components."""
        adj: Dict[str, Set[str]] = {nid: set() for nid in self.nodes}
        for e in self.edges:
            if e.source in adj and e.target in adj and e.source != e.target:
                adj[e.source].add(e.target)
                adj[e.target].add(e.source)
        for ce in self.call_edges:
            s_sym = self.symbol_map.get(ce.source)
            t_sym = self.symbol_map.get(ce.target)
            if s_sym and t_sym and s_sym.module in adj and t_sym.module in adj and s_sym.module != t_sym.module:
                adj[s_sym.module].add(t_sym.module)
                adj[t_sym.module].add(s_sym.module)

        visited: Set[str] = set()
        groups: List[List[str]] = []
        for nid in sorted(adj):
            if nid in visited:
                continue
            comp: List[str] = []
            q = deque([nid])
            visited.add(nid)
            while q:
                cur = q.popleft()
                comp.append(cur)
                for nb in sorted(adj[cur]):
                    if nb not in visited:
                        visited.add(nb)
                        q.append(nb)
            if len(comp) >= 2:
                groups.append(sorted(comp))

        groups.sort(key=lambda g: (-len(g), g[0]))
        out: List[Dict[str, Any]] = []
        for grp in groups[:max_groups]:
            symbols_in_grp = [
                s.name for s in self.symbols
                if s.module in grp and s.kind != "module"
            ][:15]
            out.append({
                "modules": grp,
                "size": len(grp),
                "key_symbols": symbols_in_grp,
            })
        return out

    def _bfs_hops(self, start_ids: List[str], adj: Dict[str, Set[str]], hops: int) -> Dict[str, int]:
        dist: Dict[str, int] = {}
        q = deque()
        start_set = set(start_ids)
        for sid in start_ids:
            q.append((sid, 0))
        while q:
            cur, d = q.popleft()
            if d >= hops:
                continue
            for nb in sorted(adj.get(cur, set())):
                if nb in start_set:
                    continue
                if nb not in dist or d + 1 < dist[nb]:
                    dist[nb] = d + 1
                    q.append((nb, d + 1))
        return dist

    def symbol_impact(self, query_symbol: str, hops: int = 2) -> Dict[str, Any]:
        """Compute bounded N-hop callers (upstream) and callees (downstream) for a symbol."""
        q_lower = query_symbol.strip().lower()
        exact = [s for s in self.symbols if s.kind != "module" and (s.name.lower() == q_lower or s.id.lower() == q_lower)]
        matches = exact or [s for s in self.symbols if s.kind != "module" and q_lower in s.id.lower()]
        if not matches:
            return {"query": query_symbol, "hops": hops, "matched": [], "callers": [], "callees": []}

        fwd: Dict[str, Set[str]] = {}
        rev: Dict[str, Set[str]] = {}
        for ce in self.call_edges:
            fwd.setdefault(ce.source, set()).add(ce.target)
            rev.setdefault(ce.target, set()).add(ce.source)

        seed_ids = [m.id for m in matches]
        callee_dist = self._bfs_hops(seed_ids, fwd, hops)
        caller_dist = self._bfs_hops(seed_ids, rev, hops)

        def _fmt(dmap: Dict[str, int]) -> List[Dict[str, Any]]:
            rows = []
            for sid, d in sorted(dmap.items(), key=lambda x: (x[1], x[0])):
                sym = self.symbol_map.get(sid)
                if sym:
                    rows.append({
                        "id": sym.id,
                        "name": sym.name,
                        "kind": sym.kind,
                        "file": sym.file,
                        "lines": f"{sym.start}-{sym.end}",
                        "hop": d,
                    })
            return rows

        return {
            "query": query_symbol,
            "hops": hops,
            "matched": [{"id": m.id, "file": m.file, "lines": f"{m.start}-{m.end}", "kind": m.kind} for m in matches],
            "callers": _fmt(caller_dist),
            "callees": _fmt(callee_dist),
        }

    def summary(self) -> Dict[str, Any]:
        in_deg = self.in_degrees()
        out_deg = self.out_degrees()
        total_loc = sum(n.loc for n in self.nodes.values())
        layers = self.get_layers()
        cycles = self.detect_cycles()
        func_count = sum(1 for s in self.symbols if s.kind != "module")

        return {
            "total_nodes": len(self.nodes),
            "total_edges": len(self.edges),
            "total_symbols": func_count,
            "total_calls": len(self.call_edges),
            "total_loc": total_loc,
            "layer_distribution": {k: len(v) for k, v in layers.items()},
            "cycles_count": len(cycles),
            "cycles": cycles,
            "communities": self.communities(),
            "hotspots": sorted(
                [{"id": nid, "dependents": in_deg[nid], "dependencies": out_deg[nid]} for nid in self.nodes],
                key=lambda x: (x["dependents"], x["dependencies"]),
                reverse=True
            )[:5]
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps({
            "root_path": self.root_path,
            "summary": self.summary(),
            "nodes": [n.to_dict() for n in self.nodes.values()],
            "edges": [e.to_dict() for e in self.edges],
            "symbols": [s.to_dict() for s in self.symbols],
            "call_edges": [ce.to_dict() for ce in self.call_edges],
        }, indent=indent)
