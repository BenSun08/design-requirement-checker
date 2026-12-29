"""Guard the repository's document routes without fetching links or building the pack."""

import re
import subprocess
from functools import cache
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
CANONICAL = {"constitution.md", "spec.md", "plan.md", "tasks.md"}
GROUPS = {"engineering", "history", "plans", "study-pack", "validation"}
ENTRIES = {"README.md", "AGENTS.md", ".github/pull_request_template.md"}


def _git(*args: str) -> set[str]:
    output = subprocess.check_output(["git", *args], cwd=ROOT, encoding="utf-8")
    return set(output.splitlines())


def test_document_placement_and_authority():
    assert {p.name for p in DOCS.glob("*.md")} == CANONICAL
    assert all((DOCS / group).is_dir() for group in GROUPS)
    assert all((ROOT / entry).is_file() for entry in ENTRIES)
    paths = _git("ls-files", "--", "*.md")
    misplaced = {
        path
        for path in paths - ENTRIES
        if path not in {f"docs/{name}" for name in CANONICAL}
        and not any(path.startswith(f"docs/{group}/") for group in GROUPS)
    }
    assert not misplaced, f"Route repository guidance by purpose: {sorted(misplaced)}"
    for entry in ("README.md", "AGENTS.md"):
        text = (ROOT / entry).read_text(encoding="utf-8")
        for name in CANONICAL:
            assert f"](docs/{name})" in text, (entry, name)


def test_private_files_stay_local_and_synthetic_templates_remain_available():
    private = {
        "input/requirements.DOCX",
        "baseline.json",
        "markets/catalog/index.json",
        "validation/manifest.json",
        "validation/corpus-local/case.txt",
        "validation/labels/customer.json",
        "validation/reports/case.md",
        "wheelhouse/local.whl",
        "offline-dev-bundle/metadata.txt",
    }
    public = {
        "validation/manifest.example.json",
        "validation/labels/example.json",
        "validation/reports/.gitkeep",
    }
    assert all((ROOT / path).is_file() for path in public)
    # A forced add bypasses check-ignore. Also guard the actual index.
    assert not _git("ls-files", "--cached", "--ignored", "--exclude-per-directory=.gitignore")
    assert _git("check-ignore", "--no-index", "--", *sorted(private | public)) == private


def _prose(path: Path) -> str:
    # Study pack lessons use generated HTML links and their own renderer.
    text = path.read_text(encoding="utf-8")
    return re.sub(r"^```.*?^```[ \t]*$", "", text, flags=re.MULTILINE | re.DOTALL)


@cache
def _anchors(path: Path) -> set[str]:
    text = _prose(path)
    anchors = set(re.findall(r'<a\s+(?:name|id)="([^"]+)"', text))
    for title in re.findall(r"^#{1,6}\s+(.+)$", text, re.MULTILINE):
        slug = re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
        anchor = slug
        number = 0
        while anchor in anchors:
            number += 1
            anchor = f"{slug}-{number}"
        anchors.add(anchor)
    return anchors


def test_local_markdown_and_readme_html_links_resolve():
    pages = [ROOT / name for name in ENTRIES]
    pages.extend(p for p in DOCS.rglob("*.md") if not p.is_relative_to(DOCS / "study-pack"))
    errors = []
    for page in pages:
        prose = _prose(page)
        links = re.findall(r"\]\(([^)\s]+)\)", prose)
        links.extend(re.findall(r'(?:href|src|srcset)="([^"]+)"', prose))
        for link in links:
            url = urlsplit(link)
            if url.scheme or url.netloc:
                continue
            target = (page.parent / unquote(url.path)).resolve() if url.path else page
            if not target.is_relative_to(ROOT) or not target.exists():
                errors.append(f"{page.relative_to(ROOT)} -> {link} (missing or outside repo)")
            elif url.fragment and target.suffix == ".md":
                if unquote(url.fragment) not in _anchors(target):
                    errors.append(f"{page.relative_to(ROOT)} -> {link} (missing anchor)")
    assert not errors, "\n".join(errors)


def test_work_queue_covers_plan_once_and_dependencies_precede_consumers():
    queue = _prose(DOCS / "tasks.md").split("## Active work\n")[1].split("\n## ")[0]
    plan = _prose(DOCS / "plans/ux-performance.md")
    ids = re.findall(r"^### ((?:PERF|UX)-\d+)$", plan, re.MULTILINE)
    assert ids and len(ids) == len(set(ids))
    seen = set()
    for row in queue.splitlines():
        if "](plans/ux-performance.md#" not in row:
            continue
        _, _, work, requires, state, _ = row.split("|")
        task = re.search(r"\[((?:PERF|UX)-\d+)\]", work)
        assert task and state.strip(), row
        key = task[1]
        assert key not in seen and f"#{key.lower()})" in work
        assert set(re.findall(r"(?:PERF|UX)-\d+", requires)) <= seen, row
        seen.add(key)
    assert seen == set(ids)


def _events(workflow: str) -> set[str]:
    # Repository workflows use a top-level on block with one event per line.
    body = workflow.split("\non:\n", 1)[1]
    section = re.split(r"(?m)^[^\s#]", body, maxsplit=1)[0]
    return {line.split("#", 1)[0].strip() for line in section.splitlines()} - {""}


def test_source_ci_covers_both_targets_and_keeps_builds_manual():
    workflows = ROOT / ".github/workflows"
    source = (workflows / "ci.yml").read_text(encoding="utf-8")
    assert _events(source) == {"push:", "pull_request:"}
    for os in ("macos-latest", "windows-latest"):
        assert f"- {os}" in source
    assert 'python-version: "3.13"' in source
    assert "contents: read" in source
    assert "git diff --check" in source
    assert "fetch-depth: 0" in source
    assert "run: python -m pytest -q\n" in source
    for name in ("build-windows", "build-offline-dev-bundle", "build-repository-study-pack"):
        build = (workflows / f"{name}.yml").read_text(encoding="utf-8")
        assert _events(build) == {"workflow_dispatch:"}
