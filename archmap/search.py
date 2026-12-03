"""Zero-dependency hybrid code search combining BM25, exact symbol matching, RRF, and call-graph expansion."""

import math
import re
from collections import Counter, deque
from typing import Dict, List, Set, Tuple, Any

from archmap.graph import ArchitectureGraph, SymbolChunk

OVERVIEW_HINTS = (
    "overview",
    "overall",
    "architecture",
    "this project",
    "the project",
    "this repo",
    "the repo",
    "codebase",
    "whole project",
    "entire repo",
)


def tokenize_code(text: str) -> List[str]:
    """Split identifiers on snake_case and camelCase boundaries for code search."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    return [tok.lower() for tok in re.findall(r"[A-Za-z0-9_]+", spaced) if len(tok) >= 2]


class BM25Index:
    """Pure-Python Okapi BM25 scorer over AST SymbolChunks."""

    def __init__(self, symbols: List[SymbolChunk], k1: float = 1.5, b: float = 0.75):
        self.symbols = symbols
        self.k1 = k1
        self.b = b
        self.docs_tokens: List[List[str]] = [
            tokenize_code(f"{s.file} {s.name} {s.text}") for s in symbols
        ]
        self.doc_freqs: Counter = Counter()
        self.term_freqs: List[Counter] = []
        total_len = 0
        for toks in self.docs_tokens:
            tf = Counter(toks)
            self.term_freqs.append(tf)
            total_len += len(toks)
            for term in tf:
                self.doc_freqs[term] += 1
        self.n_docs = len(symbols)
        self.avg_dl = (total_len / self.n_docs) if self.n_docs else 1.0

    def rank(self, query: str, limit: int = 10) -> List[Tuple[str, float]]:
        q_tokens = tokenize_code(query)
        if not q_tokens or self.n_docs == 0:
            return []
        scores: List[Tuple[str, float]] = []
        for idx, tf in enumerate(self.term_freqs):
            dl = len(self.docs_tokens[idx]) or 1
            score = 0.0
            for term in q_tokens:
                df = self.doc_freqs.get(term, 0)
                if df == 0:
                    continue
                idf = math.log(1.0 + (self.n_docs - df + 0.5) / (df + 0.5))
                f = tf.get(term, 0)
                if f > 0:
                    denom = f + self.k1 * (1.0 - self.b + self.b * (dl / self.avg_dl))
                    score += idf * (f * (self.k1 + 1.0)) / denom
            if score > 0:
                scores.append((self.symbols[idx].id, score))
        scores.sort(key=lambda x: x[1], reverse=True)
        return scores[:limit]


def _expand_call_graph(
    graph: ArchitectureGraph,
    seed_ids: List[str],
    hops: int = 2,
    max_neighbors: int = 8,
) -> List[Tuple[SymbolChunk, int]]:
    adj: Dict[str, Set[str]] = {}
    for ce in graph.call_edges:
        adj.setdefault(ce.source, set()).add(ce.target)
        adj.setdefault(ce.target, set()).add(ce.source)

    seed_set = set(seed_ids)
    dist: Dict[str, int] = {}
    q = deque((sid, 0) for sid in seed_ids)
    while q:
        cur, d = q.popleft()
        if d >= hops:
            continue
        for nb in sorted(adj.get(cur, set())):
            if nb in seed_set:
                continue
            if nb not in dist or d + 1 < dist[nb]:
                dist[nb] = d + 1
                q.append((nb, d + 1))

    ordered = sorted(dist.items(), key=lambda x: (x[1], x[0]))[:max_neighbors]
    return [(graph.symbol_map[cid], d) for cid, d in ordered if cid in graph.symbol_map]


def hybrid_query(
    graph: ArchitectureGraph,
    question: str,
    top_k: int = 5,
    graph_hops: int = 2,
) -> Dict[str, Any]:
    """Retrieve grounded code evidence via BM25 + exact symbol match + RRF + 2-hop call graph."""
    q_lower = question.lower()
    if any(hint in q_lower for hint in OVERVIEW_HINTS):
        return {
            "mode": "overview",
            "question": question,
            "summary": graph.summary(),
            "results": [],
        }

    bm25 = BM25Index(graph.symbols)
    bm25_ids = [cid for cid, _ in bm25.rank(question, limit=max(top_k * 2, 10))]

    q_tokens = set(tokenize_code(question))
    exact_ids = [
        s.id for s in graph.symbols
        if s.kind != "module" and len(s.name) >= 3 and (s.name.lower() in q_lower or s.name.lower() in q_tokens)
    ]

    # Reciprocal Rank Fusion across exact symbol lane and BM25 lexical lane
    fused: Dict[str, float] = {}
    for ranking in (exact_ids, bm25_ids):
        for rank, cid in enumerate(ranking):
            fused[cid] = fused.get(cid, 0.0) + 1.0 / (60.0 + rank)

    top_ids = [cid for cid, _ in sorted(fused.items(), key=lambda x: x[1], reverse=True)[:top_k]]
    primary = [graph.symbol_map[cid] for cid in top_ids if cid in graph.symbol_map]
    neighbors = _expand_call_graph(graph, [s.id for s in primary], hops=graph_hops)

    results = [
        {
            "id": s.id,
            "file": s.file,
            "name": s.name,
            "kind": s.kind,
            "lines": f"{s.start}-{s.end}",
            "via": "hybrid bm25+symbol",
            "snippet": s.text[:800],
        }
        for s in primary
    ] + [
        {
            "id": s.id,
            "file": s.file,
            "name": s.name,
            "kind": s.kind,
            "lines": f"{s.start}-{s.end}",
            "via": f"call graph ({dist} hop)",
            "snippet": s.text[:500],
        }
        for s, dist in neighbors
    ]

    return {
        "mode": "specific",
        "question": question,
        "results": results,
    }
