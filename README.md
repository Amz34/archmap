<div align="center">

<p align="center">
  <img src="assets/icon.svg" width="128" height="128" alt="archmap icon: AST architecture visualizer on ruby squircle tile">
</p>

# 🗺️ archmap

**Zero-Dependency Codebase Architecture Visualizer & AST Graph Generator for AI Agents**

[![Python: 3.10+](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://docker.com)
[![Mermaid](https://img.shields.io/badge/Mermaid-FF3670?style=for-the-badge&logo=mermaid&logoColor=white)](https://mermaid.js.org)
[![Oracle Cloud](https://img.shields.io/badge/Oracle_Cloud-F80000?style=for-the-badge&logo=oracle&logoColor=white)](https://cloud.oracle.com)
[![Cloudflare Pages](https://img.shields.io/badge/Cloudflare_Pages-F38020?style=for-the-badge&logo=cloudflarepages&logoColor=white)](https://pages.cloudflare.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-brightgreen?style=for-the-badge)](LICENSE)

<br>

**[⚡ Quick Start](#quickstart)** · **[🔍 Why archmap?](#why-archmap)** · **[🏗️ Features](#features)** · **[📊 CLI Usage](#cli-usage)**

</div>

---
Lightweight codebase architecture visualizer and diagram generator with zero external dependencies.

![Architecture Overview](assets/archmap-overview.jpg)

## Why archmap?

Understanding the structure and component relationships of a software project usually requires complex tooling, heavy node dependencies, or paid SaaS diagrams. `archmap` delivers an immediate, dependency-free architecture diagram generator built exclusively with the Python standard library.

It parses module hierarchies, scans dependency imports via AST analysis, categorizes architectural layers, detects cyclic coupling, and exports standalone visual artifacts: interactive HTML dashboards, clean SVG vector diagrams, or Mermaid flowchart specifications.

## Features

- **Zero External Dependencies**: Runs entirely on Python 3.10+ standard library (`ast`, `argparse`, `json`, `html`, `math`, `re`).
- **AST Symbol & Call Graph**: Extracts classes, functions, line ranges, and directed `calls` relationships alongside module import edges.
- **2-Hop Impact Analysis & Clusters**: Trace upstream callers and downstream callees (`impact`), detect connected module clusters, and flag circular dependencies.
- **Hybrid BM25 + Call-Graph Search**: Built-in Okapi BM25 + exact symbol matching fused with Reciprocal Rank Fusion and 2-hop call-graph expansion (`query`).
- **Ephemeral GitHub URL Scanning**: Pass a local directory or `https://github.com/owner/repo` / `gh:owner/repo` for shallow temp-clone analysis with automatic cleanup.
- **Multiple Output Formats**:
  - **Interactive HTML**: Self-contained single-page dashboard with zoom/pan, search filtering, and module inspector panel.
  - **Standalone SVG**: Scalable vector diagram with color-coded architectural layers and routing arrows.
  - **Mermaid Flowchart**: Markdown-compatible diagram syntax ready for GitHub documentation.
  - **Structured JSON**: Machine-readable module, symbol, and call-graph schema with coupling statistics.
- **Automated Layer Classification**: Automatically categorizes files into presentation (`CLI / UI`), business logic (`Service / Logic`), data models (`Data / Model`), core components (`Core / App`), shared utilities (`Utils / Shared`), and testing (`Test`).
- **Architectural Health Analysis**: Identifies circular dependency cycles and surfaces hotspot modules with high incoming or outgoing couplings.

## Quickstart

### Installation

Clone the repository and run directly:

```bash
git clone https://github.com/Amz34/archmap.git
cd archmap
```

No external `pip` dependencies are required.

### Generate an Interactive HTML Diagram

Scan any project directory to produce a standalone HTML report:

```bash
python3 -m archmap scan /path/to/project -f html -o archmap.html
```

Open `archmap.html` in any web browser to view the interactive map, inspect module details, and search across components.

### Generate Standalone SVG or Mermaid

```bash
# Standalone scalable SVG vector graphic
python3 -m archmap scan /path/to/project -f svg -o architecture.svg

# Mermaid flowchart to stdout (ideal for embedding in README files)
python3 -m archmap scan /path/to/project -f mermaid
```

### Inspect Architecture Metrics

Print module counts, layer breakdown, hotspot couplings, and circular dependency checks directly in your terminal:

```bash
python3 -m archmap summary /path/to/project
```

Example terminal output:

```text
=== Architecture Summary: /path/to/project ===
Total Modules : 18
Dependencies  : 24
Total LOC     : 2450
Cycles Count  : 0

Layer Distribution:
  • CLI / UI           : 2 modules
  • Service / Logic    : 6 modules
  • Core / App         : 4 modules
  • Data / Model       : 3 modules
  • Utils / Shared     : 3 modules

Dependency Graph : Clean (No circular dependencies detected)

Top Architectural Hotspots (by incoming/outgoing couplings):
  • app.core.config          : 8 dependents | 0 dependencies
  • app.services.engine      : 4 dependents | 3 dependencies
  • app.models.entities      : 5 dependents | 0 dependencies
```

### Query Code & Trace Call-Graph Impact

```bash
# Hybrid BM25 + exact symbol + 2-hop call-graph search (local or GitHub URL)
python3 -m archmap query /path/to/project "how does service call model"
python3 -m archmap query https://github.com/psf/requests "Session request" --json

# 2-hop upstream callers and downstream callees for any function/class
python3 -m archmap impact /path/to/project run_service --hops 2
```

## How It Works

1. **AST Traversal**: `archmap` walks target directories (or shallow-clones a GitHub URL ephemerally), skipping build artifacts and virtual environments, and parses Python files into Abstract Syntax Trees.
2. **Dependency & Call Graph**: It resolves `import` / `from ... import` edges between modules and extracts class/function line ranges plus `ast.Call` edges (`calls`).
3. **Hybrid Retrieval & Impact**: `query` fuses exact symbol matches and pure-Python BM25 rankings via Reciprocal Rank Fusion, then expands 2 hops across the call graph; `impact` runs bounded BFS over callers and callees.
4. **Analysis**: In-degrees, out-degrees, connected module clusters, and DFS cycles are calculated to detect architectural coupling.
5. **Rendering**: The graph is formatted into responsive vector SVG, Mermaid definitions, JSON, or a single-file zero-dependency HTML interface.

## Limitations

- **Language Scope**: Full AST-based import analysis is specialized for Python codebases. Basic file hierarchy and regex import scanning are supported for JavaScript and TypeScript.
- **Dynamic Imports**: Imports evaluated at runtime via `importlib.import_module` or `__import__` with dynamic strings cannot be discovered statically.
- **Graph Layout**: The standalone SVG renderer uses hierarchical layer positioning optimized for standard layered architectures up to ~150 modules. Larger codebases are best analyzed using the interactive HTML search or JSON export.

## Testing

Run the comprehensive unit test suite:

```bash
make test
```

## License

MIT License. Copyright (c) 2026 Amz34.

---

Part of [my always-on agent stack](https://github.com/Amz34) · [Awesome Agent Infrastructure](https://github.com/Amz34/awesome-agent-infrastructure) (135 live-checked building blocks).
