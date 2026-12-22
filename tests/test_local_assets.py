"""Pages must not wait for, or talk to, servers outside the app."""

import re
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import pytest
from django.core.management import call_command
from django.test import override_settings

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "desktop_django_starter"
SPLASH = PACKAGE / "templates" / "splash.html"
FONTS = PACKAGE / "static" / "desktop_django_starter" / "fonts"

# <a href> is left out on purpose: a link loads nothing until it is clicked.
LOADED_URL = re.compile(
    r"""<link\b[^>]*?\bhref=["']([^"']+)"""
    r"""|<(?:script|img|iframe|source)\b[^>]*?\bsrc=["']([^"']+)"""
    r"""|url\(\s*["']?([^"')]+)"""
    r"""|@import\s+["']([^"']+)""",
    re.IGNORECASE,
)


def loaded_urls(text: str) -> list[str]:
    urls = ["".join(groups) for groups in LOADED_URL.findall(text)]
    return [url for url in urls if not url.startswith("data:")]


@pytest.mark.django_db
def test_pages_and_everything_they_load_are_served_by_the_app(client, tmp_path: Path) -> None:
    fonts = set()  # Named by app.css; a preload alone does not apply a font.

    with override_settings(DEBUG=False, STATIC_ROOT=tmp_path / "staticfiles"):
        call_command("collectstatic", interactive=False, verbosity=0, clear=True)

        for page in ("/", "/tasks/", "/splash/"):
            pending = [(page, url) for url in loaded_urls(client.get(page).content.decode())]
            assert pending, page
            while pending:
                source, url = pending.pop()
                target = urljoin(f"http://testserver{source}", url)
                assert urlsplit(target).netloc == "testserver", f"{source} loads {url}"

                path = urlsplit(target).path
                response = client.get(path)
                assert response.status_code == 200, f"{source} loads {url}"
                content = b"".join(response.streaming_content)
                if path.endswith(".css"):
                    pending += [(path, nested) for nested in loaded_urls(content.decode())]
                if source.endswith("/app.css") and "/fonts/" in path:
                    fonts.add(path.rpartition("/")[2])

    assert fonts == {"Play-Regular.ttf", "Play-Bold.ttf"}


def test_splash_finds_its_font_when_opened_as_a_file() -> None:
    # Electron shows the template with loadFile() before Django runs.
    urls = loaded_urls(SPLASH.read_text(encoding="utf-8"))

    assert urls
    for url in urls:
        assert not urlsplit(url).scheme and not urlsplit(url).netloc, url
        assert (SPLASH.parent / url).resolve().is_file(), url


def test_font_ships_with_its_license() -> None:
    license_text = (FONTS / "OFL.txt").read_text(encoding="utf-8")

    assert "SIL OPEN FONT LICENSE Version 1.1" in license_text
    assert "Reserved Font Name 'Play'" in license_text
