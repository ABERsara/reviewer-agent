"""Tests for the project-context feature: recursive rule-doc discovery, the RAG query,
the repo map, related-code import resolution, diversified retrieval, and the
``related_code`` node (SPEC §4–§7). All offline, CI-safe (no network, no LLM, no key).

One test exercises the user's real ``practicum-web`` repo; it is skipped automatically
when that path is not present (so CI stays green), but runs locally as the acceptance
check from the PR brief.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from agent import config, nodes, tools

# The user's practicum repo (read-only acceptance check). Skipped if absent.
PRACTICUM_FORUM = Path(
    r"C:\Users\User\Desktop\פרקטיקום סניף\practicum-web"
    r"\backend\app\api\v1\endpoints\forum.py"
)


# ── find_rule_docs: recursive collection + exclusions ─────────────────
def _make_repo(tmp_path: Path) -> Path:
    """Build a small repo: root docs, docs/ tree, a subdir README, and excluded dirs."""
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    (root / "README.md").write_text("# Root\n", encoding="utf-8")
    (root / "CHECKLIST.md").write_text("# Checklist\n", encoding="utf-8")
    (root / "NOTES.txt").write_text("notes\n", encoding="utf-8")
    (root / "setup.py").write_text("x = 1\n", encoding="utf-8")  # .py, not a rule doc

    docs = root / "docs"
    (docs / "sub").mkdir(parents=True)
    (docs / "SPEC.md").write_text("# Spec\n", encoding="utf-8")
    (docs / "sub" / "DESIGN.md").write_text("# Design\n", encoding="utf-8")
    (docs / "sub" / "data.txt").write_text("data\n", encoding="utf-8")

    pkg = root / "src" / "pkg"
    pkg.mkdir(parents=True)
    (pkg / "README.md").write_text("# Pkg readme\n", encoding="utf-8")
    (pkg / "mod.py").write_text("x = 1\n", encoding="utf-8")

    # Excluded directories must be skipped entirely.
    for junk in ("node_modules", ".venv", "build", "__pycache__"):
        d = root / junk
        d.mkdir()
        (d / "README.md").write_text("# should be ignored\n", encoding="utf-8")
    return root


def test_find_rule_docs_collects_recursively(tmp_path):
    root = _make_repo(tmp_path)
    docs = tools.find_rule_docs(str(root / "src" / "pkg" / "mod.py"))
    names = {Path(d).name for d in docs}
    # root-level .md/.txt + docs/ recursive + subdir README
    assert {"README.md", "CHECKLIST.md", "NOTES.txt", "SPEC.md", "DESIGN.md"} <= names
    assert "data.txt" in names  # .txt under docs/ counts too
    # setup.py is code, never a rule doc.
    assert "setup.py" not in names


def test_find_rule_docs_excludes_junk_dirs(tmp_path):
    root = _make_repo(tmp_path)
    docs = tools.find_rule_docs(str(root / "README.md"))
    for d in docs:
        parts = Path(d).parts
        for junk in ("node_modules", ".venv", "build", "__pycache__"):
            assert junk not in parts


def test_find_rule_docs_finds_subdir_readme(tmp_path):
    root = _make_repo(tmp_path)
    docs = tools.find_rule_docs(str(root / "README.md"))
    pkg_readme = str((root / "src" / "pkg" / "README.md").resolve())
    assert pkg_readme in docs


def test_find_rule_docs_respects_cap(tmp_path):
    root = _make_repo(tmp_path)
    docs = tools.find_rule_docs(str(root / "README.md"), max_files=2)
    assert len(docs) == 2


# ── extract_symbols + build_rag_query ─────────────────────────────────
def test_extract_symbols(tmp_path):
    f = tmp_path / "svc.py"
    f.write_text(
        "import os\n"
        "from app.schemas.forum import ForumPost\n"
        "class ForumService:\n"
        "    def create_post(self):\n"
        "        pass\n"
        "    async def list_posts(self):\n"
        "        pass\n",
        encoding="utf-8",
    )
    sym = tools.extract_symbols([str(f)])
    assert "os" in sym["imports"]
    assert "forum" in sym["imports"]  # last part of app.schemas.forum
    assert "ForumService" in sym["classes"]
    assert {"create_post", "list_posts"} <= set(sym["functions"])


def test_build_rag_query_includes_task_and_symbols(tmp_path):
    f = tmp_path / "svc.py"
    f.write_text("class Foo:\n    def bar(self):\n        pass\n", encoding="utf-8")
    query = tools.build_rag_query("check the service layer", [str(f)])
    assert "check the service layer" in query
    assert "Foo" in query
    assert "bar" in query


def test_build_rag_query_without_task(tmp_path):
    f = tmp_path / "svc.py"
    f.write_text("class Foo:\n    pass\n", encoding="utf-8")
    query = tools.build_rag_query("", [str(f)])
    assert query == "Foo"


# ── list_repo_py_files (repo map) ─────────────────────────────────────
def test_list_repo_py_files_excludes_and_sorts(tmp_path):
    root = _make_repo(tmp_path)
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    repo = tools.list_repo_py_files(str(root / "a.py"))
    assert all(p.endswith(".py") for p in repo)
    assert repo == sorted(repo)
    for p in repo:
        assert "node_modules" not in Path(p).parts
        assert "__pycache__" not in Path(p).parts
    # setup.py, src/pkg/mod.py and a.py are real .py files in the repo.
    bases = {Path(p).name for p in repo}
    assert {"setup.py", "mod.py", "a.py"} <= bases


def test_list_repo_py_files_respects_cap(tmp_path):
    root = _make_repo(tmp_path)
    for i in range(5):
        (root / f"f{i}.py").write_text("x = 1\n", encoding="utf-8")
    repo = tools.list_repo_py_files(str(root / "f0.py"), max_files=3)
    assert len(repo) == 3


# ── collect_related_code: import resolution ───────────────────────────
def _src_layout_repo(tmp_path: Path) -> tuple[Path, Path]:
    """A backend/src-layout repo: the reviewed file imports ``app.*`` modules that live
    under ``backend/app`` — so resolution must match by path suffix, not from the root."""
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    app = root / "backend" / "app"
    (app / "schemas").mkdir(parents=True)
    (app / "services").mkdir(parents=True)
    (app / "models").mkdir(parents=True)
    (app / "schemas" / "forum.py").write_text("class ForumPost:\n    pass\n", encoding="utf-8")
    (app / "models" / "user.py").write_text("class User:\n    pass\n", encoding="utf-8")
    # service imports the model (depth-2 target from the reviewed endpoint).
    (app / "services" / "forum_service.py").write_text(
        "from app.models.user import User\n\n\ndef create():\n    return User\n",
        encoding="utf-8",
    )
    endpoint = app / "api" / "forum.py"
    endpoint.parent.mkdir(parents=True)
    endpoint.write_text(
        "from app.schemas.forum import ForumPost\n"
        "from app.services import forum_service\n\n\n"
        "def handler():\n    return ForumPost, forum_service\n",
        encoding="utf-8",
    )
    return root, endpoint


def test_collect_related_code_resolves_absolute_imports(tmp_path):
    root, endpoint = _src_layout_repo(tmp_path)
    repo = tools.list_repo_py_files(str(endpoint))
    related = tools.collect_related_code([str(endpoint)], repo)
    bases = {Path(r["path"]).name for r in related}
    # Direct imports (depth 1): schema + service module.
    assert "forum.py" in bases  # app/schemas/forum.py
    assert "forum_service.py" in bases
    # Transitive import (depth 2): the model the service imports.
    assert "user.py" in bases
    user = next(r for r in related if Path(r["path"]).name == "user.py")
    assert user["depth"] == 2


def test_collect_related_code_excludes_reviewed_file(tmp_path):
    root, endpoint = _src_layout_repo(tmp_path)
    repo = tools.list_repo_py_files(str(endpoint))
    related = tools.collect_related_code([str(endpoint)], repo)
    assert all(tools._norm(r["path"]) != tools._norm(str(endpoint)) for r in related)


def test_collect_related_code_respects_depth(tmp_path):
    root, endpoint = _src_layout_repo(tmp_path)
    repo = tools.list_repo_py_files(str(endpoint))
    related = tools.collect_related_code([str(endpoint)], repo, max_depth=1)
    assert all(r["depth"] == 1 for r in related)
    assert "user.py" not in {Path(r["path"]).name for r in related}  # depth-2 excluded


def test_collect_related_code_resolves_relative_imports(tmp_path):
    root = tmp_path / "repo"
    (root / "pkg").mkdir(parents=True)
    (root / ".git").mkdir()
    (root / "pkg" / "helper.py").write_text("VALUE = 1\n", encoding="utf-8")
    main = root / "pkg" / "main.py"
    main.write_text("from .helper import VALUE\n\n\ndef f():\n    return VALUE\n", encoding="utf-8")
    repo = tools.list_repo_py_files(str(main))
    related = tools.collect_related_code([str(main)], repo)
    assert "helper.py" in {Path(r["path"]).name for r in related}


def test_collect_related_code_per_file_cap(tmp_path):
    root = tmp_path / "repo"
    (root / "pkg").mkdir(parents=True)
    (root / ".git").mkdir()
    (root / "pkg" / "big.py").write_text("x = 1\n" + "# pad\n" * 5000, encoding="utf-8")
    main = root / "pkg" / "main.py"
    main.write_text("from .big import x\n", encoding="utf-8")
    repo = tools.list_repo_py_files(str(main))
    related = tools.collect_related_code([str(main)], repo, max_file_chars=100)
    big = next(r for r in related if Path(r["path"]).name == "big.py")
    assert len(big["content"]) <= 100
    assert big["truncated"] is True


def test_collect_related_code_total_char_budget(tmp_path):
    root = tmp_path / "repo"
    (root / "pkg").mkdir(parents=True)
    (root / ".git").mkdir()
    for i in range(4):
        (root / "pkg" / f"dep{i}.py").write_text("y = 1\n" + "# x\n" * 100, encoding="utf-8")
    main = root / "pkg" / "main.py"
    main.write_text("".join(f"from .dep{i} import y\n" for i in range(4)), encoding="utf-8")
    repo = tools.list_repo_py_files(str(main))
    related = tools.collect_related_code([str(main)], repo, max_chars=250, max_file_chars=1000)
    total = sum(len(r["content"]) for r in related)
    assert total <= 250


# ── retrieve_rules: diversified across docs ───────────────────────────
def test_retrieve_rules_diversifies_across_docs(tmp_path):
    # A verbose doc with many matching chunks vs a short doc with one strong chunk.
    verbose = tmp_path / "README.md"
    verbose.write_text(
        "# A\nservice layer service layer\n"
        "# B\nservice service service\n"
        "# C\nservice logic service\n"
        "# D\nservice routing service\n",
        encoding="utf-8",
    )
    checklist = tmp_path / "CHECKLIST.md"
    checklist.write_text(
        "# Endpoints\nEvery endpoint needs a service and a schema.\n", encoding="utf-8"
    )
    results = tools.retrieve_rules("service endpoint schema", [str(verbose), str(checklist)], k=3)
    docs = {Path(r["doc"]).name for r in results}
    # Without diversification the verbose doc would take all 3 slots; CHECKLIST must appear.
    assert "CHECKLIST.md" in docs


def test_retrieve_rules_single_doc_is_plain_topk(tmp_path):
    doc = tmp_path / "SPEC.md"
    doc.write_text(
        "# Routing\nRoutes live in the router layer.\n\n"
        "# Business logic\nBusiness logic belongs in the service layer, not the router.\n\n"
        "# Styling\nUse black for formatting.\n",
        encoding="utf-8",
    )
    results = tools.retrieve_rules("where should business logic live", [str(doc)], k=3)
    assert results[0]["heading"] == "Business logic"  # best global match still first


# ── related_code node + report section helpers ────────────────────────
def test_related_code_node_writes_state(tmp_path):
    root, endpoint = _src_layout_repo(tmp_path)
    out = nodes.related_code({"target_path": str(endpoint), "files": [str(endpoint)]})
    assert out["repo_map"]
    assert all(p.endswith(".py") for p in out["repo_map"])
    assert out["related_code"]
    assert {"path", "depth", "via", "content", "truncated"} <= set(out["related_code"][0])


def test_format_context_used_lists_docs_and_code():
    rules = [
        {"doc": "/r/docs/SPEC.md", "heading": "4.2 Filtering", "text": "...", "score": 3.0},
        {"doc": "/r/CHECKLIST.md", "heading": "Backend", "text": "...", "score": 2.0},
    ]
    related = [{"path": "/r/app/schemas/forum.py", "depth": 1, "via": "x", "content": ""}]
    section = nodes._format_context_used(rules, related, lang="en")
    assert section.startswith("## Project context used")
    assert "SPEC.md › 4.2 Filtering" in section
    assert "CHECKLIST.md › Backend" in section
    assert "forum.py (depth 1)" in section
    # Default language is Hebrew: the trailer header is localized.
    he = nodes._format_context_used(rules, related)
    assert he.startswith("## הקשר שנקרא")


def test_format_context_used_handles_empty():
    section = nodes._format_context_used([], [], lang="en")
    assert "none found" in section
    assert "none." in section


def test_format_related_code_marks_context():
    related = [{"path": "/r/x.py", "depth": 1, "via": "y", "content": "x = 1\n"}]
    block = nodes._format_related_code(related, ["/r/x.py", "/r/y.py"])
    assert "NOT under review" in block
    assert "Repo map" in block
    assert "CONTEXT FILE (depth 1)" in block


# ── Acceptance check on the real practicum-web repo (skipped if absent) ─
@pytest.mark.skipif(not PRACTICUM_FORUM.exists(), reason="practicum-web not present")
def test_practicum_forum_context_and_rules():
    forum = str(PRACTICUM_FORUM)
    # 1. The service and schema that forum.py imports enter as related code.
    repo = tools.list_repo_py_files(forum)
    related = tools.collect_related_code([forum], repo)
    rel_paths = [r["path"].replace("\\", "/").lower() for r in related]
    assert any(p.endswith("/app/schemas/forum.py") for p in rel_paths), "schema not in context"
    assert any("/app/services/" in p for p in rel_paths), "service not in context"

    # 2. Rules from docs/SPEC.md and CHECKLIST.md are retrieved for a real review task.
    task = (
        "סקור את ה-endpoints של הפורום: סכימות Pydantic (schema) לקלט ולפלט, "
        "הרשאות גישה ו-auth, סינון לפי קבוצה ומגזר, ובדיקות tests"
    )
    docs = tools.find_rule_docs(forum)
    doc_names = {os.path.basename(d) for d in docs}
    assert {"SPEC.md", "CHECKLIST.md"} <= doc_names
    query = tools.build_rag_query(task, [forum])
    rules = tools.retrieve_rules(query, docs, k=config.RAG_TOP_K)
    retrieved = {os.path.basename(r["doc"]) for r in rules}
    assert "SPEC.md" in retrieved, f"SPEC.md not retrieved; got {retrieved}"
    assert "CHECKLIST.md" in retrieved, f"CHECKLIST.md not retrieved; got {retrieved}"
