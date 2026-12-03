"""archmap - Lightweight codebase architecture visualizer and code-intelligence CLI.

Zero-dependency tool to extract module dependency graphs, function call graphs,
2-hop impact paths, hybrid BM25 symbol search, and standalone HTML/SVG/Mermaid diagrams.
"""

__version__ = "1.1.0"
__author__ = "Amz34"

from archmap.graph import ArchitectureGraph, CallEdge, Edge, Node, SymbolChunk
from archmap.scanner import open_target, scan_directory
from archmap.search import hybrid_query

__all__ = [
    "ArchitectureGraph",
    "CallEdge",
    "Edge",
    "Node",
    "SymbolChunk",
    "hybrid_query",
    "open_target",
    "scan_directory",
    "__version__",
]
