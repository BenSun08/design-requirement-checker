"""Offline pack contracts: reject broken/active resources and preserve provenance."""

import re
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts.study_pack.analysis import inspect_sources
from scripts.study_pack.site import listing_path, source_link, source_listings, write_archive
from scripts.study_pack.validate import SECTIONS, validate_pack


def mini_pack(tmp_path: Path) -> Path:
    pack = tmp_path / "repository-study-pack"
    pack.mkdir()
    (pack / "index.html").write_text(
        '<html><a href="guide.html#ok">Read</a><img src="graph.svg"></html>', encoding="utf-8"
    )
    (pack / "guide.html").write_text('<h1 id="ok">Guide</h1>', encoding="utf-8")
    (pack / "graph.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><text>Local</text></svg>', encoding="utf-8"
    )
    return pack


def test_offline_links_and_svg_namespace_are_allowed(tmp_path):
    validate_pack(mini_pack(tmp_path), required={"index.html", "graph.svg"})


@pytest.mark.parametrize(
    "markup",
    [
        '<img src="https://example.com/a.svg">',
        '<link rel="stylesheet" href="//cdn.example.com/a.css">',
        '<script>fetch("data.json")</script>',
        '<iframe src="guide.html"></iframe>',
        '<a href="http://localhost:8000">server</a>',
        '<a href="guide.html#missing">broken anchor</a>',
        '<img src="missing.svg">',
        '<a href="../outside.html">escape</a>',
        '<base href="https://example.com/">',
        '<img srcset="https://example.com/a.png 2x">',
        '<p onclick="alert(1)">active</p>',
        '<meta http-equiv="refresh" content="0;url=https://example.com">',
    ],
)
def test_rejects_runtime_dependencies_and_broken_links(tmp_path, markup):
    pack = mini_pack(tmp_path)
    (pack / "index.html").write_text(markup, encoding="utf-8")
    with pytest.raises(ValueError):
        validate_pack(pack, required={"index.html"})


@pytest.mark.parametrize(
    "css",
    ['@import "https://example.com/x.css";', "a{background:url(//cdn.test/x)}"],
)
def test_rejects_remote_css(tmp_path, css):
    pack = mini_pack(tmp_path)
    (pack / "styles.css").write_text(css, encoding="utf-8")
    with pytest.raises(ValueError):
        validate_pack(pack, required={"index.html"})


def test_rejects_external_svg_resource(tmp_path):
    pack = mini_pack(tmp_path)
    (pack / "graph.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><image href="https://example.com/x"/></svg>',
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        validate_pack(pack, required={"index.html"})


def test_rejects_missing_required_page(tmp_path):
    with pytest.raises(ValueError, match="required"):
        validate_pack(mini_pack(tmp_path), required={"absent.html"})


@pytest.mark.parametrize("hidden", ["sources/.workflow.html", ".hidden/page.html"])
def test_validator_rejects_paths_omitted_by_artifact_upload(tmp_path, hidden):
    pack = mini_pack(tmp_path)
    path = pack / hidden
    path.parent.mkdir()
    path.write_text("<h1>Unpublished</h1>", encoding="utf-8")
    with pytest.raises(ValueError, match="hidden"):
        validate_pack(pack, required={"index.html"})


def test_source_analysis_captures_nested_imports_and_class_methods(tmp_path):
    src = tmp_path / "src/design_requirement_checker"
    src.mkdir(parents=True)
    (src / "domain.py").write_text('class Item:\n    """Value."""\n    pass\n')
    (src / "application.py").write_text(
        "class App:\n    def load(self):\n        from .domain import Item\n        return Item()\n"
    )
    inventory = inspect_sources(tmp_path)
    assert inventory["application"]["imports"] == ["design_requirement_checker.domain"]
    assert inventory["application"]["symbols"]["App.load"]["line"] == 2


def test_source_reference_resolves_symbol_and_rejects_stale_names(tmp_path):
    src = tmp_path / "src/design_requirement_checker"
    src.mkdir(parents=True)
    (src / "matching.py").write_text("def verify():\n    return ()\n")
    inventory = inspect_sources(tmp_path)
    link = source_link("src/design_requirement_checker/matching.py::verify", inventory, tmp_path)
    assert "#L1" in link
    assert "verify" in link
    with pytest.raises(ValueError, match="symbol"):
        source_link("src/design_requirement_checker/matching.py::verify_item", inventory, tmp_path)


def test_archive_has_one_root_and_crc_and_excludes_no_pack_files(tmp_path):
    pack = mini_pack(tmp_path)
    archive = write_archive(pack, tmp_path / "pack.study-pack.zip")
    with ZipFile(archive) as zipped:
        assert zipped.testzip() is None
        assert set(zipped.namelist()) == {
            "repository-study-pack/index.html",
            "repository-study-pack/guide.html",
            "repository-study-pack/graph.svg",
        }


def test_boundary_scan_reports_ui_store_coupling_and_pure_layer_violation():
    from scripts.study_pack.analysis import boundary_findings

    findings = boundary_findings(
        {
            "ui.main_window": {"imports": ["design_requirement_checker.baseline_store"]},
            "matching": {"imports": ["pathlib"]},
            "baseline_store": {"imports": ["PySide6.QtCore"]},
        }
    )
    assert any("ui.main_window" in finding and "baseline_store" in finding for finding in findings)
    assert any("matching" in finding and "pathlib" in finding for finding in findings)
    assert not any(finding.startswith("baseline_store") for finding in findings)


def test_does_not_overwrite_existing_output(tmp_path):
    from scripts.build_study_pack import build

    pack = mini_pack(tmp_path)
    before = (pack / "index.html").read_bytes()
    with pytest.raises(ValueError, match="empty or absent"):
        build(pack, tmp_path / "no-tools")
    assert (pack / "index.html").read_bytes() == before


def test_archive_refuses_existing_zip_and_preserves_bytes(tmp_path):
    pack = mini_pack(tmp_path)
    destination = tmp_path / "existing.study-pack.zip"
    destination.write_bytes(b"previous archive")

    with pytest.raises(FileExistsError):
        write_archive(pack, destination)
    assert destination.read_bytes() == b"previous archive"


def test_custom_pack_archive_name_does_not_collide_with_other_output(tmp_path, monkeypatch):
    from scripts import build_study_pack

    first_zip = tmp_path / "DesignRequirementChecker-repository.study-pack.zip"
    first_zip.write_bytes(b"already built")
    second_zip = tmp_path / "custom-study.study-pack.zip"
    second_zip.write_bytes(b"custom already built")

    def unexpected(*args, **kwargs):
        pytest.fail("An existing archive must be detected before analyzing anything")

    monkeypatch.setattr(build_study_pack, "inspect_sources", unexpected)
    with pytest.raises(FileExistsError, match="custom-study"):
        build_study_pack.build(tmp_path / "custom-study", tmp_path / "no-tools")
    assert not (tmp_path / "custom-study").exists()
    assert first_zip.read_bytes() == b"already built"
    assert second_zip.read_bytes() == b"custom already built"


def test_review_authored_study_pack_source_links_resolve(tmp_path):
    from scripts.build_study_pack import ARTICLES, read_articles

    root = Path(__file__).resolve().parents[1]
    assert ARTICLES == root / "docs/study-pack"
    articles = read_articles(ARTICLES)
    assert articles
    assert set(articles) == {f"{s}/{p}.md" for s, pages in SECTIONS.items() for p in pages}
    inventory = inspect_sources(root)
    listings = source_listings(root, tmp_path, inventory, "test")
    for page, content in articles.items():
        references = re.findall(r"\[\[([^\]]+)\]\]", content)
        assert references, page
        for reference in references:
            assert reference.partition("::")[0] in listings, (page, reference)
            source_link(reference, inventory, root)


def test_workflow_listings_survive_artifact_upload(tmp_path):
    root = Path(__file__).resolve().parents[1]
    listings = source_listings(root, tmp_path, {}, "test")
    workflows = [name for name in listings if name.startswith(".github/workflows/")]
    assert ".github/workflows/ci.yml" in workflows
    for name in workflows:
        target = listing_path(name)
        assert not any(part.startswith(".") for part in Path(target).parts), target
        assert f'href="../{target}#L1"' in source_link(name, {}, root)
        assert f"<h1>{name}</h1>" in (tmp_path / target).read_text(encoding="utf-8")


def test_article_set_rejects_missing_extra_and_blank_pages(tmp_path):
    from scripts.build_study_pack import read_articles

    with pytest.raises(ValueError, match="missing="):
        read_articles(tmp_path)
    for section, pages in SECTIONS.items():
        (tmp_path / section).mkdir()
        for name in pages:
            (tmp_path / section / f"{name}.md").write_text("Article", encoding="utf-8")
    (tmp_path / "01-overview/architecture.md").write_text("  \n", encoding="utf-8")
    with pytest.raises(ValueError, match="Empty study article: 01-overview/architecture.md"):
        read_articles(tmp_path)
    (tmp_path / "draft.md").write_text("Draft", encoding="utf-8")
    with pytest.raises(ValueError, match=r"unexpected=.*draft.md"):
        read_articles(tmp_path)


def test_source_listings_include_only_selected_documents(tmp_path):
    root = tmp_path / "repo"
    selected = {
        "docs/constitution.md",
        "docs/spec.md",
        "docs/plan.md",
        "docs/tasks.md",
        "docs/plans/ux-performance.md",
        "docs/history/desktop-polish.md",
        "docs/history/milestones.md",
        "docs/history/verification-records.md",
        "docs/history/market-workflows.md",
        "docs/history/review-remediation.md",
    }
    excluded = {
        "docs/plans/draft.md",
        "docs/history/draft.md",
        "docs/validation/cases.md",
        "docs/study-pack/article.md",
    }
    for path in selected | excluded | {"AGENTS.md", "README.md", "pyproject.toml", "LICENSE"}:
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("Source", encoding="utf-8")
    listings = source_listings(root, tmp_path / "pack", {}, "test")
    assert {path for path in listings if path.startswith("docs/")} == selected
