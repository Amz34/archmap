import argparse
import json
import sys
import os
from archmap import __version__
from archmap.scanner import scan_directory
from archmap.search import hybrid_query
from archmap.renderers import render_html, render_svg, render_mermaid


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="archmap",
        description="Lightweight codebase architecture visualizer, call-graph analyzer, and hybrid code search."
    )
    parser.add_argument("--version", action="version", version=f"archmap {__version__}")

    subparsers = parser.add_subparsers(dest="command", help="Sub-commands")

    # scan command
    scan_parser = subparsers.add_parser("scan", help="Scan a directory or GitHub repo URL and generate diagram")
    scan_parser.add_argument("path", nargs="?", default=".", help="Local directory or GitHub URL / gh:owner/repo (default: .)")
    scan_parser.add_argument(
        "-f", "--format",
        choices=["html", "svg", "mermaid", "json"],
        default="html",
        help="Output diagram format (default: html)"
    )
    scan_parser.add_argument("-o", "--output", help="Output file path (default: stdout for mermaid/json, archmap.html/svg for html/svg)")
    scan_parser.add_argument("--title", default="Codebase Architecture", help="Diagram title")

    # summary command
    sum_parser = subparsers.add_parser("summary", help="Print tabular architectural complexity summary")
    sum_parser.add_argument("path", nargs="?", default=".", help="Local directory or GitHub URL / gh:owner/repo (default: .)")

    # query command
    q_parser = subparsers.add_parser("query", help="Hybrid BM25 + symbol + 2-hop call-graph search over a codebase")
    q_parser.add_argument("path", help="Local directory or GitHub URL / gh:owner/repo")
    q_parser.add_argument("question", help="Question or symbol search terms")
    q_parser.add_argument("--top-k", type=int, default=5, help="Top hybrid matches before graph expansion")
    q_parser.add_argument("--hops", type=int, default=2, help="Call-graph expansion hops (default: 2)")
    q_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    # impact command
    imp_parser = subparsers.add_parser("impact", help="Trace N-hop callers and callees for a function or class")
    imp_parser.add_argument("path", help="Local directory or GitHub URL / gh:owner/repo")
    imp_parser.add_argument("symbol", help="Function or class name to trace")
    imp_parser.add_argument("--hops", type=int, default=2, help="Traversal depth in hops (default: 2)")
    imp_parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    return parser


def print_summary(summary: dict, path: str):
    label = path if path.startswith(("http://", "https://", "gh:")) else os.path.abspath(path)
    print(f"\n=== Architecture Summary: {label} ===")
    print(f"Total Modules : {summary['total_nodes']}")
    print(f"Dependencies  : {summary['total_edges']}")
    print(f"AST Symbols   : {summary.get('total_symbols', 0)}")
    print(f"Call Edges    : {summary.get('total_calls', 0)}")
    print(f"Total LOC     : {summary['total_loc']}")
    print(f"Cycles Count  : {summary['cycles_count']}")

    print("\nLayer Distribution:")
    for layer, count in summary['layer_distribution'].items():
        print(f"  • {layer:<18} : {count} modules")

    if summary['cycles']:
        print("\nDetected Dependency Cycles:")
        for cycle in summary['cycles']:
            print(f"  [!] {' -> '.join(cycle)}")
    else:
        print("\nDependency Graph : Clean (No circular dependencies detected)")

    if summary.get('communities'):
        print("\nConnected Clusters:")
        for idx, grp in enumerate(summary['communities'][:5], 1):
            print(f"  {idx}. ({grp['size']} modules): {', '.join(grp['modules'][:6])}")

    if summary['hotspots']:
        print("\nTop Architectural Hotspots (by incoming/outgoing couplings):")
        for h in summary['hotspots']:
            print(f"  • {h['id']:<24} : {h['dependents']} dependents | {h['dependencies']} dependencies")
    print()


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        return 0

    if args.command == "summary":
        graph = scan_directory(args.path)
        print_summary(graph.summary(), args.path)
        return 0

    if args.command == "query":
        graph = scan_directory(args.path)
        res = hybrid_query(graph, args.question, top_k=args.top_k, graph_hops=args.hops)
        if args.as_json:
            print(json.dumps(res, indent=2))
            return 0
        if res["mode"] == "overview":
            print_summary(res["summary"], args.path)
            return 0
        print(f"\n=== Query Results: {args.question} ===")
        if not res["results"]:
            print("No matching symbols or code blocks found.")
            return 0
        for item in res["results"]:
            print(f"- [{item['file']}:{item['lines']}] {item['name']} ({item['kind']}) — {item['via']}")
        print()
        return 0

    if args.command == "impact":
        graph = scan_directory(args.path)
        res = graph.symbol_impact(args.symbol, hops=args.hops)
        if args.as_json:
            print(json.dumps(res, indent=2))
            return 0
        print(f"\n=== {args.hops}-Hop Impact for '{args.symbol}' ===")
        if not res["matched"]:
            print("Symbol not found.")
            return 0
        for m in res["matched"]:
            print(f"Target : {m['file']}:{m['lines']} ({m['kind']})")
        print(f"Callers ({len(res['callers'])}):")
        for c in res["callers"]:
            print(f"  <- [hop {c['hop']}] {c['file']}:{c['lines']} {c['name']}")
        print(f"Callees ({len(res['callees'])}):")
        for c in res["callees"]:
            print(f"  -> [hop {c['hop']}] {c['file']}:{c['lines']} {c['name']}")
        print()
        return 0

    if args.command == "scan":
        graph = scan_directory(args.path)
        fmt = args.format.lower()
        title = args.title

        if fmt == "html":
            rendered = render_html(graph, title=title)
            default_out = "archmap.html"
        elif fmt == "svg":
            rendered = render_svg(graph)
            default_out = "archmap.svg"
        elif fmt == "mermaid":
            rendered = render_mermaid(graph, title=title)
            default_out = None
        elif fmt == "json":
            rendered = graph.to_json()
            default_out = None
        else:
            sys.stderr.write(f"Unknown format: {fmt}\n")
            return 1

        out_path = args.output or default_out
        if out_path:
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(rendered)
            print(f"Generated {fmt.upper()} diagram at: {os.path.abspath(out_path)}")
        else:
            print(rendered)

        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
