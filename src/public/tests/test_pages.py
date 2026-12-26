"""Public GETs need no session, database or provider."""

import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from src.main import app


def test_public_previews() -> None:
    client = TestClient(app)
    search = client.get("/search")
    assert search.status_code == 200
    results = BeautifulSoup(search.text, "html.parser")
    form = results.select_one('form[hx-post="/search"]')
    assert form and form.get("method") == "post" and form.get("hx-sync") == "this:drop"
    assert form.select_one('textarea[name="question"][maxlength="8192"]')
    assert (
        not results.select("article.reading-card") and "عرض تجريبي" not in results.text
    )
    for state in ("initial", "invalid", "loading", "error"):
        assert f"state === '{state}'" in search.text
    landing = BeautifulSoup(client.get("/").text, "html.parser")
    assert landing.select_one('form[action="/search"] input:not([name])')
    preview = BeautifulSoup(client.get("/preview/article").text, "html.parser")
    back = preview.select_one('header a[href="/search"]')
    assert back and "history.length > 1" in str(back.get("@click"))
    assert len(preview.select(".public-article [id^=chunk-]")) == 3
    # The preview has fictional passages and no upstream article.
    assert not preview.select('a[href^="https://dalalat.org/#/articles/"]')
    icon = landing.select_one('link[rel="icon"][type="image/png"][sizes="256x256"]')
    assert (
        icon and urlsplit(str(icon["href"])).path == "/static/images/logo-chatgpt.png"
    )
    for path in (
        "images/logo.png",
        "images/valley.png",
        "images/lattice.svg",
        "fonts/amiri-arabic-700-normal.woff2",
        "js/public.js",
    ):
        assert client.get("/static/" + path).status_code == 200


def test_asset_versions_track_rebuild(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = TestClient(app)

    def asset_urls(path: str) -> dict[str, str]:
        page = BeautifulSoup(client.get(path).text, "html.parser")
        tags = page.select('link[rel="icon"], link[rel="stylesheet"], script[src]')
        urls = [str(tag.get("href") or tag["src"]) for tag in tags]
        return {urlsplit(url).path.removeprefix("/static/"): url for url in urls}

    original = asset_urls("/")
    assert set(original) == {
        "images/logo-chatgpt.png",
        "css/app.css",
        "js/public.js",
        "js/htmx.min.js",
        "js/alpine.min.js",
    }
    assert asset_urls("/search") == original
    assert ".dashboard-rail" in client.get(original["css/app.css"]).text
    for path, url in original.items():
        stamp = (app.state.static_dir / path).stat().st_mtime_ns
        assert url.endswith(f"/static/{path}?v={stamp}")
        assert client.get(url).status_code == 200

    # A single-file rebuild changes only its own URL, without restarting the API.
    monkeypatch.setattr(app.state, "static_dir", tmp_path)
    for path in original:
        file = tmp_path / path
        file.parent.mkdir(exist_ok=True)
        file.touch()
    for path in original:
        before = asset_urls("/")
        os.utime(tmp_path / path, (100, 100))
        after = asset_urls("/")
        assert {key for key in before if before[key] != after[key]} == {path}
