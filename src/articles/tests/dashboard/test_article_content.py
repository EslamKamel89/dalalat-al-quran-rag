"""Exercise on-demand inspection through the protected PostgreSQL dashboard."""

import json

import pytest
from bs4 import BeautifulSoup

from src.articles.models.storage import Article
from src.ingestion.services.passages import extract_passages
from src.articles.tests.dashboard.examples import URL, seed_articles


async def inspect_panel(sessions, client, original, cleaned, tab):
    await seed_articles(sessions, 1)
    async with sessions.begin() as session:
        article = await session.get(Article, 1)
        article.description, article.cleaned_html = original, cleaned
    response = await client.get(
        URL + "/1", params={"tab": tab}, headers={"HX-Request": "true"}
    )
    assert (
        response.status_code == 200 and response.headers["cache-control"] == "no-store"
    )
    async with sessions() as session:
        article = await session.get(Article, 1)
        assert (article.description, article.cleaned_html) == (original, cleaned)
    return BeautifulSoup(response.text, "html.parser")


@pytest.mark.parametrize("tab", ["original", "cleaned"])
@pytest.mark.parametrize(
    "url",
    [
        "jav&#x61;script:alert(1)",
        "data:text/html,attack",
        "//example.org",
        "/logout",
    ],
)
def test_untrusted_html(dashboard, tab, url):
    run, sessions, client, _ = dashboard
    source = (
        '<script>alert(1)</script><style>body{display:none}</style><iframe src="https://evil.test"></iframe>'
        '<svg onload="attack()"></svg><math><mi>bad</mi></math><form><input autofocus></form>'
        '<p id="sidebar" onclick="attack()" style="color:red" hx-get="/logout" x-init="attack()" '
        'class="hidden" @click="attack()">نص</p><img src="https://evil.test" srcset="x" alt="وصف">'
        f'<a href="{url}">رابط</a><a href="https://example.org">سليم</a>'
    )
    contents = (
        (source, "OTHER_PRIVATE") if tab == "original" else ("OTHER_PRIVATE", source)
    )
    panel = run(inspect_panel(sessions, client, *contents, tab))
    assert "OTHER_PRIVATE" not in str(panel)
    preview = panel.select_one('.article-reading[lang="ar"][dir="rtl"]')
    assert not preview.select(
        "script, style, iframe, svg, math, form, input, [src], [srcset]"
    )
    assert preview.p.attrs == {} and preview.p.text == "نص"
    assert preview.img.attrs == {"alt": "وصف"}
    assert not preview.a.has_attr("href")
    assert preview.select_one("a[href]")["href"] == "https://example.org"
    assert panel.code.text == source and not panel.code.select("script, a, img, p")
    assert json.loads(panel.select_one("[data-source]")["data-source"]) == source


def test_independent_comparison(dashboard):
    run, sessions, client, _ = dashboard
    original = '  <p title="\'&">النص &amp; الأصل</p>\r\n\r<!-- سطر\nآخر -->\n'
    cleaned = "<p>أ</p>\n\t<p>ب</p>  "
    panel = run(inspect_panel(sessions, client, original, cleaned, "comparison"))
    assert {"grid-cols-1", "lg:grid-cols-2"} <= set(
        panel.select_one("#view-original").parent["class"]
    )
    for key, source in (("original", original), ("cleaned", cleaned)):
        view = panel.select_one("#view-" + key)
        assert view.has_attr("x-data")
        assert {b["aria-controls"] for b in view.select("[aria-controls]")} == {
            "source-" + key,
            "preview-" + key,
        }
        assert view.find(id="source-" + key)["x-show"] == "raw"
        assert view.find(id="preview-" + key)["x-show"] == "!raw"
        copy = view.select_one("button[data-source]")
        assert json.loads(copy["data-source"]) == source
        assert (
            "navigator.clipboard.writeText(JSON.parse($el.dataset.source))"
            in copy["@click"]
        )
        assert (
            "overflow-x-auto" in view.pre["class"]
            and "source-wrap" in view.pre[":class"]
        )
        assert view.select_one(".syntax-tag").text == "p"
        assert [line.text for line in view.select(".source-line")] == source.replace(
            "\r\n", "\n"
        ).replace("\r", "\n").split("\n")
    assert panel.select_one(".syntax-attribute").text == "title"
    assert len(panel.select(".syntax-comment")) == 2


@pytest.mark.parametrize(
    "original, cleaned, expected",
    [
        ("أبجد", "أ", ["4", "1", "-3", "75.00%"]),
        ("أب", "أبج", ["2", "3", "+1", "-50.00%"]),
        ("", "أ", ["0", "1", "+1", "Unavailable"]),
        ("أ", "", ["1", "0", "-1", "100.00%"]),
        (None, "", ["Not set", "0", "Unavailable", "Unavailable"]),
        ("أ", None, ["1", "Not set", "Unavailable", "Unavailable"]),
    ],
)
def test_character_counts(dashboard, original, cleaned, expected):
    run, sessions, client, _ = dashboard
    panel = run(inspect_panel(sessions, client, original, cleaned, "comparison"))
    assert [field.text for field in panel.select("dd")] == expected


@pytest.mark.parametrize(
    "cleaned",
    [
        None,
        "",
        "<p> </p>",
        "<p>قبل</p><h2>قسم</h2><p>نص <b>full</b><br>سطر</p><ul><li>فقرة</li></ul>",
    ],
)
def test_passage_evidence(dashboard, cleaned):
    run, sessions, client, _ = dashboard
    panel = run(
        inspect_panel(sessions, client, "PRIVATE_ORIGINAL", cleaned, "passages")
    )
    assert "PRIVATE_ORIGINAL" not in str(panel) and "on demand" in panel.text
    expected = extract_passages(cleaned or "")
    rows = panel.select("ol > li")
    assert len(rows) == len(expected)
    if not expected:
        assert (
            "Cleaned HTML unavailable" if cleaned is None else "No readable passages"
        ) in panel.text
    for row, passage in zip(rows, expected, strict=True):
        assert row.select_one('p[lang="ar"][dir="rtl"]').text == passage.page_content
        meta = passage.metadata
        assert [dd.text for dd in row.select("dd")] == [
            str(meta["passage_index"]),
            meta["element_type"],
            meta["section"] or "Not set",
            str(meta["start_offset"]),
            str(meta["end_offset"]),
        ]
