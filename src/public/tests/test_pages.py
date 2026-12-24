"""Anonymous static previews need no session, database or provider."""

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from src.main import app


def test_public_previews() -> None:
    client = TestClient(app)
    search = client.get("/search")
    assert search.status_code == 200
    results = BeautifulSoup(search.text, "html.parser")
    assert results.select_one("textarea") and "عرض تجريبي" in results.text
    for state in ("initial", "invalid", "loading", "empty", "error", "results"):
        assert f"state === '{state}'" in search.text
    cards = results.select("a.reading-card")
    assert len(cards) == 3
    assert "كلما قلّت المسافة" in results.text
    assert [card.select_one("span bdi").text for card in cards] == ["0.214", "0.281", "0.356"]
    assert cards[0].find("h3").text == cards[1].find("h3").text != cards[2].find("h3").text
    for index, card in enumerate(cards, 1):
        assert card["href"] == f"/preview/article#chunk-{index}"
        article = client.get(str(card["href"]))
        assert article.status_code == 200
        page = BeautifulSoup(article.text, "html.parser")
        back = page.select_one('header a[href="/search"]')
        assert back and "history.length > 1" in str(back.get("@click"))
        passage = page.select(f".public-article #chunk-{index}")
        assert len(passage) == 1 and passage[0].text == card.select_one("p").text
        assert "المسافة" in card.text and "نسخ رابط المقطع" in page.text
    for path in ("images/logo.png", "images/valley.png", "images/lattice.svg",
                 "fonts/amiri-arabic-700-normal.woff2", "js/public.js"):
        assert client.get("/static/" + path).status_code == 200
