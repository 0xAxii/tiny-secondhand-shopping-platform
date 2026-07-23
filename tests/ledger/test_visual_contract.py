from pathlib import Path

ROOT = Path(__file__).parents[2]


def test_base_declares_local_script_free_favicon() -> None:
    base = (ROOT / "templates/base.html").read_text(encoding="utf-8")
    favicon = (ROOT / "static/favicon.svg").read_text(encoding="utf-8")

    assert 'rel="icon"' in base
    assert "href=\"{{ url_for('static', path='favicon.svg') }}\"" in base
    assert "<script" not in favicon
    assert "href=" not in favicon
    assert "<text" not in favicon


def test_intro_keeps_korean_words_while_long_tokens_can_still_wrap() -> None:
    css = (ROOT / "static/css/app.css").read_text(encoding="utf-8")

    assert ".intro p { word-break: keep-all; }" in css
    assert "body { margin: 0; min-inline-size: 0; overflow-wrap: anywhere; }" in css
