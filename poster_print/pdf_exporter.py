from __future__ import annotations

import io
from pathlib import Path
from typing import Callable

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as pdf_canvas

from .layout import EPS, slice_tile_image
from .models import LayoutPlan, PosterConfig, TileRect

ProgressCallback = Callable[[int, int, str], None]


def _fmt_pt_br(value: float, decimals: int = 1) -> str:
    return f"{value:.{decimals}f}".replace(".", ",")


def _pil_to_reader(img: Image.Image, jpeg_quality: int = 92) -> ImageReader:
    buf = io.BytesIO()
    img.convert("RGB").save(
        buf,
        format="JPEG",
        quality=jpeg_quality,
        subsampling=0,
        optimize=True,
    )
    buf.seek(0)
    return ImageReader(buf)


def _draw_cut_marks(
    c: pdf_canvas.Canvas,
    x_pt: float,
    y_pt: float,
    w_pt: float,
    h_pt: float,
    margin_mm: float,
    plan: LayoutPlan,
    tile: TileRect,
) -> None:
    """Desenha marcas de corte precisas nos cantos e guias de sobreposição nas margens."""
    c.saveState()
    c.setStrokeColor(colors.Color(0.15, 0.15, 0.15))
    c.setLineWidth(0.45)

    if margin_mm >= 3.0:
        gap = 1.2 * mm
        mark_len = min(margin_mm - 1.5, 5.5) * mm
        if mark_len < 1.5 * mm:
            mark_len = 1.5 * mm

        corners = [
            (x_pt, y_pt, -1, -1),
            (x_pt + w_pt, y_pt, 1, -1),
            (x_pt, y_pt + h_pt, -1, 1),
            (x_pt + w_pt, y_pt + h_pt, 1, 1),
        ]
        for cx, cy, sx, sy in corners:
            # Traço horizontal fora da imagem
            c.line(cx + sx * gap, cy, cx + sx * (gap + mark_len), cy)
            # Traço vertical fora da imagem
            c.line(cx, cy + sy * gap, cx, cy + sy * (gap + mark_len))

        # Guias de linha de sobreposição (overlap) na margem, fora da arte
        if plan.overlap_mm > EPS:
            c.setStrokeColor(colors.Color(0.05, 0.45, 0.78))
            c.setLineWidth(0.55)
            c.setDash(2, 2)
            tick = min(margin_mm - 1.5, 4.5) * mm
            if tick < 1.5 * mm:
                tick = 1.5 * mm

            # Guia vertical da aba direita (onde a próxima coluna encosta)
            if tile.has_right_neighbor and tile.content_width_mm > plan.step_width_mm + EPS:
                seam_x = (plan.margin_mm + plan.step_width_mm) * mm
                c.line(seam_x, y_pt - gap, seam_x, y_pt - gap - tick)
                c.line(seam_x, y_pt + h_pt + gap, seam_x, y_pt + h_pt + gap + tick)

            # Guia vertical da aba esquerda (onde a coluna anterior termina)
            if tile.has_left_neighbor and tile.content_width_mm > plan.overlap_mm + EPS:
                seam_x = (plan.margin_mm + plan.overlap_mm) * mm
                c.line(seam_x, y_pt - gap, seam_x, y_pt - gap - tick)
                c.line(seam_x, y_pt + h_pt + gap, seam_x, y_pt + h_pt + gap + tick)

            # Guia horizontal da aba inferior
            if tile.has_bottom_neighbor and tile.content_height_mm > plan.step_height_mm + EPS:
                seam_y = (plan.page_height_mm - plan.margin_mm - plan.step_height_mm) * mm
                c.line(x_pt - gap, seam_y, x_pt - gap - tick, seam_y)
                c.line(x_pt + w_pt + gap, seam_y, x_pt + w_pt + gap + tick, seam_y)

            # Guia horizontal da aba superior
            if tile.has_top_neighbor and tile.content_height_mm > plan.overlap_mm + EPS:
                seam_y = (plan.page_height_mm - plan.margin_mm - plan.overlap_mm) * mm
                c.line(x_pt - gap, seam_y, x_pt - gap - tick, seam_y)
                c.line(x_pt + w_pt + gap, seam_y, x_pt + w_pt + gap + tick, seam_y)
    else:
        # Margem muito pequena ou zero: desenha micro-cantoneiras sobre os cantos
        tick = 3.5 * mm
        for cx, cy, sx, sy in [
            (x_pt, y_pt, 1, 1),
            (x_pt + w_pt, y_pt, -1, 1),
            (x_pt, y_pt + h_pt, 1, -1),
            (x_pt + w_pt, y_pt + h_pt, -1, -1),
        ]:
            c.setStrokeColor(colors.white)
            c.setLineWidth(1.2)
            c.line(cx, cy, cx + sx * tick, cy)
            c.line(cx, cy, cx, cy + sy * tick)
            c.setStrokeColor(colors.black)
            c.setLineWidth(0.5)
            c.line(cx, cy, cx + sx * tick, cy)
            c.line(cx, cy, cx, cy + sy * tick)

    c.restoreState()


def _draw_tile_label(
    c: pdf_canvas.Canvas,
    plan: LayoutPlan,
    tile: TileRect,
    sheet_index: int,
    total_sheets: int,
) -> None:
    """Escreve identificação discreta da folha na margem superior."""
    if plan.margin_mm < 4.0:
        return
    c.saveState()
    font_size = 7.5 if plan.margin_mm >= 7.0 else 6.0
    c.setFont("Helvetica-Bold", font_size)
    c.setFillColor(colors.Color(0.28, 0.28, 0.28))

    w_cm = _fmt_pt_br(plan.poster_width_mm / 10.0, 1)
    h_cm = _fmt_pt_br(plan.poster_height_mm / 10.0, 1)
    text = (
        f"{tile.label}   |   Folha {sheet_index} de {total_sheets}"
        f"   |   Pôster {w_cm} × {h_cm} cm   |   Imprimir em 100% (Tamanho Real)"
    )
    y_text = (plan.page_height_mm - plan.margin_mm / 2.0) * mm - (font_size * 0.35)
    c.drawCentredString((plan.page_width_mm / 2.0) * mm, y_text, text)

    # Se houver sobreposição, adiciona micro legenda na margem inferior
    if plan.overlap_mm > EPS:
        c.setFont("Helvetica", max(5.5, font_size - 1.0))
        c.setFillColor(colors.Color(0.35, 0.45, 0.55))
        footer = (
            f"Aba de colagem (sobreposição): {_fmt_pt_br(plan.overlap_mm, 1)} mm"
            "  •  Traços azuis nas margens indicam a linha de alinhamento"
        )
        y_footer = (plan.margin_mm / 2.0) * mm - (font_size * 0.3)
        c.drawCentredString((plan.page_width_mm / 2.0) * mm, y_footer, footer)

    c.restoreState()


def _draw_assembly_map_page(
    c: pdf_canvas.Canvas,
    image: Image.Image,
    plan: LayoutPlan,
    config: PosterConfig,
    tiles_to_print: list[TileRect],
) -> None:
    """Desenha a página 1 opcional com resumo técnico e mapa visual de montagem."""
    pw = plan.page_width_mm * mm
    ph = plan.page_height_mm * mm
    pad = 16.0 * mm

    c.saveState()
    # Cabeçalho
    c.setFillColor(colors.Color(0.10, 0.13, 0.18))
    c.setFont("Helvetica-Bold", 16)
    c.drawString(pad, ph - pad - 4 * mm, "PosterPrintJM — Mapa de Montagem")

    c.setStrokeColor(colors.Color(0.84, 0.87, 0.91))
    c.setLineWidth(0.8)
    c.line(pad, ph - pad - 8 * mm, pw - pad, ph - pad - 8 * mm)

    # Bloco de metadados
    w_cm = plan.poster_width_mm / 10.0
    h_cm = plan.poster_height_mm / 10.0
    info_lines = [
        f"Tamanho final do pôster: {_fmt_pt_br(w_cm, 1)} × {_fmt_pt_br(h_cm, 1)} cm"
        f"  ({_fmt_pt_br(w_cm / 100.0, 2)} × {_fmt_pt_br(h_cm / 100.0, 2)} m)",
        f"Papel: {config.paper.value} ({config.orientation.value})  •  "
        f"Grade: {plan.cols} colunas × {plan.rows} linhas  •  "
        f"Folhas a imprimir: {len(tiles_to_print)}"
        + (f" ({plan.blank_tiles} em branco ignoradas)" if plan.blank_tiles else ""),
        f"Margem: {_fmt_pt_br(plan.margin_mm, 1)} mm  •  "
        f"Sobreposição (colagem): {_fmt_pt_br(plan.overlap_mm, 1)} mm  •  "
        f"Ajuste: {config.fit_mode.value}  •  "
        f"Qualidade estimada: {plan.effective_dpi:.0f} DPI ({plan.quality_level.value})",
    ]
    y_cursor = ph - pad - 15 * mm
    c.setFont("Helvetica", 9.5)
    c.setFillColor(colors.Color(0.22, 0.26, 0.32))
    for line in info_lines:
        c.drawString(pad, y_cursor, line)
        y_cursor -= 5.2 * mm

    # Aviso de impressão em 100%
    box_h = 11.5 * mm
    box_y = y_cursor - box_h + 2 * mm
    c.setFillColor(colors.Color(0.95, 0.97, 1.0))
    c.setStrokeColor(colors.Color(0.22, 0.50, 0.84))
    c.setLineWidth(0.8)
    c.roundRect(pad, box_y, pw - 2 * pad, box_h, 2.5 * mm, stroke=1, fill=1)

    c.setFillColor(colors.Color(0.10, 0.30, 0.58))
    c.setFont("Helvetica-Bold", 8.8)
    c.drawString(
        pad + 3.5 * mm,
        box_y + box_h - 4.7 * mm,
        "IMPORTANTE AO IMPRIMIR: selecione 'Tamanho Real' / 'Escala 100%' na impressora.",
    )
    c.setFont("Helvetica", 8.2)
    c.setFillColor(colors.Color(0.18, 0.32, 0.50))
    c.drawString(
        pad + 3.5 * mm,
        box_y + 2.4 * mm,
        "Desative 'Ajustar à página' para que o pôster saia nas dimensões exatas em centímetros.",
    )

    # Área do diagrama de montagem
    diagram_top = box_y - 8 * mm
    diagram_bottom = pad + 8 * mm
    avail_w = pw - 2 * pad
    avail_h = max(40 * mm, diagram_top - diagram_bottom)

    scale = min(avail_w / plan.grid_width_mm, avail_h / plan.grid_height_mm)
    diag_w = plan.grid_width_mm * scale
    diag_h = plan.grid_height_mm * scale
    origin_x = pad + (avail_w - diag_w) / 2.0
    origin_y = diagram_bottom + (avail_h - diag_h) / 2.0

    # Fundo branco da grade inteira
    c.setFillColor(colors.Color(0.97, 0.97, 0.98))
    c.setStrokeColor(colors.Color(0.75, 0.78, 0.82))
    c.setLineWidth(0.6)
    c.rect(origin_x, origin_y, diag_w, diag_h, stroke=1, fill=1)

    # Miniatura da imagem na área exata do pôster (alinhada ao topo-esquerda da grade)
    crop_l, crop_t, crop_r, crop_b = plan.crop_box_px
    cropped_preview = image.crop(
        (int(round(crop_l)), int(round(crop_t)), int(round(crop_r)), int(round(crop_b)))
    )
    cropped_preview.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
    poster_diag_w = plan.poster_width_mm * scale
    poster_diag_h = plan.poster_height_mm * scale
    poster_y = origin_y + diag_h - poster_diag_h
    c.drawImage(
        _pil_to_reader(cropped_preview, jpeg_quality=85),
        origin_x,
        poster_y,
        width=poster_diag_w,
        height=poster_diag_h,
        preserveAspectRatio=False,
    )

    # Mapa de número de página no PDF (página 1 é este mapa, então tiles começam na pág. 2)
    page_num_by_rc: dict[tuple[int, int], int] = {}
    for idx, t in enumerate(tiles_to_print, start=2):
        page_num_by_rc[(t.row, t.col)] = idx

    # Desenha as células da grade (usando o passo nominal para visualização limpa)
    for tile in plan.tiles:
        cell_x = origin_x + tile.grid_x_mm * scale
        cell_w = (
            plan.printable_width_mm
            if tile.col == plan.cols - 1
            else plan.step_width_mm
        ) * scale
        cell_h = (
            plan.printable_height_mm
            if tile.row == plan.rows - 1
            else plan.step_height_mm
        ) * scale
        cell_top = origin_y + diag_h - tile.grid_y_mm * scale
        cell_y = cell_top - cell_h

        if tile.is_blank and config.skip_blank_pages:
            c.setFillColor(colors.Color(0.92, 0.92, 0.94, alpha=0.85))
            c.rect(cell_x, cell_y, cell_w, cell_h, stroke=0, fill=1)

        c.setStrokeColor(colors.Color(0.12, 0.36, 0.72))
        c.setLineWidth(0.75)
        c.rect(cell_x, cell_y, cell_w, cell_h, stroke=1, fill=0)

        # Rótulo centralizado dentro da célula com pill semi-opaco
        cx = cell_x + cell_w / 2.0
        cy = cell_y + cell_h / 2.0
        font_sz = max(5.5, min(9.5, min(cell_w, cell_h) * 0.22))
        tag_text = (
            f"{tile.label} (p.{page_num_by_rc[(tile.row, tile.col)]})"
            if (tile.row, tile.col) in page_num_by_rc
            else f"{tile.label} (branco)"
        )
        text_w = c.stringWidth(tag_text, "Helvetica-Bold", font_sz)
        pill_w = min(cell_w - 2, text_w + 5)
        pill_h = font_sz + 3.5
        if pill_w > 12 and cell_h > pill_h + 2:
            c.setFillColor(colors.Color(1.0, 1.0, 1.0, alpha=0.82))
            c.roundRect(
                cx - pill_w / 2.0,
                cy - pill_h / 2.0,
                pill_w,
                pill_h,
                1.5,
                stroke=0,
                fill=1,
            )
            c.setFillColor(colors.Color(0.08, 0.14, 0.24))
            c.setFont("Helvetica-Bold", font_sz)
            c.drawCentredString(cx, cy - font_sz * 0.34, tag_text)

    # Rodapé explicativo
    c.setFont("Helvetica", 8)
    c.setFillColor(colors.Color(0.42, 0.46, 0.52))
    c.drawCentredString(
        pw / 2.0,
        pad * 0.55,
        "Ordem de montagem: L = Linha (de cima para baixo)  •  C = Coluna (da esquerda para a direita)",
    )
    c.restoreState()


def export_poster_pdf(
    image: Image.Image,
    plan: LayoutPlan,
    config: PosterConfig,
    output_path: str | Path,
    progress_callback: ProgressCallback | None = None,
) -> dict[str, int | str]:
    """Gera o arquivo PDF multipáginas pronto para impressão em tamanho real."""
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    tiles_to_print = (
        list(plan.printable_tiles) if config.skip_blank_pages else list(plan.tiles)
    )
    if not tiles_to_print:
        raise ValueError(
            "Todas as folhas ficaram em branco com os ajustes atuais. "
            "Desmarque 'Ignorar páginas em branco' ou verifique a imagem."
        )

    total_steps = len(tiles_to_print) + (1 if config.include_assembly_map else 0)
    current_step = 0

    page_size = (plan.page_width_mm * mm, plan.page_height_mm * mm)
    c = pdf_canvas.Canvas(str(out_path), pagesize=page_size)
    c.setTitle("PosterPrintJM — Impressão Multipáginas")
    c.setAuthor("PosterPrintJM")

    pages_written = 0

    if config.include_assembly_map:
        if progress_callback:
            progress_callback(current_step, total_steps, "Desenhando mapa de montagem...")
        _draw_assembly_map_page(c, image, plan, config, tiles_to_print)
        c.showPage()
        pages_written += 1
        current_step += 1

    total_tiles = len(tiles_to_print)
    for idx, tile in enumerate(tiles_to_print, start=1):
        if progress_callback:
            progress_callback(
                current_step,
                total_steps,
                f"Gerando folha {idx} de {total_tiles} ({tile.label})...",
            )

        tile_img = slice_tile_image(image, plan, tile, target_dpi=config.render_dpi)
        if tile_img is not None:
            img_x_pt = (plan.margin_mm + tile.offset_in_printable_x_mm) * mm
            img_w_pt = tile.content_width_mm * mm
            img_h_pt = tile.content_height_mm * mm
            img_top_pt = (plan.page_height_mm - plan.margin_mm - tile.offset_in_printable_y_mm) * mm
            img_y_pt = img_top_pt - img_h_pt

            c.drawImage(
                _pil_to_reader(tile_img, jpeg_quality=92),
                img_x_pt,
                img_y_pt,
                width=img_w_pt,
                height=img_h_pt,
                preserveAspectRatio=False,
            )

            if config.draw_cut_marks:
                _draw_cut_marks(
                    c,
                    img_x_pt,
                    img_y_pt,
                    img_w_pt,
                    img_h_pt,
                    plan.margin_mm,
                    plan,
                    tile,
                )

        if config.draw_labels:
            _draw_tile_label(c, plan, tile, idx, total_tiles)

        c.showPage()
        pages_written += 1
        current_step += 1

    if progress_callback:
        progress_callback(total_steps, total_steps, "Salvando arquivo PDF...")
    c.save()

    return {
        "output_path": str(out_path),
        "pages_written": pages_written,
        "tile_pages": total_tiles,
        "has_assembly_map": 1 if config.include_assembly_map else 0,
    }
