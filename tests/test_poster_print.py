from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from pypdf import PdfReader

from poster_print.layout import MM_PER_INCH, compute_layout, load_image_rgb
from poster_print.models import (
    FitMode,
    Orientation,
    PaperFormat,
    PosterConfig,
    QualityLevel,
    SizingMode,
)
from poster_print.pdf_exporter import export_poster_pdf


def _make_sample_image(w: int = 1200, h: int = 1800) -> Image.Image:
    img = Image.new("RGB", (w, h), (30, 80, 140))
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 40, w - 40, h - 40], outline=(240, 200, 50), width=18)
    draw.line([0, 0, w, h], fill=(255, 255, 255), width=12)
    draw.line([w, 0, 0, h], fill=(255, 100, 100), width=12)
    return img


def test_dimensions_1m_x_180cm_a4_portrait_exact_crop_and_overlap():
    # A4 portrait: 210x297 mm, margin=10 -> printable 190x277, overlap=10 -> step 180x267
    # 1000 mm -> 1 + ceil((1000 - 190) / 180) = 1 + ceil(4.5) = 6 colunas
    # 1800 mm -> 1 + ceil((1800 - 277) / 267) = 1 + ceil(5.704) = 7 linhas
    cfg = PosterConfig(
        paper=PaperFormat.A4,
        orientation=Orientation.PORTRAIT,
        sizing_mode=SizingMode.DIMENSIONS,
        target_width_mm=1000.0,
        target_height_mm=1800.0,
        fit_mode=FitMode.CROP_FILL,
        margin_mm=10.0,
        overlap_mm=10.0,
    )
    plan = compute_layout(3000, 4000, cfg)
    assert plan.poster_width_mm == pytest.approx(1000.0)
    assert plan.poster_height_mm == pytest.approx(1800.0)
    assert plan.cols == 6
    assert plan.rows == 7
    assert plan.total_tiles == 42

    # Verifica continuidade e sobreposição exata de 10 mm entre colunas adjacentes
    t0 = plan.tiles[0]  # r=0, c=0
    t1 = plan.tiles[1]  # r=0, c=1
    assert t0.poster_x1_mm - t1.poster_x0_mm == pytest.approx(10.0)


def test_sheets_mode_4x5_portrait_and_landscape():
    cfg_portrait = PosterConfig(
        paper=PaperFormat.A4,
        orientation=Orientation.PORTRAIT,
        sizing_mode=SizingMode.SHEETS,
        target_cols=4,
        target_rows=5,
        fit_mode=FitMode.STRETCH,
        margin_mm=10.0,
        overlap_mm=10.0,
    )
    plan_p = compute_layout(2000, 2000, cfg_portrait)
    assert plan_p.cols == 4
    assert plan_p.rows == 5
    # 4 cols A4 portrait: 190 + 3*180 = 730 mm
    assert plan_p.poster_width_mm == pytest.approx(730.0)
    # 5 rows A4 portrait: 277 + 4*267 = 1345 mm
    assert plan_p.poster_height_mm == pytest.approx(1345.0)

    cfg_land = PosterConfig(
        paper=PaperFormat.A4,
        orientation=Orientation.LANDSCAPE,
        sizing_mode=SizingMode.SHEETS,
        target_cols=4,
        target_rows=5,
        fit_mode=FitMode.STRETCH,
        margin_mm=10.0,
        overlap_mm=10.0,
    )
    plan_l = compute_layout(2000, 2000, cfg_land)
    assert plan_l.page_width_mm == pytest.approx(297.0)
    assert plan_l.page_height_mm == pytest.approx(210.0)
    assert plan_l.cols == 4
    assert plan_l.rows == 5
    # 4 cols A4 landscape: printable_w=277, step_w=267 -> 277 + 3*267 = 1078 mm
    assert plan_l.poster_width_mm == pytest.approx(1078.0)


def test_keep_aspect_preserves_image_ratio():
    cfg = PosterConfig(
        sizing_mode=SizingMode.DIMENSIONS,
        target_width_mm=1000.0,
        target_height_mm=1000.0,
        fit_mode=FitMode.KEEP_ASPECT,
    )
    # Imagem 2:1 dentro de caixa 1000x1000 -> deve virar 1000x500 mm
    plan = compute_layout(2000, 1000, cfg)
    assert plan.poster_width_mm == pytest.approx(1000.0)
    assert plan.poster_height_mm == pytest.approx(500.0)


def test_dpi_quality_classification():
    # 3000 px em 254 mm (10 polegadas) = 300 DPI -> GOOD
    p_good = compute_layout(
        3000, 3000, PosterConfig(target_width_mm=254.0, target_height_mm=254.0)
    )
    assert p_good.quality_level == QualityLevel.GOOD

    # 1200 px em 254 mm = 120 DPI -> MEDIUM
    p_med = compute_layout(
        1200, 1200, PosterConfig(target_width_mm=254.0, target_height_mm=254.0)
    )
    assert p_med.quality_level == QualityLevel.MEDIUM

    # 500 px em 254 mm = 50 DPI -> LOW
    p_low = compute_layout(
        500, 500, PosterConfig(target_width_mm=254.0, target_height_mm=254.0)
    )
    assert p_low.quality_level == QualityLevel.LOW


def test_skip_blank_pages_detects_empty_tiles():
    # Imagem com metade superior escura e metade inferior 100% branca
    img = Image.new("RGB", (800, 1600), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 800, 600], fill=(20, 40, 90))

    cfg = PosterConfig(
        paper=PaperFormat.A4,
        orientation=Orientation.PORTRAIT,
        sizing_mode=SizingMode.SHEETS,
        target_cols=2,
        target_rows=2,
        fit_mode=FitMode.STRETCH,
        margin_mm=10.0,
        overlap_mm=0.0,
        skip_blank_pages=True,
    )
    plan = compute_layout(img.width, img.height, cfg, image_for_blank_check=img)
    assert plan.total_tiles == 4
    assert plan.blank_tiles == 2
    assert len(plan.printable_tiles) == 2


def test_export_pdf_creates_exact_pages_and_dimensions(tmp_path: Path):
    img = _make_sample_image(1200, 1800)
    cfg = PosterConfig(
        paper=PaperFormat.A4,
        orientation=Orientation.LANDSCAPE,
        sizing_mode=SizingMode.SHEETS,
        target_cols=2,
        target_rows=2,
        fit_mode=FitMode.CROP_FILL,
        margin_mm=10.0,
        overlap_mm=10.0,
        draw_cut_marks=True,
        draw_labels=True,
        include_assembly_map=True,
        render_dpi=150,
    )
    plan = compute_layout(img.width, img.height, cfg)
    out_pdf = tmp_path / "poster_teste.pdf"

    progress_events: list[tuple[int, int]] = []
    res = export_poster_pdf(
        img,
        plan,
        cfg,
        out_pdf,
        progress_callback=lambda d, t, _m: progress_events.append((d, t)),
    )

    assert out_pdf.exists()
    assert res["pages_written"] == 5  # 1 mapa + 4 folhas
    assert len(progress_events) >= 5

    reader = PdfReader(str(out_pdf))
    assert len(reader.pages) == 5

    # Valida tamanho físico exato da folha em A4 Horizontal (297 x 210 mm)
    page0 = reader.pages[0]
    w_mm = float(page0.mediabox.width) / 72.0 * MM_PER_INCH
    h_mm = float(page0.mediabox.height) / 72.0 * MM_PER_INCH
    assert w_mm == pytest.approx(297.0, abs=0.2)
    assert h_mm == pytest.approx(210.0, abs=0.2)

    map_text = page0.extract_text() or ""
    assert "Mapa de Montagem" in map_text
    assert "Tamanho Real" in map_text

    tile1_text = reader.pages[1].extract_text() or ""
    assert "L1 · C1" in tile1_text


def test_load_image_rgb_flattens_alpha_to_white(tmp_path: Path):
    rgba = Image.new("RGBA", (60, 60), (0, 0, 0, 0))
    rgba_path = tmp_path / "transparent.png"
    rgba.save(rgba_path)

    loaded = load_image_rgb(str(rgba_path))
    assert loaded.mode == "RGB"
    assert loaded.getpixel((10, 10)) == (255, 255, 255)


def test_ui_smoke_initialization_and_preview(tmp_path: Path):
    from poster_print.app import PosterPrintApp

    img_path = tmp_path / "sample.png"
    _make_sample_image(600, 900).save(img_path)

    app = PosterPrintApp(auto_check_updates=False)
    try:
        app.update()
        # Simula carregamento direto da imagem e troca de modos sem dialog modal
        app.image_path = img_path
        app.full_image = load_image_rgb(str(img_path))
        app.preview_source = app.full_image.copy()

        # Modo Medidas em cm
        app.var_sizing_mode.set("Por Medidas")
        app._update_sizing_visibility()
        app._update_layout_and_preview()
        assert app.current_plan is not None

        # Troca para metros
        app.var_unit.set("m")
        app._on_unit_changed("m")
        app._update_layout_and_preview()
        assert app.current_plan is not None

        # Troca para Por Folhas 4x5 Horizontal
        app.var_sizing_mode.set("Por Folhas")
        app._update_sizing_visibility()
        app.var_cols.set("4")
        app.var_rows.set("5")
        app.var_orientation.set(Orientation.LANDSCAPE.value)
        app.var_fit_mode.set(FitMode.CROP_FILL.value)
        app._update_layout_and_preview()
        assert app.current_plan is not None
        assert app.current_plan.cols == 4
        assert app.current_plan.rows == 5
        app.update()
    finally:
        app.destroy()


def test_updater_version_comparison_and_sha256(tmp_path: Path):
    from poster_print.updater import (
        _parse_github_release_api,
        _parse_update_json,
        compute_sha256,
        is_newer_version,
        verify_sha256,
    )

    assert is_newer_version("1.1.0", 2, "1.0.0", 1) is True
    assert is_newer_version("1.0.0", 1, "1.0.0", 1) is False
    assert is_newer_version("0.9.0", 0, "1.0.0", 1) is False
    assert is_newer_version("1.0.1", 0, "1.0.0", 1) is True

    parsed = _parse_update_json(
        {
            "versionCode": 2,
            "versionName": "1.1.0",
            "exe": "PosterPrintJM.exe",
            "sha256": "abc123",
            "notes": "Melhorias no corte",
        }
    )
    assert parsed is not None
    assert parsed.version_name == "1.1.0"
    assert parsed.version_code == 2
    assert parsed.download_url.endswith("/v1.1.0/PosterPrintJM.exe")

    api_parsed = _parse_github_release_api(
        {
            "tag_name": "v1.2.0",
            "html_url": "https://github.com/jonasmikea/PosterPrintJM/releases/tag/v1.2.0",
            "body": "# v1.2.0\n- Novo recurso X",
            "assets": [
                {
                    "name": "PosterPrintJM.exe",
                    "browser_download_url": "https://example.com/PosterPrintJM.exe",
                }
            ],
        }
    )
    assert api_parsed is not None
    assert api_parsed.version_name == "1.2.0"
    assert api_parsed.download_url == "https://example.com/PosterPrintJM.exe"

    fake_bin = tmp_path / "dummy.exe"
    fake_bin.write_bytes(b"posterprintjm-test-binary")
    digest = compute_sha256(fake_bin)
    assert verify_sha256(fake_bin, digest) is True
    assert verify_sha256(fake_bin, "0" * 64) is False
