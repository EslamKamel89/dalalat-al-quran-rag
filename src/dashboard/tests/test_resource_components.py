"""Exercise shared UI with fictional records and no additional routes."""

from pathlib import Path
from types import SimpleNamespace

from bs4 import BeautifulSoup
from fastapi.templating import Jinja2Templates

templates = Jinja2Templates(directory=Path(__file__).resolve().parents[2])


def test_resource_panel_uses_local_fields_and_navigation() -> None:
    resource = SimpleNamespace(
        key="topic", singular="topic", detail_path=lambda key: f"/topics/{key}"
    )
    html = templates.get_template(
        "dashboard/templates/components/resource_panel.html"
    ).render(
        resource=resource,
        record=dict(
            id=17,
            indexing_status=SimpleNamespace(value="cleaned"),
            active_generation_id=None,
            last_ingestion_time=None,
        ),
        source_fields=[("Reference", "<b>نور</b>", "ar")],
        params={"page": 3},
        tab="overview",
    )
    panel = BeautifulSoup(html, "html.parser")
    assert panel.select_one('#topic-panel nav[hx-target="#topic-panel"]')
    assert panel.select_one('a[href="/topics/17?page=3&tab=passages"]')
    reference = panel.select_one('bdi[lang="ar"][dir="rtl"]')
    assert reference and reference.text == "<b>نور</b>" and not reference.find("b")
    assert "Enabled" not in html and "Series" not in html


def test_start_dialog_uses_supplied_route_and_labels() -> None:
    html = templates.get_template(
        "ingestion/templates/components/start_ingestion.html"
    ).render(
        resource=dict(singular="topic", plural="topics", start_route="start_topics"),
        url_for=lambda name: SimpleNamespace(
            path={"start_topics": "/topics/start"}[name]
        ),
        mode_label=str,
        list_url="/jobs",
    )
    dialog = BeautifulSoup(html, "html.parser")
    assert dialog.select_one('form[hx-post="/topics/start"] input[name="mode"]')
    assert len(dialog.select('input[name="selection"]')) == 5
    assert "Start topic ingestion" in html and "article" not in html.lower()
