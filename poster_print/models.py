from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class PaperFormat(str, Enum):
    A4 = "A4"
    A3 = "A3"
    LETTER = "Carta"
    LEGAL = "Ofício"

    @property
    def size_mm(self) -> tuple[float, float]:
        """Retorna (largura_mm, altura_mm) em orientação vertical (retrato)."""
        sizes = {
            PaperFormat.A4: (210.0, 297.0),
            PaperFormat.A3: (297.0, 420.0),
            PaperFormat.LETTER: (215.9, 279.4),
            PaperFormat.LEGAL: (215.9, 355.6),
        }
        return sizes[self]


class Orientation(str, Enum):
    PORTRAIT = "Vertical"
    LANDSCAPE = "Horizontal"


class SizingMode(str, Enum):
    DIMENSIONS = "dimensions"
    SHEETS = "sheets"


class DimensionUnit(str, Enum):
    CM = "cm"
    M = "m"


class FitMode(str, Enum):
    KEEP_ASPECT = "Manter proporção"
    CROP_FILL = "Recortar / Preencher"
    STRETCH = "Esticar"


class QualityLevel(str, Enum):
    GOOD = "Excelente"
    MEDIUM = "Aceitável"
    LOW = "Baixa"


@dataclass(frozen=True)
class PosterConfig:
    paper: PaperFormat = PaperFormat.A4
    orientation: Orientation = Orientation.PORTRAIT
    sizing_mode: SizingMode = SizingMode.DIMENSIONS
    unit: DimensionUnit = DimensionUnit.CM
    # Usado quando sizing_mode == DIMENSIONS (sempre armazenado em mm)
    target_width_mm: float = 1000.0
    target_height_mm: float = 1800.0
    # Usado quando sizing_mode == SHEETS
    target_cols: int = 4
    target_rows: int = 5
    fit_mode: FitMode = FitMode.KEEP_ASPECT
    margin_mm: float = 10.0
    overlap_mm: float = 10.0
    draw_cut_marks: bool = True
    draw_labels: bool = True
    include_assembly_map: bool = True
    skip_blank_pages: bool = False
    render_dpi: int = 200


@dataclass(frozen=True)
class TileRect:
    """Descreve uma folha da grade e a porção exata do pôster que ela contém."""

    row: int  # 0-based
    col: int  # 0-based
    # Coordenadas da janela desta folha no espaço do pôster (em mm)
    grid_x_mm: float
    grid_y_mm: float
    # Porção real da imagem (interseção com [0, poster_w_mm] x [0, poster_h_mm]) em mm
    poster_x0_mm: float
    poster_y0_mm: float
    poster_x1_mm: float
    poster_y1_mm: float
    # Deslocamento onde essa fatia começa dentro da área imprimível da folha (em mm)
    offset_in_printable_x_mm: float
    offset_in_printable_y_mm: float
    # Flags de vizinhança para indicar abas de sobreposição
    has_left_neighbor: bool
    has_right_neighbor: bool
    has_top_neighbor: bool
    has_bottom_neighbor: bool
    is_blank: bool = False

    @property
    def label(self) -> str:
        return f"L{self.row + 1} · C{self.col + 1}"

    @property
    def content_width_mm(self) -> float:
        return max(0.0, self.poster_x1_mm - self.poster_x0_mm)

    @property
    def content_height_mm(self) -> float:
        return max(0.0, self.poster_y1_mm - self.poster_y0_mm)


@dataclass(frozen=True)
class LayoutPlan:
    # Imagem original e região de recorte (em pixels, no sistema da imagem original)
    image_width_px: int
    image_height_px: int
    crop_box_px: tuple[float, float, float, float]  # (left, top, right, bottom)
    # Folha física
    page_width_mm: float
    page_height_mm: float
    printable_width_mm: float
    printable_height_mm: float
    margin_mm: float
    overlap_mm: float
    step_width_mm: float
    step_height_mm: float
    # Pôster final e grade
    poster_width_mm: float
    poster_height_mm: float
    cols: int
    rows: int
    grid_width_mm: float
    grid_height_mm: float
    # Qualidade estimada
    effective_dpi: float
    quality_level: QualityLevel
    # Lista completa de células da grade (em ordem linha por linha)
    tiles: tuple[TileRect, ...]

    @property
    def total_tiles(self) -> int:
        return len(self.tiles)

    @property
    def blank_tiles(self) -> int:
        return sum(1 for t in self.tiles if t.is_blank)

    @property
    def printable_tiles(self) -> tuple[TileRect, ...]:
        return tuple(t for t in self.tiles if not t.is_blank)
