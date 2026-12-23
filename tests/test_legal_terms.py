from __future__ import annotations

from pathlib import Path

from legal_terms import TERMS_VERSION, build_legal_web_pages, render_terms_txt


def test_render_terms_txt_and_web_bundle(tmp_path: Path) -> None:
    txt = render_terms_txt()
    assert TERMS_VERSION in txt
    assert "TERMS" in txt.upper()

    out = build_legal_web_pages(tmp_path)
    assert (tmp_path / "terms.html").is_file()
    assert (tmp_path / "privacy.html").is_file()
    assert out["terms_html"].exists()
    assert out["privacy_html"].exists()
