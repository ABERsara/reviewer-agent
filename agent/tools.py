"""Code-Exec, security scan and project-rules RAG tools (SPEC §6).

Pure functions: no LLM calls, no prints, no network of their own. ``run_tests`` and
``run_code`` do spawn a subprocess to execute the *reviewed* code — that is the whole
point of Code-Exec — but only after the graph's security scan + HITL approval, and
always on a throwaway copy with a timeout. The tools here never reach the network.
"""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from rank_bm25 import BM25Okapi

from agent import config

# ── Security scan: classification tables ──────────────────────────────
# Dotted call names mapped to a finding kind. Bare builtins (eval/exec) have no dot.
_OS_COMMAND_CALLS = {"os.system", "os.popen"}
_EVAL_EXEC_CALLS = {"eval", "exec"}
_FILE_DELETE_CALLS = {"shutil.rmtree", "os.remove", "os.unlink"}
# Root module of a call that reaches the network. ``urllib.request.urlopen`` -> "urllib".
_NETWORK_ROOTS = {
    "urllib",
    "urllib2",
    "requests",
    "socket",
    "http",
    "httplib",
    "httpx",
    "aiohttp",
}
# Substrings that mark a variable name as holding a credential.
_SECRET_NAME_PARTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "APIKEY")
# Provider-specific credential shapes, matched on the raw text line by line.
_SECRET_PATTERNS = [
    re.compile(r"sk-or-[A-Za-z0-9\-_]{6,}"),  # OpenRouter
    re.compile(r"lsv2_[A-Za-z0-9_]{6,}"),  # LangSmith
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),  # GitHub personal token
    re.compile(r"sk-[A-Za-z0-9]{20,}"),  # OpenAI-style
    re.compile(r"AKIA[0-9A-Z]{16}"),  # AWS access key id
]


def _read_text(path: str) -> str:
    """Read a text file as UTF-8, replacing undecodable bytes (never raises on content)."""
    return Path(path).read_text(encoding="utf-8", errors="replace")


def _dotted_name(node: ast.AST) -> str:
    """Return the dotted name of a call target (``os.system``, ``eval``), else ``""``."""
    parts: list[str] = []
    current: ast.AST | None = node
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if isinstance(current, ast.Name):
        parts.append(current.id)
        return ".".join(reversed(parts))
    return ""


def _classify_call(dotted: str) -> str | None:
    """Map a dotted call name to a security-finding kind, or ``None`` if benign."""
    if not dotted:
        return None
    root = dotted.split(".")[0]
    if dotted in _OS_COMMAND_CALLS:
        return "os_command"
    if root == "subprocess":
        return "subprocess"
    if dotted in _EVAL_EXEC_CALLS:
        return "eval_exec"
    if dotted in _FILE_DELETE_CALLS:
        return "file_delete"
    if root in _NETWORK_ROOTS:
        return "network"
    return None


def _is_secret_name(name: str) -> bool:
    """True if a variable name looks like it holds a credential."""
    upper = name.upper()
    return any(part in upper for part in _SECRET_NAME_PARTS)


def _secret_assignment_targets(stmt: ast.AST) -> list[str]:
    """Return credential-looking target names of a string assignment, else empty.

    Covers ``KEY = "..."`` (Assign) and ``KEY: str = "..."`` (AnnAssign).
    """
    if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Constant):
        if isinstance(stmt.value.value, str):
            names = [t.id for t in stmt.targets if isinstance(t, ast.Name)]
            return [n for n in names if _is_secret_name(n)]
    if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.value, ast.Constant):
        if isinstance(stmt.value.value, str) and isinstance(stmt.target, ast.Name):
            if _is_secret_name(stmt.target.id):
                return [stmt.target.id]
    return []


def security_scan(files: list[str]) -> list[dict[str, Any]]:
    """Static AST + regex scan. Returns findings ``{file, line, kind, snippet}``.

    kinds: ``secret``, ``os_command``, ``subprocess``, ``eval_exec``, ``file_delete``,
    ``network``. Never executes the code; a file that fails to parse is still
    regex-scanned for credential shapes.
    """
    findings: list[dict[str, Any]] = []
    seen: set[tuple[str, int, str]] = set()

    def _add(file: str, line: int, kind: str, lines: list[str]) -> None:
        key = (file, line, kind)
        if key in seen:
            return
        seen.add(key)
        snippet = lines[line - 1].strip() if 1 <= line <= len(lines) else ""
        findings.append({"file": file, "line": line, "kind": kind, "snippet": snippet})

    for file in files:
        try:
            source = _read_text(file)
        except OSError:
            continue
        lines = source.splitlines()

        # Regex pass: provider credential shapes, line by line. Works even if the
        # file does not parse as Python.
        for idx, text in enumerate(lines, start=1):
            if any(pattern.search(text) for pattern in _SECRET_PATTERNS):
                _add(file, idx, "secret", lines)

        # AST pass: calls and credential-looking assignments.
        try:
            tree = ast.parse(source, filename=file)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                kind = _classify_call(_dotted_name(node.func))
                if kind is not None:
                    _add(file, node.lineno, kind, lines)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                if _secret_assignment_targets(node):
                    _add(file, node.lineno, "secret", lines)

    findings.sort(key=lambda f: (f["file"], f["line"], f["kind"]))
    return findings


def run_syntax_check(file: str) -> dict[str, Any]:
    """In-process ``compile()`` syntax check (works inside the exe)."""
    source = _read_text(file)
    try:
        compile(source, file, "exec")
    except SyntaxError as exc:
        where = f"{exc.filename}:{exc.lineno}" if exc.lineno else exc.filename
        return {"ok": False, "errors": [f"{where}: {exc.msg}"]}
    return {"ok": True, "errors": []}


class _CollectingReporter:
    """pyflakes reporter that collects messages instead of printing them."""

    def __init__(self) -> None:
        self.warnings: list[str] = []
        self.errors: list[str] = []

    def unexpectedError(self, filename: str, msg: str) -> None:  # noqa: N802 (pyflakes API)
        self.errors.append(f"{filename}: {msg}")

    def syntaxError(  # noqa: N802 (pyflakes API)
        self, filename: str, msg: str, lineno: int, offset: int | None, text: str | None
    ) -> None:
        self.errors.append(f"{filename}:{lineno}: syntax error: {msg}")

    def flake(self, message: Any) -> None:
        self.warnings.append(str(message))


def run_lint(file: str) -> dict[str, Any]:
    """In-process lint via ``pyflakes`` (works inside the exe).

    Returns ``{ok, warnings}``; ``ok`` is True only when pyflakes reports nothing.
    """
    import pyflakes.api  # local import so module import stays side-effect free

    source = _read_text(file)
    reporter = _CollectingReporter()
    pyflakes.api.check(source, file, reporter=reporter)
    warnings = reporter.warnings + reporter.errors
    return {"ok": not warnings, "warnings": warnings}


def _is_store_alias(path: str) -> bool:
    """True for the Windows Store ``python`` alias stub, which cannot actually run code."""
    return "WindowsApps" in path


def _resolve_system_python() -> list[str] | None:
    """Resolve an interpreter command (argv prefix) to run reviewed code with.

    SPEC §6 says ``shutil.which("python")``, but that returns the Windows Store alias
    stub on this setup (it does not run code). So: when NOT frozen use the current
    interpreter (e.g. the venv) first; in a frozen exe ``sys.executable`` is the exe
    itself, so fall back to the ``py -3`` launcher, then ``python``/``python3`` on PATH.
    Windows Store alias paths are skipped throughout. Returns ``None`` if none found.
    """
    if not getattr(sys, "frozen", False) and sys.executable and not _is_store_alias(sys.executable):
        return [sys.executable]
    launcher = shutil.which("py")
    if launcher and not _is_store_alias(launcher):
        return [launcher, "-3"]
    for name in ("python", "python3"):
        found = shutil.which(name)
        if found and not _is_store_alias(found):
            return [found]
    return None


def _copy_target(target_path: str, dest_dir: str) -> str:
    """Copy a file or directory into ``dest_dir`` and return the copied path."""
    src = Path(target_path)
    if src.is_dir():
        copied = Path(dest_dir) / src.name
        shutil.copytree(src, copied)
        return str(copied)
    copied = Path(dest_dir) / src.name
    shutil.copy2(src, copied)
    return str(copied)


def _run_in_subprocess(args: list[str], cwd: str, timeout: int) -> dict[str, Any]:
    """Run ``args`` with a timeout, returning a normalized result dict."""
    try:
        proc = subprocess.run(
            args,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "status": "timeout",
            "stdout": exc.stdout or "",
            "stderr": exc.stderr or "",
            "returncode": None,
        }
    return {
        "status": "ok" if proc.returncode == 0 else "failed",
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "returncode": proc.returncode,
    }


def run_tests(target_path: str, timeout: int) -> dict[str, Any]:
    """Run pytest in a temp copy with the system Python and a timeout.

    ``timeout`` is in seconds; callers pass ``config.EXEC_TIMEOUT_S`` (SPEC §6). If no
    interpreter is found, returns a ``skipped`` result with a clear reason.
    """
    python = _resolve_system_python()
    if python is None:
        return {"status": "skipped", "reason": "No Python interpreter found to run the tests"}
    with tempfile.TemporaryDirectory() as tmp:
        copied = _copy_target(target_path, tmp)
        return _run_in_subprocess([*python, "-m", "pytest", "-q", copied], cwd=tmp, timeout=timeout)


def run_code(target_path: str, timeout: int) -> dict[str, Any]:
    """Run the reviewed module in a temp copy with the system Python and a timeout.

    ``timeout`` is in seconds; callers pass ``config.EXEC_TIMEOUT_S`` (SPEC §6). A
    directory target has no single entry point, so it is skipped with a reason. If no
    interpreter is found, returns a ``skipped`` result with a clear reason.
    """
    python = _resolve_system_python()
    if python is None:
        return {"status": "skipped", "reason": "No Python interpreter found to run the code"}
    if Path(target_path).is_dir():
        return {
            "status": "skipped",
            "reason": "Path is a directory — no single entry module to run",
        }
    with tempfile.TemporaryDirectory() as tmp:
        copied = _copy_target(target_path, tmp)
        return _run_in_subprocess([*python, copied], cwd=tmp, timeout=timeout)


# ── Repo discovery: rule docs, repo map, related code ─────────────────
# Extensions that count as a "rule / documentation" file.
_RULE_DOC_EXTS = (".md", ".txt")


def _find_repo_root(start: Path) -> Path | None:
    """Walk up from ``start`` (inclusive) to the first directory containing ``.git``."""
    for directory in (start, *start.parents):
        if (directory / ".git").exists():
            return directory
    return None


def _repo_root_for(path: str) -> Path:
    """The repo root (``.git``) above ``path``, or the starting directory if none."""
    start = Path(path).resolve()
    start_dir = start if start.is_dir() else start.parent
    return _find_repo_root(start_dir) or start_dir


def _exclude_dirs() -> frozenset[str]:
    """Directory names never descended into (config is the single source of truth)."""
    return config.CONTEXT_EXCLUDE_DIRS


def _walk_files(base: Path, exclude: frozenset[str]):
    """Yield every file under ``base`` (recursive), pruning excluded directory names.

    Directories are walked in sorted order so results are deterministic across runs.
    """
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in exclude)
        for name in sorted(filenames):
            yield Path(dirpath) / name


def find_rule_docs(path: str, max_files: int | None = None) -> list[str]:
    """Collect the project's rule / documentation files near the reviewed code.

    Walks up to the repo root (``.git``) and gathers, in priority order:
    1. every ``.md`` / ``.txt`` file in the repo root (top level),
    2. every ``.md`` / ``.txt`` file under ``docs/`` (recursive),
    3. every ``README.*`` (``.md``/``.txt``) in any subdirectory (recursive).

    Excluded directories (``node_modules``, ``.venv``, ``.git``, ``build`` ...) are
    skipped. Returns absolute paths (de-duplicated), capped at ``max_files``
    (``config.RULE_DOCS_MAX_FILES`` by default). Empty if nothing is found.
    """
    cap = config.RULE_DOCS_MAX_FILES if max_files is None else max_files
    root = _repo_root_for(path)
    exclude = _exclude_dirs()

    found: list[str] = []
    seen: set[str] = set()

    def _add(candidate: Path) -> None:
        if candidate.is_file():
            resolved = str(candidate.resolve())
            if resolved not in seen:
                seen.add(resolved)
                found.append(resolved)

    # 1. Root-level docs (top level only).
    for entry in sorted(p for p in root.iterdir() if p.is_file()):
        if entry.suffix.lower() in _RULE_DOC_EXTS:
            _add(entry)

    # 2. docs/ recursively.
    docs_dir = root / "docs"
    if docs_dir.is_dir():
        for file in _walk_files(docs_dir, exclude):
            if file.suffix.lower() in _RULE_DOC_EXTS:
                _add(file)

    # 3. README.* anywhere in the tree (subdirectory readmes).
    for file in _walk_files(root, exclude):
        if file.stem.lower() == "readme" and file.suffix.lower() in _RULE_DOC_EXTS:
            _add(file)

    return found[:cap] if cap >= 0 else found


def list_repo_py_files(path: str, max_files: int | None = None) -> list[str]:
    """Return a repo map: absolute paths of every ``.py`` file in the repo (paths only).

    Walks the repo root (``.git`` above ``path``), pruning excluded directories, and
    returns up to ``max_files`` paths (``config.REPO_MAP_MAX_FILES`` by default),
    sorted. No file contents are read.
    """
    cap = config.REPO_MAP_MAX_FILES if max_files is None else max_files
    root = _repo_root_for(path)
    exclude = _exclude_dirs()
    files = [str(f.resolve()) for f in _walk_files(root, exclude) if f.suffix == ".py"]
    files = sorted(set(files))
    return files[:cap] if cap >= 0 else files


# ── Symbols (for the RAG query) and import resolution (related code) ───


def extract_symbols(files: list[str]) -> dict[str, list[str]]:
    """Extract import, class and function names from the reviewed files (via AST).

    Used to enrich the RAG query so retrieval is about *this* code, not just the task.
    Returns ``{"imports": [...], "classes": [...], "functions": [...]}`` (de-duplicated,
    order preserved). Unreadable / unparseable files are skipped.
    """
    imports: list[str] = []
    classes: list[str] = []
    functions: list[str] = []

    for file in files:
        try:
            tree = ast.parse(_read_text(file), filename=file)
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                classes.append(node.name)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.append(node.name)
            elif isinstance(node, ast.Import):
                imports.extend(alias.name.split(".")[-1] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.append(node.module.split(".")[-1])

    def _dedupe(items: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for item in items:
            if item and item not in seen:
                seen.add(item)
                out.append(item)
        return out

    return {
        "imports": _dedupe(imports),
        "classes": _dedupe(classes),
        "functions": _dedupe(functions),
    }


def build_rag_query(task: str, files: list[str]) -> str:
    """Build the project-rules RAG query from the task plus the code's own symbols.

    Query = task + imported module names + class names + function names. This makes
    retrieval about the reviewed code (its layers, models, services), not only the task.
    """
    symbols = extract_symbols(files)
    parts = [task.strip()] if task and task.strip() else []
    parts += symbols["imports"] + symbols["classes"] + symbols["functions"]
    return " ".join(p for p in parts if p).strip()


def _norm(path: str) -> str:
    """Normalise a path for comparison: absolute, forward slashes, lower drive."""
    resolved = os.path.normcase(os.path.abspath(path))
    return resolved.replace("\\", "/")


def _import_targets(tree: ast.AST) -> list[tuple[int, str]]:
    """Collect ``(level, dotted)`` import targets from a parsed module.

    ``level`` is 0 for an absolute import and >0 for a relative one. For
    ``from pkg import name`` we also emit ``pkg.name`` so a submodule imported by name
    (e.g. ``from app.services import forum_service``) can be resolved to its file.
    """
    targets: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            targets.extend((0, alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            level = node.level or 0
            module = node.module or ""
            if module:
                targets.append((level, module))
            for alias in node.names:
                if alias.name and alias.name != "*":
                    combined = f"{module}.{alias.name}" if module else alias.name
                    targets.append((level, combined))
    return targets


def _match_absolute(dotted: str, repo_norm: dict[str, str]) -> list[str]:
    """Resolve an absolute dotted module to repo files by suffix-matching the repo map.

    Handles src-/backend-layout repos (``app.schemas.forum`` lives at
    ``<repo>/backend/app/schemas/forum.py``) by matching the path *suffix*.
    """
    if not dotted:
        return []
    frag = "/".join(dotted.split("."))
    mod, pkg = f"{frag}.py", f"{frag}/__init__.py"
    out: list[str] = []
    for norm, original in repo_norm.items():
        if norm.endswith("/" + mod) or norm == mod or norm.endswith("/" + pkg) or norm == pkg:
            out.append(original)
    return out


def _match_relative(file: str, level: int, dotted: str) -> list[str]:
    """Resolve a relative import (``from . import x``) against the file's directory."""
    base = Path(file).resolve().parent
    for _ in range(max(0, level - 1)):
        base = base.parent
    if dotted:
        base = base.joinpath(*dotted.split("."))
    candidates = [base.with_suffix(".py"), base / "__init__.py"]
    return [str(c) for c in candidates if c.is_file()]


def _resolve_imports_to_files(file: str, repo_norm: dict[str, str]) -> list[str]:
    """Return the local repo files that ``file`` imports (absolute + relative)."""
    try:
        tree = ast.parse(_read_text(file), filename=file)
    except (OSError, SyntaxError):
        return []
    resolved: list[str] = []
    seen: set[str] = set()
    for level, dotted in _import_targets(tree):
        if level:
            matches = _match_relative(file, level, dotted)
        else:
            matches = _match_absolute(dotted, repo_norm)
        for match in matches:
            key = _norm(match)
            if key not in seen:
                seen.add(key)
                resolved.append(match)
    return resolved


def collect_related_code(
    files: list[str],
    repo_map: list[str],
    max_files: int | None = None,
    max_chars: int | None = None,
    max_depth: int | None = None,
    max_file_chars: int | None = None,
) -> list[dict[str, Any]]:
    """Follow the reviewed files' local imports up to ``max_depth`` and read them.

    Breadth-first from the reviewed files (depth 0): their imports become depth 1, those
    files' imports become depth 2, and so on. Only files already in ``repo_map`` (or
    reachable relative imports) are followed, so nothing outside the repo is read. The
    reviewed files themselves are never included (they are under review, not context).

    Three budgets keep context bounded (``config.RELATED_CODE_*`` by default):
    ``max_file_chars`` caps each file so one huge module cannot crowd the others out,
    ``max_chars`` caps the total, and ``max_files`` caps the count. ``truncated`` marks a
    file that was cut to fit. Returns ``[{path, depth, via, content, truncated}]``.
    """
    file_cap = config.RELATED_CODE_MAX_FILES if max_files is None else max_files
    char_cap = config.RELATED_CODE_MAX_CHARS if max_chars is None else max_chars
    depth_cap = config.RELATED_CODE_MAX_DEPTH if max_depth is None else max_depth
    per_file = config.RELATED_CODE_MAX_FILE_CHARS if max_file_chars is None else max_file_chars

    repo_norm = {_norm(p): p for p in repo_map}
    seen: set[str] = {_norm(f) for f in files}
    results: list[dict[str, Any]] = []
    total_chars = 0
    current = list(files)

    for depth in range(1, depth_cap + 1):
        next_level: list[str] = []
        for src in current:
            for target in _resolve_imports_to_files(src, repo_norm):
                key = _norm(target)
                if key in seen:
                    continue
                seen.add(key)
                try:
                    content = _read_text(target)
                except OSError:
                    continue
                # Per-file cap first, then the shared total budget.
                truncated = len(content) > per_file
                if truncated:
                    content = content[:per_file]
                if total_chars + len(content) > char_cap:
                    content = content[: max(0, char_cap - total_chars)]
                    truncated = True
                results.append(
                    {
                        "path": target,
                        "depth": depth,
                        "via": src,
                        "content": content,
                        "truncated": truncated,
                    }
                )
                total_chars += len(content)
                next_level.append(target)
                if len(results) >= file_cap or total_chars >= char_cap:
                    return results
        current = next_level
        if not current:
            break
    return results


_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
# Unicode word tokenizer: keeps Hebrew (and other non-ASCII) tokens so the BM25
# index works on Hebrew rule docs, not only ASCII. ``\w`` is Unicode-aware on Py3.
_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


def _chunk_by_headings(doc: str, text: str) -> list[dict[str, str]]:
    """Split Markdown ``text`` into chunks at each heading line.

    Each chunk keeps the heading that opened it plus the lines until the next heading.
    Content before the first heading becomes a chunk with an empty heading.
    """
    chunks: list[dict[str, str]] = []
    heading = ""
    buffer: list[str] = []

    def _flush() -> None:
        body = "\n".join(buffer).strip()
        if heading or body:
            chunks.append({"doc": doc, "heading": heading, "text": body})

    for line in text.splitlines():
        match = _HEADING_RE.match(line)
        if match:
            _flush()
            heading = match.group(2).strip()
            buffer = [line]
        else:
            buffer.append(line)
    _flush()
    return chunks


def _tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokenizer for BM25."""
    return [t.lower() for t in _TOKEN_RE.findall(text)]


def retrieve_rules(query: str, docs: list[str], k: int = 5) -> list[dict[str, Any]]:
    """BM25 (``rank_bm25``) over heading-based chunks of the rule docs, diversified by doc.

    Returns up to ``k`` items ``{doc, heading, text, score}``. Selection is in two passes
    so no single verbose doc can monopolise the results and crowd the spec / checklist out
    of a review:

    1. **Coverage** — each rule doc that has a positive-scoring chunk contributes its best
       chunk (docs ordered by that best score), so every relevant rule doc is represented.
    2. **Fill** — any remaining slots are taken by global BM25 rank.

    The final list is sorted by score (desc). For a single doc this is identical to a plain
    top-k ranking.
    """
    if k <= 0 or not docs:
        return []

    chunks: list[dict[str, str]] = []
    for doc in docs:
        try:
            content = _read_text(doc)
        except OSError:
            continue
        chunks.extend(_chunk_by_headings(doc, content))

    if not chunks:
        return []

    corpus = [_tokenize(f"{c['heading']} {c['text']}") for c in chunks]
    bm25 = BM25Okapi(corpus)
    scores = bm25.get_scores(_tokenize(query))

    # Stable global ranking (best score first; ties keep corpus order).
    ranked = sorted(enumerate(scores), key=lambda pair: (-pair[1], pair[0]))

    selected: list[int] = []
    chosen: set[int] = set()

    # Pass 1 — coverage: the best positive-scoring chunk of each doc, docs by best score.
    best_per_doc: dict[str, tuple[int, float]] = {}
    for idx, score in ranked:
        if score <= 0:
            continue
        doc = chunks[idx]["doc"]
        if doc not in best_per_doc:
            best_per_doc[doc] = (idx, float(score))
    for idx, _score in sorted(best_per_doc.values(), key=lambda pair: -pair[1])[:k]:
        if idx not in chosen:
            chosen.add(idx)
            selected.append(idx)

    # Pass 2 — fill the remaining slots by global rank.
    for idx, _score in ranked:
        if len(selected) >= k:
            break
        if idx not in chosen:
            chosen.add(idx)
            selected.append(idx)

    selected.sort(key=lambda idx: (-float(scores[idx]), idx))
    return [
        {
            "doc": chunks[idx]["doc"],
            "heading": chunks[idx]["heading"],
            "text": chunks[idx]["text"],
            "score": float(scores[idx]),
        }
        for idx in selected[:k]
    ]
