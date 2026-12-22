from __future__ import annotations

import math
from PIL import Image, ImageOps

from .models import (
    FitMode,
    LayoutPlan,
    Orientation,
    PosterConfig,
    QualityLevel,
    SizingMode,
    TileRect,
)

MM_PER_INCH = 25.4
EPS = 1e-6


def load_image_rgb(path: str) -> Image.Image:
    """Abre imagem aplicando orientação EXIF e achatando transparência em fundo branco."""
    with Image.open(path) as raw:
        img = ImageOps.exif_transpose(raw)
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.getchannel("A"))
            return bg
        return img.convert("RGB")


def get_page_size_mm(config: PosterConfig) -> tuple[float, float]:
    w, h = config.paper.size_mm
    if config.orientation == Orientation.LANDSCAPE:
        return (max(w, h), min(w, h))
    return (min(w, h), max(w, h))


def validate_config(config: PosterConfig) -> None:
    page_w, page_h = get_page_size_mm(config)
    if config.margin_mm < 0:
        raise ValueError("A margem não pode ser negativa.")
    printable_w = page_w - 2.0 * config.margin_mm
    printable_h = page_h - 2.0 * config.margin_mm
    if printable_w < 20.0 or printable_h < 20.0:
        raise ValueError("Margem muito grande para o tamanho de folha selecionado.")
    if config.overlap_mm < 0:
        raise ValueError("A sobreposição (overlap) não pode ser negativa.")
    max_overlap = min(printable_w, printable_h) * 0.45
    if config.overlap_mm > max_overlap:
        raise ValueError(
            f"Sobreposição muito grande (máximo recomendado: {max_overlap:.0f} mm)."
        )
    if config.sizing_mode == SizingMode.DIMENSIONS:
        if config.target_width_mm <= 0 or config.target_height_mm <= 0:
            raise ValueError("Largura e altura devem ser maiores que zero.")
    else:
        if config.target_cols < 1 or config.target_rows < 1:
            raise ValueError("A quantidade de folhas deve ser pelo menos 1 × 1.")


def _sheets_needed(total_mm: float, printable_mm: float, step_mm: float) -> int:
    if total_mm <= printable_mm + EPS:
        return 1
    return 1 + math.ceil((total_mm - printable_mm - EPS) / step_mm)


def _grid_span(count: int, printable_mm: float, step_mm: float) -> float:
    if count <= 1:
        return printable_mm
    return printable_mm + (count - 1) * step_mm


def _compute_crop_and_poster_size(
    img_w: int,
    img_h: int,
    box_w_mm: float,
    box_h_mm: float,
    fit_mode: FitMode,
) -> tuple[float, float, tuple[float, float, float, float]]:
    """Retorna (poster_w_mm, poster_h_mm, crop_box_px)."""
    img_aspect = img_w / img_h
    box_aspect = box_w_mm / box_h_mm

    if fit_mode == FitMode.KEEP_ASPECT:
        if box_aspect > img_aspect:
            poster_h_mm = box_h_mm
            poster_w_mm = box_h_mm * img_aspect
        else:
            poster_w_mm = box_w_mm
            poster_h_mm = box_w_mm / img_aspect
        crop_box = (0.0, 0.0, float(img_w), float(img_h))
        return poster_w_mm, poster_h_mm, crop_box

    if fit_mode == FitMode.CROP_FILL:
        # Recorte centralizado na imagem original para bater com box_aspect sem distorcer
        if img_aspect > box_aspect:
            # Imagem mais larga que o alvo: corta laterais
            new_w = img_h * box_aspect
            dx = (img_w - new_w) / 2.0
            crop_box = (dx, 0.0, img_w - dx, float(img_h))
        else:
            # Imagem mais alta que o alvo: corta topo e base
            new_h = img_w / box_aspect
            dy = (img_h - new_h) / 2.0
            crop_box = (0.0, dy, float(img_w), img_h - dy)
        return box_w_mm, box_h_mm, crop_box

    # STRETCH
    crop_box = (0.0, 0.0, float(img_w), float(img_h))
    return box_w_mm, box_h_mm, crop_box


def classify_dpi(dpi: float) -> QualityLevel:
    if dpi >= 150.0:
        return QualityLevel.GOOD
    if dpi >= 90.0:
        return QualityLevel.MEDIUM
    return QualityLevel.LOW


def slice_tile_image(
    image: Image.Image,
    plan: LayoutPlan,
    tile: TileRect,
    target_dpi: int = 200,
) -> Image.Image | None:
    """Recorta e redimensiona apenas a porção de imagem correspondente à folha informada."""
    if tile.content_width_mm <= EPS or tile.content_height_mm <= EPS:
        return None

    crop_l, crop_t, crop_r, crop_b = plan.crop_box_px
    crop_w_px = crop_r - crop_l
    crop_h_px = crop_b - crop_t

    u0 = tile.poster_x0_mm / plan.poster_width_mm
    v0 = tile.poster_y0_mm / plan.poster_height_mm
    u1 = tile.poster_x1_mm / plan.poster_width_mm
    v1 = tile.poster_y1_mm / plan.poster_height_mm

    src_x0 = crop_l + u0 * crop_w_px
    src_y0 = crop_t + v0 * crop_h_px
    src_x1 = crop_l + u1 * crop_w_px
    src_y1 = crop_t + v1 * crop_h_px

    # Limites inteiros para recorte rápido e preciso
    ix0 = max(0, min(image.width - 1, math.floor(src_x0)))
    iy0 = max(0, min(image.height - 1, math.floor(src_y0)))
    ix1 = max(ix0 + 1, min(image.width, math.ceil(src_x1)))
    iy1 = max(iy0 + 1, min(image.height, math.ceil(src_y1)))

    # Resolução alvo para o PDF (limitada para equilibrar nitidez e tamanho de arquivo)
    out_w = max(1, int(round((tile.content_width_mm / MM_PER_INCH) * target_dpi)))
    out_h = max(1, int(round((tile.content_height_mm / MM_PER_INCH) * target_dpi)))

    # Usar box exato com coordenadas float no resize evita erros de subpixel entre folhas vizinhas
    sub_box = (src_x0 - ix0, src_y0 - iy0, src_x1 - ix0, src_y1 - iy0)
    cropped = image.crop((ix0, iy0, ix1, iy1))
    return cropped.resize((out_w, out_h), resample=Image.Resampling.LANCZOS, box=sub_box)


def is_tile_effectively_blank(
    image: Image.Image,
    plan: LayoutPlan,
    tile: TileRect,
    white_threshold: int = 250,
) -> bool:
    """Verifica rapidamente (em baixa resolução) se uma folha não tem nenhum conteúdo visível."""
    if tile.content_width_mm <= EPS or tile.content_height_mm <= EPS:
        return True

    sample = slice_tile_image(image, plan, tile, target_dpi=18)
    if sample is None:
        return True
    rgb = sample.convert("RGB")
    extrema = rgb.getextrema()
    # Se todos os canais R, G, B têm mínimo >= white_threshold, a folha é toda branca
    return all(channel_min >= white_threshold for channel_min, _ in extrema)


def compute_layout(
    img_width_px: int,
    img_height_px: int,
    config: PosterConfig,
    image_for_blank_check: Image.Image | None = None,
) -> LayoutPlan:
    """Calcula a grade completa de folhas, proporções, sobreposições e DPI."""
    if img_width_px <= 0 or img_height_px <= 0:
        raise ValueError("Dimensões da imagem inválidas.")
    validate_config(config)

    page_w, page_h = get_page_size_mm(config)
    printable_w = page_w - 2.0 * config.margin_mm
    printable_h = page_h - 2.0 * config.margin_mm
    step_w = printable_w - config.overlap_mm
    step_h = printable_h - config.overlap_mm

    if config.sizing_mode == SizingMode.SHEETS:
        box_w_mm = _grid_span(config.target_cols, printable_w, step_w)
        box_h_mm = _grid_span(config.target_rows, printable_h, step_h)
        poster_w_mm, poster_h_mm, crop_box = _compute_crop_and_poster_size(
            img_width_px, img_height_px, box_w_mm, box_h_mm, config.fit_mode
        )
        if config.fit_mode == FitMode.KEEP_ASPECT:
            cols = _sheets_needed(poster_w_mm, printable_w, step_w)
            rows = _sheets_needed(poster_h_mm, printable_h, step_h)
        else:
            cols = config.target_cols
            rows = config.target_rows
    else:
        poster_w_mm, poster_h_mm, crop_box = _compute_crop_and_poster_size(
            img_width_px,
            img_height_px,
            config.target_width_mm,
            config.target_height_mm,
            config.fit_mode,
        )
        cols = _sheets_needed(poster_w_mm, printable_w, step_w)
        rows = _sheets_needed(poster_h_mm, printable_h, step_h)

    grid_w = _grid_span(cols, printable_w, step_w)
    grid_h = _grid_span(rows, printable_h, step_h)

    crop_w_px = crop_box[2] - crop_box[0]
    crop_h_px = crop_box[3] - crop_box[1]
    dpi_x = crop_w_px / (poster_w_mm / MM_PER_INCH)
    dpi_y = crop_h_px / (poster_h_mm / MM_PER_INCH)
    effective_dpi = min(dpi_x, dpi_y)
    quality = classify_dpi(effective_dpi)

    # Primeiro monta a grade sem o check de branco, depois aplica se solicitado
    raw_tiles: list[TileRect] = []
    for r in range(rows):
        gy0 = r * step_h
        gy1 = gy0 + printable_h
        for c in range(cols):
            gx0 = c * step_w
            gx1 = gx0 + printable_w

            px0 = max(0.0, gx0)
            py0 = max(0.0, gy0)
            px1 = min(poster_w_mm, gx1)
            py1 = min(poster_h_mm, gy1)

            if px1 < px0:
                px1 = px0
            if py1 < py0:
                py1 = py0

            raw_tiles.append(
                TileRect(
                    row=r,
                    col=c,
                    grid_x_mm=gx0,
                    grid_y_mm=gy0,
                    poster_x0_mm=px0,
                    poster_y0_mm=py0,
                    poster_x1_mm=px1,
                    poster_y1_mm=py1,
                    offset_in_printable_x_mm=px0 - gx0,
                    offset_in_printable_y_mm=py0 - gy0,
                    has_left_neighbor=c > 0,
                    has_right_neighbor=c < cols - 1,
                    has_top_neighbor=r > 0,
                    has_bottom_neighbor=r < rows - 1,
                    is_blank=False,
                )
            )

    preliminary_plan = LayoutPlan(
        image_width_px=img_width_px,
        image_height_px=img_height_px,
        crop_box_px=crop_box,
        page_width_mm=page_w,
        page_height_mm=page_h,
        printable_width_mm=printable_w,
        printable_height_mm=printable_h,
        margin_mm=config.margin_mm,
        overlap_mm=config.overlap_mm,
        step_width_mm=step_w,
        step_height_mm=step_h,
        poster_width_mm=poster_w_mm,
        poster_height_mm=poster_h_mm,
        cols=cols,
        rows=rows,
        grid_width_mm=grid_w,
        grid_height_mm=grid_h,
        effective_dpi=effective_dpi,
        quality_level=quality,
        tiles=tuple(raw_tiles),
    )

    if config.skip_blank_pages and image_for_blank_check is not None:
        checked_tiles: list[TileRect] = []
        for tile in raw_tiles:
            blank = is_tile_effectively_blank(image_for_blank_check, preliminary_plan, tile)
            if blank:
                checked_tiles.append(
                    TileRect(
                        row=tile.row,
                        col=tile.col,
                        grid_x_mm=tile.grid_x_mm,
                        grid_y_mm=tile.grid_y_mm,
                        poster_x0_mm=tile.poster_x0_mm,
                        poster_y0_mm=tile.poster_y0_mm,
                        poster_x1_mm=tile.poster_x1_mm,
                        poster_y1_mm=tile.poster_y1_mm,
                        offset_in_printable_x_mm=tile.offset_in_printable_x_mm,
                        offset_in_printable_y_mm=tile.offset_in_printable_y_mm,
                        has_left_neighbor=tile.has_left_neighbor,
                        has_right_neighbor=tile.has_right_neighbor,
                        has_top_neighbor=tile.has_top_neighbor,
                        has_bottom_neighbor=tile.has_bottom_neighbor,
                        is_blank=True,
                    )
                )
            else:
                checked_tiles.append(tile)
        return LayoutPlan(
            image_width_px=preliminary_plan.image_width_px,
            image_height_px=preliminary_plan.image_height_px,
            crop_box_px=preliminary_plan.crop_box_px,
            page_width_mm=preliminary_plan.page_width_mm,
            page_height_mm=preliminary_plan.page_height_mm,
            printable_width_mm=preliminary_plan.printable_width_mm,
            printable_height_mm=preliminary_plan.printable_height_mm,
            margin_mm=preliminary_plan.margin_mm,
            overlap_mm=preliminary_plan.overlap_mm,
            step_width_mm=preliminary_plan.step_width_mm,
            step_height_mm=preliminary_plan.step_height_mm,
            poster_width_mm=preliminary_plan.poster_width_mm,
            poster_height_mm=preliminary_plan.poster_height_mm,
            cols=preliminary_plan.cols,
            rows=preliminary_plan.rows,
            grid_width_mm=preliminary_plan.grid_width_mm,
            grid_height_mm=preliminary_plan.grid_height_mm,
            effective_dpi=preliminary_plan.effective_dpi,
            quality_level=preliminary_plan.quality_level,
            tiles=tuple(checked_tiles),
        )

    return preliminary_plan
