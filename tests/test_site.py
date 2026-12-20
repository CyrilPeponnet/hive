"""The website: every guide becomes a page, and nothing on a page leads nowhere."""

import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("markdown_it")
pytest.importorskip("pygments")
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    spec = importlib.util.spec_from_file_location("site_build", ROOT / "site" / "build.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    out = tmp_path_factory.mktemp("site") / "out"
    module.Site().build(out)
    return out


def test_every_link_on_the_site_leads_somewhere(site: Path) -> None:
    pages = [site / "index.html", *sorted((site / "docs").glob("*.html"))]
    assert len(pages) > 14
    ids = {page: set(re.findall(r'\bid="([^"]+)"', page.read_text(encoding="utf-8"))) for page in pages}
    for page in pages:
        for ref in re.findall(r'(?:href|src)="([^"]+)"', page.read_text(encoding="utf-8")):
            if re.match(r"^(\w+:|//)", ref):
                continue
            path, _, fragment = ref.partition("#")
            target = (page.parent / path).resolve() if path else page
            target = target / "index.html" if target.is_dir() else target
            assert target.is_file(), f"{page.name}: {ref} leads nowhere"
            if fragment and target in ids:
                assert fragment in ids[target], f"{page.name}: no #{fragment} in {target.name}"


def test_a_guide_keeps_its_commands_its_output_and_what_was_asked(site: Path) -> None:
    guide = (site / "docs" / "developers.html").read_text(encoding="utf-8")
    assert '<div class="code cmd"><button class="copy"' in guide  # a command, copied with one click
    assert '<b class="call">hive_review()</b>' in guide  # an agent's call, then its answer
    assert '<blockquote class="ask"><p>Look into pentest finding F-3 and propose a fix.</p>' in guide
    assert 'href="trip.html"' in guide and 'src="img/dev-map.png"' in guide  # another guide, a picture
    assert (site / "docs" / "img" / "dev-map.png").is_file()


def test_a_name_in_a_table_stays_whole_and_a_command_wraps(site: Path) -> None:
    page = (site / "docs" / "reference.html").read_text(encoding="utf-8")
    assert '<td><code class="word">hive_context</code></td>' in page  # never one letter a line in a narrow column
    assert '<td><code>invite NAME [--admin] [--device D] [--url URL]</code>' in page  # wraps at its spaces
