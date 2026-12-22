from __future__ import annotations

import os
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageTk

from . import APP_NAME, __version__
from .layout import compute_layout, load_image_rgb
from .models import (
    DimensionUnit,
    FitMode,
    LayoutPlan,
    Orientation,
    PaperFormat,
    PosterConfig,
    QualityLevel,
    SizingMode,
)
from .pdf_exporter import export_poster_pdf
from .updater import (
    UpdateInfo,
    apply_windows_exe_update,
    check_for_updates,
    download_update,
    is_frozen_executable,
)

# Paleta clara minimalista inspirada na referência
BG_APP = "#F3F7FD"
BG_CARD = "#FFFFFF"
BG_INPUT = "#F7F9FD"
BG_CANVAS = "#F8FAFE"
BORDER_SUBTLE = "#E2E9F5"
BORDER_INPUT = "#DCE5F2"
TEXT_NAVY = "#1E2460"
TEXT_BODY = "#334155"
TEXT_MUTED = "#64748B"
BLUE_PRIMARY = "#0B95F8"
BLUE_HOVER = "#0284E8"
BLUE_SOFT = "#EAF4FF"
PURPLE_END = "#6D63FF"
SUCCESS_TEXT = "#15803D"
WARNING_TEXT = "#B45309"
DANGER_TEXT = "#DC2626"


def _parse_float(raw: str) -> float | None:
    text = raw.strip().replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _parse_int(raw: str) -> int | None:
    text = raw.strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def _fmt_br(value: float, decimals: int = 1) -> str:
    return f"{value:.{decimals}f}".replace(".", ",")


def _make_pill_gradient_image(
    width: int,
    height: int,
    start_rgb: tuple[int, int, int],
    end_rgb: tuple[int, int, int],
    radius: int,
) -> Image.Image:
    """Cria uma imagem RGBA em pílula com gradiente horizontal suave (2x supersampling)."""
    scale = 2
    w, h, r = width * scale, height * scale, radius * scale
    grad = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = grad.load()
    for x in range(w):
        t = x / max(1, w - 1)
        cr = int(start_rgb[0] + (end_rgb[0] - start_rgb[0]) * t)
        cg = int(start_rgb[1] + (end_rgb[1] - start_rgb[1]) * t)
        cb = int(start_rgb[2] + (end_rgb[2] - start_rgb[2]) * t)
        for y in range(h):
            px[x, y] = (cr, cg, cb, 255)

    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=255)
    grad.putalpha(mask)
    return grad.resize((width, height), Image.Resampling.LANCZOS)


class GradientPillButton(tk.Canvas):
    """Botão pílula com gradiente azul → roxo no estilo moderno da referência."""

    def __init__(
        self,
        master,
        text: str,
        command=None,
        height: int = 48,
        bg_color: str = BG_CARD,
    ) -> None:
        super().__init__(
            master,
            height=height,
            bg=bg_color,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self._text = text
        self._command = command
        self._height = height
        self._state = "normal"
        self._hovered = False
        self._photo: ImageTk.PhotoImage | None = None
        self._last_size = (0, 0)

        self.bind("<Configure>", lambda _: self._redraw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)

    def configure_button(
        self, text: str | None = None, state: str | None = None
    ) -> None:
        if text is not None:
            self._text = text
        if state is not None:
            self._state = state
            self.configure(cursor="hand2" if state == "normal" else "arrow")
        self._redraw(force=True)

    def _on_enter(self, _event) -> None:
        if self._state == "normal":
            self._hovered = True
            self._redraw(force=True)

    def _on_leave(self, _event) -> None:
        if self._hovered:
            self._hovered = False
            self._redraw(force=True)

    def _on_click(self, _event) -> None:
        if self._state == "normal" and self._command:
            self._command()

    def _redraw(self, force: bool = False) -> None:
        w = max(self.winfo_width(), 220)
        h = self._height
        if not force and (w, h) == self._last_size:
            return
        self._last_size = (w, h)

        if self._state != "normal":
            start_rgb, end_rgb = (182, 204, 232), (197, 203, 232)
            text_color = "#FFFFFF"
        elif self._hovered:
            start_rgb, end_rgb = (4, 132, 232), (96, 86, 240)
            text_color = "#FFFFFF"
        else:
            start_rgb, end_rgb = (11, 152, 250), (112, 102, 255)
            text_color = "#FFFFFF"

        img = _make_pill_gradient_image(w, h, start_rgb, end_rgb, radius=h // 2)
        self._photo = ImageTk.PhotoImage(img)
        self.delete("all")
        self.create_image(0, 0, image=self._photo, anchor="nw")
        self.create_text(
            w / 2,
            h / 2,
            text=self._text,
            fill=text_color,
            font=("Segoe UI", 12, "bold"),
        )


class PosterPrintApp(ctk.CTk):
    def __init__(self, auto_check_updates: bool = True) -> None:
        super().__init__()
        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme("blue")

        self.title(f"{APP_NAME} v{__version__} — Impressão de Imagens em Pôster")
        self.geometry("1180x760")
        self.minsize(960, 650)
        self.configure(fg_color=BG_APP)
        self._apply_window_icon()

        # Estado da imagem e layout
        self.image_path: Path | None = None
        self.full_image: Image.Image | None = None
        self.preview_source: Image.Image | None = None
        self.current_plan: LayoutPlan | None = None
        self._canvas_photo: ImageTk.PhotoImage | None = None
        self._preview_job: str | None = None
        self._syncing_fields = False
        self._is_exporting = False
        self._is_updating = False
        self._advanced_open = False
        self._last_edited_dim: str = "width"

        # Variáveis de controle (mantendo compatibilidade total com testes e layout)
        self.var_sizing_mode = tk.StringVar(value="Por Medidas")
        self.var_unit = tk.StringVar(value=DimensionUnit.CM.value)
        self.var_width = tk.StringVar(value="100,0")
        self.var_height = tk.StringVar(value="180,0")
        self.var_cols = tk.StringVar(value="4")
        self.var_rows = tk.StringVar(value="5")
        self.var_fit_mode = tk.StringVar(value=FitMode.KEEP_ASPECT.value)
        self.var_keep_aspect = tk.BooleanVar(value=True)
        self.var_unlocked_fit = tk.StringVar(value=FitMode.CROP_FILL.value)

        self.var_paper = tk.StringVar(value=PaperFormat.A4.value)
        self.var_orientation = tk.StringVar(value=Orientation.PORTRAIT.value)
        self.var_margin = tk.StringVar(value="10")
        self.var_overlap = tk.StringVar(value="10")

        self.var_cut_marks = tk.BooleanVar(value=True)
        self.var_labels = tk.BooleanVar(value=True)
        self.var_assembly_map = tk.BooleanVar(value=True)
        self.var_skip_blank = tk.BooleanVar(value=False)

        self._build_ui()
        self._bind_events()
        self._update_sizing_visibility()
        self._update_fit_visibility()
        self._render_empty_canvas()

        if auto_check_updates:
            self.after(1500, lambda: self._check_updates_async(manual=False))

    def _apply_window_icon(self) -> None:
        base_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
        icon_path = base_dir / "assets" / "icon.ico"
        if icon_path.exists():
            try:
                self.iconbitmap(str(icon_path))
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Construção da interface (Estilo Claro Minimalista — 2 Colunas)
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # ---- Painel Esquerdo (Card branco limpo no estilo da foto) ----
        left_shell = ctk.CTkFrame(
            self,
            width=400,
            corner_radius=20,
            fg_color=BG_CARD,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        left_shell.grid(row=0, column=0, sticky="nsew", padx=(18, 10), pady=18)
        left_shell.grid_propagate(False)
        left_shell.grid_rowconfigure(1, weight=1)
        left_shell.grid_columnconfigure(0, weight=1)

        # Cabeçalho limpo
        header = ctk.CTkFrame(left_shell, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=22, pady=(20, 8))

        title_row = ctk.CTkFrame(header, fg_color="transparent")
        title_row.pack(fill="x")
        ctk.CTkLabel(
            title_row,
            text=APP_NAME,
            font=ctk.CTkFont(family="Segoe UI", size=22, weight="bold"),
            text_color=TEXT_NAVY,
        ).pack(side="left")
        ctk.CTkLabel(
            title_row,
            text=f"v{__version__}",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=BLUE_PRIMARY,
            fg_color=BLUE_SOFT,
            corner_radius=8,
            padx=7,
            pady=2,
        ).pack(side="left", padx=(8, 0), pady=(2, 0))

        self.btn_check_update = ctk.CTkButton(
            title_row,
            text="Atualizar",
            width=76,
            height=26,
            corner_radius=13,
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            fg_color=BG_INPUT,
            hover_color="#E6EFFB",
            text_color=TEXT_NAVY,
            border_width=1,
            border_color=BORDER_INPUT,
            command=lambda: self._check_updates_async(manual=True),
        )
        self.btn_check_update.pack(side="right")

        ctk.CTkLabel(
            header,
            text="Defina o tamanho do pôster e gere o PDF pronto para imprimir",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", pady=(3, 0))

        # Área rolável interna dos controles
        scroll = ctk.CTkScrollableFrame(
            left_shell,
            fg_color="transparent",
            scrollbar_button_color="#CBD5E1",
            scrollbar_button_hover_color="#94A3B8",
        )
        scroll.grid(row=1, column=0, sticky="nsew", padx=12, pady=(4, 4))
        scroll.grid_columnconfigure(0, weight=1)

        # 1) Seletor de imagem limpo
        img_box = ctk.CTkFrame(
            scroll,
            fg_color=BG_INPUT,
            corner_radius=14,
            border_width=1,
            border_color=BORDER_INPUT,
        )
        img_box.pack(fill="x", padx=8, pady=(4, 14))

        img_row = ctk.CTkFrame(img_box, fg_color="transparent")
        img_row.pack(fill="x", padx=12, pady=10)
        self.lbl_image_info = ctk.CTkLabel(
            img_row,
            text="Nenhuma imagem selecionada",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_MUTED,
            justify="left",
            wraplength=200,
        )
        self.lbl_image_info.pack(side="left", fill="x", expand=True)

        self.btn_open = ctk.CTkButton(
            img_row,
            text="Escolher...",
            width=96,
            height=34,
            corner_radius=17,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            fg_color=BLUE_SOFT,
            hover_color="#D6EBFF",
            text_color=BLUE_PRIMARY,
            command=self._choose_image,
        )
        self.btn_open.pack(side="right", padx=(8, 0))

        # 2) Abas em pílula: Por Medidas | Por Folhas (igual ao "By Size | By Percentage")
        tabs_wrap = ctk.CTkFrame(
            scroll,
            fg_color=BG_INPUT,
            corner_radius=14,
            border_width=1,
            border_color=BORDER_INPUT,
        )
        tabs_wrap.pack(fill="x", padx=8, pady=(0, 14))
        tabs_wrap.grid_columnconfigure((0, 1), weight=1)

        self.btn_tab_dims = ctk.CTkButton(
            tabs_wrap,
            text="Por Medidas",
            height=38,
            corner_radius=11,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=lambda: self._select_sizing_mode("Por Medidas"),
        )
        self.btn_tab_dims.grid(row=0, column=0, sticky="ew", padx=4, pady=4)

        self.btn_tab_sheets = ctk.CTkButton(
            tabs_wrap,
            text="Por Folhas",
            height=38,
            corner_radius=11,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=lambda: self._select_sizing_mode("Por Folhas"),
        )
        self.btn_tab_sheets.grid(row=0, column=1, sticky="ew", padx=4, pady=4)

        # Container dinâmico de tamanho (Medidas ou Folhas)
        self.size_container = ctk.CTkFrame(scroll, fg_color="transparent")
        self.size_container.pack(fill="x", padx=8, pady=(0, 6))

        # Sub-frame: Por Medidas (Largura + [cm/m], Altura + [cm/m] — igual à foto!)
        self.frame_dims = ctk.CTkFrame(self.size_container, fg_color="transparent")

        ctk.CTkLabel(
            self.frame_dims,
            text="Largura",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_NAVY,
        ).pack(anchor="w", pady=(0, 4))

        row_w = ctk.CTkFrame(self.frame_dims, fg_color="transparent")
        row_w.pack(fill="x", pady=(0, 10))
        row_w.grid_columnconfigure(0, weight=1)

        self.entry_width = ctk.CTkEntry(
            row_w,
            textvariable=self.var_width,
            height=42,
            corner_radius=12,
            fg_color=BG_INPUT,
            border_color=BORDER_INPUT,
            text_color=TEXT_NAVY,
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
        )
        self.entry_width.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self.opt_unit_w = ctk.CTkOptionMenu(
            row_w,
            values=[DimensionUnit.CM.value, DimensionUnit.M.value],
            variable=self.var_unit,
            width=82,
            height=42,
            corner_radius=12,
            fg_color=BG_INPUT,
            button_color=BG_INPUT,
            button_hover_color="#E6EFFB",
            text_color=TEXT_NAVY,
            dropdown_fg_color=BG_CARD,
            dropdown_text_color=TEXT_NAVY,
            dropdown_hover_color=BLUE_SOFT,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=self._on_unit_changed,
        )
        self.opt_unit_w.grid(row=0, column=1)

        ctk.CTkLabel(
            self.frame_dims,
            text="Altura",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_NAVY,
        ).pack(anchor="w", pady=(0, 4))

        row_h = ctk.CTkFrame(self.frame_dims, fg_color="transparent")
        row_h.pack(fill="x", pady=(0, 8))
        row_h.grid_columnconfigure(0, weight=1)

        self.entry_height = ctk.CTkEntry(
            row_h,
            textvariable=self.var_height,
            height=42,
            corner_radius=12,
            fg_color=BG_INPUT,
            border_color=BORDER_INPUT,
            text_color=TEXT_NAVY,
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
        )
        self.entry_height.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self.opt_unit_h = ctk.CTkOptionMenu(
            row_h,
            values=[DimensionUnit.CM.value, DimensionUnit.M.value],
            variable=self.var_unit,
            width=82,
            height=42,
            corner_radius=12,
            fg_color=BG_INPUT,
            button_color=BG_INPUT,
            button_hover_color="#E6EFFB",
            text_color=TEXT_NAVY,
            dropdown_fg_color=BG_CARD,
            dropdown_text_color=TEXT_NAVY,
            dropdown_hover_color=BLUE_SOFT,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=self._on_unit_changed,
        )
        self.opt_unit_h.grid(row=0, column=1)

        # Sub-frame: Por Folhas (Colunas × Linhas)
        self.frame_sheets = ctk.CTkFrame(self.size_container, fg_color="transparent")
        sheets_grid = ctk.CTkFrame(self.frame_sheets, fg_color="transparent")
        sheets_grid.pack(fill="x", pady=(0, 8))
        sheets_grid.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(
            sheets_grid,
            text="Colunas (largura)",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_NAVY,
        ).grid(row=0, column=0, sticky="w", padx=(0, 6), pady=(0, 4))
        ctk.CTkLabel(
            sheets_grid,
            text="Linhas (altura)",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_NAVY,
        ).grid(row=0, column=1, sticky="w", padx=(6, 0), pady=(0, 4))

        self._make_stepper(sheets_grid, self.var_cols, self._schedule_update).grid(
            row=1, column=0, sticky="ew", padx=(0, 6)
        )
        self._make_stepper(sheets_grid, self.var_rows, self._schedule_update).grid(
            row=1, column=1, sticky="ew", padx=(6, 0)
        )

        # 3) Switch "Manter proporção" (igual ao "Maintain Aspect Ratio")
        aspect_row = ctk.CTkFrame(scroll, fg_color="transparent")
        aspect_row.pack(fill="x", padx=8, pady=(6, 6))
        ctk.CTkLabel(
            aspect_row,
            text="Manter proporção",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            text_color=TEXT_NAVY,
        ).pack(side="left")

        self.switch_aspect = ctk.CTkSwitch(
            aspect_row,
            text="",
            variable=self.var_keep_aspect,
            width=46,
            progress_color=BLUE_PRIMARY,
            button_color="#FFFFFF",
            button_hover_color="#F8FAFC",
            fg_color="#CBD5E1",
            command=self._on_aspect_switch_toggled,
        )
        self.switch_aspect.pack(side="right")

        # Quando "Manter proporção" está desligado, mostra escolha Recortar vs Esticar
        self.frame_unlocked_fit = ctk.CTkFrame(scroll, fg_color="transparent")
        self.seg_unlocked_fit = ctk.CTkSegmentedButton(
            self.frame_unlocked_fit,
            values=[FitMode.CROP_FILL.value, FitMode.STRETCH.value],
            variable=self.var_unlocked_fit,
            height=34,
            corner_radius=10,
            fg_color=BG_INPUT,
            selected_color=BLUE_PRIMARY,
            selected_hover_color=BLUE_HOVER,
            unselected_color=BG_INPUT,
            unselected_hover_color="#E6EFFB",
            text_color=TEXT_NAVY,
            text_color_disabled=TEXT_MUTED,
            command=self._on_unlocked_fit_changed,
        )
        self.seg_unlocked_fit.pack(fill="x", pady=(0, 8))

        # 4) Papel e Orientação (estilo limpo igual ao "Output Format")
        paper_label_row = ctk.CTkFrame(scroll, fg_color="transparent")
        paper_label_row.pack(fill="x", padx=8, pady=(8, 4))
        paper_label_row.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkLabel(
            paper_label_row,
            text="Papel",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_NAVY,
        ).grid(row=0, column=0, sticky="w", padx=(0, 6))
        ctk.CTkLabel(
            paper_label_row,
            text="Orientação da folha",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color=TEXT_NAVY,
        ).grid(row=0, column=1, sticky="w", padx=(6, 0))

        paper_ctrl_row = ctk.CTkFrame(scroll, fg_color="transparent")
        paper_ctrl_row.pack(fill="x", padx=8, pady=(0, 12))
        paper_ctrl_row.grid_columnconfigure(0, weight=1)
        paper_ctrl_row.grid_columnconfigure(1, weight=1)

        self.opt_paper = ctk.CTkOptionMenu(
            paper_ctrl_row,
            values=[p.value for p in PaperFormat],
            variable=self.var_paper,
            height=40,
            corner_radius=12,
            fg_color=BG_INPUT,
            button_color=BG_INPUT,
            button_hover_color="#E6EFFB",
            text_color=TEXT_NAVY,
            dropdown_fg_color=BG_CARD,
            dropdown_text_color=TEXT_NAVY,
            dropdown_hover_color=BLUE_SOFT,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=lambda _: self._schedule_update(),
        )
        self.opt_paper.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.seg_orient = ctk.CTkSegmentedButton(
            paper_ctrl_row,
            values=[Orientation.PORTRAIT.value, Orientation.LANDSCAPE.value],
            variable=self.var_orientation,
            height=40,
            corner_radius=12,
            fg_color=BG_INPUT,
            selected_color=BLUE_PRIMARY,
            selected_hover_color=BLUE_HOVER,
            unselected_color=BG_INPUT,
            unselected_hover_color="#E6EFFB",
            text_color=TEXT_NAVY,
            command=lambda _: self._schedule_update(),
        )
        self.seg_orient.grid(row=0, column=1, sticky="ew", padx=(6, 0))

        # 5) Gaveta expansível: Opções avançadas (recolhida por padrão!)
        self.btn_advanced_toggle = ctk.CTkButton(
            scroll,
            text="⚙  Opções avançadas (corte e colagem)  ▾",
            height=36,
            corner_radius=12,
            anchor="w",
            fg_color=BG_INPUT,
            hover_color="#E8F0FC",
            text_color=TEXT_BODY,
            border_width=1,
            border_color=BORDER_INPUT,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._toggle_advanced,
        )
        self.btn_advanced_toggle.pack(fill="x", padx=8, pady=(4, 6))

        self.frame_advanced = ctk.CTkFrame(
            scroll,
            fg_color=BG_INPUT,
            corner_radius=14,
            border_width=1,
            border_color=BORDER_INPUT,
        )
        # Conteúdo interno da gaveta avançada
        mo_row = ctk.CTkFrame(self.frame_advanced, fg_color="transparent")
        mo_row.pack(fill="x", padx=12, pady=(12, 8))
        mo_row.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(
            mo_row,
            text="Margem (mm)",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_MUTED,
        ).grid(row=0, column=0, sticky="w", padx=(0, 6))
        ctk.CTkLabel(
            mo_row,
            text="Sobreposição / aba (mm)",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_MUTED,
        ).grid(row=0, column=1, sticky="w", padx=(6, 0))

        self.entry_margin = ctk.CTkEntry(
            mo_row,
            textvariable=self.var_margin,
            height=34,
            corner_radius=10,
            justify="center",
            fg_color=BG_CARD,
            border_color=BORDER_INPUT,
            text_color=TEXT_NAVY,
        )
        self.entry_margin.grid(row=1, column=0, sticky="ew", padx=(0, 6), pady=(3, 0))

        self.entry_overlap = ctk.CTkEntry(
            mo_row,
            textvariable=self.var_overlap,
            height=34,
            corner_radius=10,
            justify="center",
            fg_color=BG_CARD,
            border_color=BORDER_INPUT,
            text_color=TEXT_NAVY,
        )
        self.entry_overlap.grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=(3, 0))

        for label_txt, var in [
            ("Marcas de corte e guias de sobreposição", self.var_cut_marks),
            ("Numeração das folhas (L1 · C2)", self.var_labels),
            ("Incluir mapa de montagem (1ª página)", self.var_assembly_map),
            ("Ignorar páginas totalmente em branco", self.var_skip_blank),
        ]:
            ctk.CTkCheckBox(
                self.frame_advanced,
                text=label_txt,
                variable=var,
                font=ctk.CTkFont(family="Segoe UI", size=12),
                text_color=TEXT_BODY,
                fg_color=BLUE_PRIMARY,
                hover_color=BLUE_HOVER,
                border_color="#94A3B8",
                checkbox_width=18,
                checkbox_height=18,
                command=self._schedule_update,
            ).pack(anchor="w", padx=12, pady=4)
        ctk.CTkFrame(self.frame_advanced, height=8, fg_color="transparent").pack()

        # Rodapé fixo do painel esquerdo: erro, progresso e botão gradiente pílula
        export_box = ctk.CTkFrame(left_shell, fg_color=BG_CARD)
        export_box.grid(row=2, column=0, sticky="ew", padx=20, pady=(4, 18))

        self.lbl_error = ctk.CTkLabel(
            export_box,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=DANGER_TEXT,
            wraplength=350,
            justify="left",
        )
        self.lbl_error.pack(anchor="w", pady=(0, 4))

        self.progress_bar = ctk.CTkProgressBar(
            export_box, height=6, progress_color=BLUE_PRIMARY, fg_color="#E2E8F0"
        )
        self.progress_bar.set(0)
        self.progress_bar.pack(fill="x", pady=(0, 4))
        self.progress_bar.pack_forget()

        self.lbl_status = ctk.CTkLabel(
            export_box,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_MUTED,
        )
        self.lbl_status.pack(anchor="w", pady=(0, 4))
        self.lbl_status.pack_forget()

        self.btn_export = GradientPillButton(
            export_box,
            text="Gerar PDF do Pôster",
            command=self._export_pdf,
            height=48,
            bg_color=BG_CARD,
        )
        self.btn_export.configure_button(state="disabled")
        self.btn_export.pack(fill="x")

        # ---- Painel Direito (Cards de Resumo + Preview Grande) ----
        main_area = ctk.CTkFrame(self, fg_color="transparent")
        main_area.grid(row=0, column=1, sticky="nsew", padx=(8, 18), pady=18)
        main_area.grid_rowconfigure(1, weight=1)
        main_area.grid_columnconfigure(0, weight=1)

        cards_row = ctk.CTkFrame(main_area, fg_color="transparent")
        cards_row.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        cards_row.grid_columnconfigure((0, 1, 2), weight=1)

        self.card_size_val, self.card_size_sub = self._make_stat_card(
            cards_row, 0, "TAMANHO FINAL", "—", "Escolha uma imagem"
        )
        self.card_sheets_val, self.card_sheets_sub = self._make_stat_card(
            cards_row, 1, "FOLHAS", "—", "A4 Vertical"
        )
        self.card_dpi_val, self.card_dpi_sub = self._make_stat_card(
            cards_row, 2, "QUALIDADE (DPI)", "—", "Aguardando imagem"
        )

        # Card branco do preview
        canvas_card = ctk.CTkFrame(
            main_area,
            fg_color=BG_CARD,
            corner_radius=20,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        canvas_card.grid(row=1, column=0, sticky="nsew")
        canvas_card.grid_rowconfigure(0, weight=1)
        canvas_card.grid_columnconfigure(0, weight=1)

        self.preview_canvas = tk.Canvas(
            canvas_card,
            bg=BG_CANVAS,
            highlightthickness=0,
            bd=0,
        )
        self.preview_canvas.grid(row=0, column=0, sticky="nsew", padx=14, pady=14)
        self.preview_canvas.bind("<Button-1>", self._on_canvas_clicked)

        tip = ctk.CTkLabel(
            main_area,
            text=(
                "Dica: ao imprimir o PDF gerado, selecione 'Tamanho Real' / 'Escala 100%' "
                "(desmarque 'Ajustar à página') para sair nas medidas exatas."
            ),
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_MUTED,
        )
        tip.grid(row=2, column=0, sticky="w", pady=(10, 0))

    def _make_stat_card(
        self, parent: ctk.CTkFrame, col: int, title: str, value: str, subtitle: str
    ) -> tuple[ctk.CTkLabel, ctk.CTkLabel]:
        pad_left = 0 if col == 0 else 6
        pad_right = 0 if col == 2 else 6
        card = ctk.CTkFrame(
            parent,
            fg_color=BG_CARD,
            corner_radius=16,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        card.grid(row=0, column=col, sticky="ew", padx=(pad_left, pad_right))
        ctk.CTkLabel(
            card,
            text=title,
            font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", padx=16, pady=(11, 2))
        lbl_val = ctk.CTkLabel(
            card,
            text=value,
            font=ctk.CTkFont(family="Segoe UI", size=18, weight="bold"),
            text_color=TEXT_NAVY,
        )
        lbl_val.pack(anchor="w", padx=16)
        lbl_sub = ctk.CTkLabel(
            card,
            text=subtitle,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_MUTED,
        )
        lbl_sub.pack(anchor="w", padx=16, pady=(1, 11))
        return lbl_val, lbl_sub

    def _make_stepper(
        self, parent: ctk.CTkFrame, var: tk.StringVar, delta_cb
    ) -> ctk.CTkFrame:
        box = ctk.CTkFrame(parent, fg_color="transparent")
        box.grid_columnconfigure(1, weight=1)

        def step(delta: int) -> None:
            cur = _parse_int(var.get()) or 1
            nxt = max(1, min(50, cur + delta))
            var.set(str(nxt))
            delta_cb()

        ctk.CTkButton(
            box,
            text="−",
            width=36,
            height=40,
            corner_radius=11,
            fg_color=BG_INPUT,
            hover_color="#E2ECF9",
            text_color=TEXT_NAVY,
            border_width=1,
            border_color=BORDER_INPUT,
            font=ctk.CTkFont(size=16, weight="bold"),
            command=lambda: step(-1),
        ).grid(row=0, column=0, padx=(0, 5))

        ctk.CTkEntry(
            box,
            textvariable=var,
            height=40,
            corner_radius=11,
            justify="center",
            fg_color=BG_INPUT,
            border_color=BORDER_INPUT,
            text_color=TEXT_NAVY,
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
        ).grid(row=0, column=1, sticky="ew")

        ctk.CTkButton(
            box,
            text="+",
            width=36,
            height=40,
            corner_radius=11,
            fg_color=BG_INPUT,
            hover_color="#E2ECF9",
            text_color=TEXT_NAVY,
            border_width=1,
            border_color=BORDER_INPUT,
            font=ctk.CTkFont(size=16, weight="bold"),
            command=lambda: step(1),
        ).grid(row=0, column=2, padx=(5, 0))
        return box

    def _bind_events(self) -> None:
        self.entry_width.bind("<KeyRelease>", lambda _: self._on_dim_typed("width"))
        self.entry_height.bind("<KeyRelease>", lambda _: self._on_dim_typed("height"))
        self.entry_margin.bind("<KeyRelease>", lambda _: self._schedule_update())
        self.entry_overlap.bind("<KeyRelease>", lambda _: self._schedule_update())
        self.var_cols.trace_add("write", lambda *_: self._schedule_update())
        self.var_rows.trace_add("write", lambda *_: self._schedule_update())
        self.preview_canvas.bind("<Configure>", lambda _: self._schedule_update(delay_ms=40))

    # ------------------------------------------------------------------
    # Eventos e sincronização de campos
    # ------------------------------------------------------------------
    def _on_canvas_clicked(self, _event) -> None:
        if self.full_image is None:
            self._choose_image()

    def _choose_image(self) -> None:
        file_path = filedialog.askopenfilename(
            title="Selecione a imagem para o pôster",
            filetypes=[
                ("Imagens", "*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff"),
                ("Todos os arquivos", "*.*"),
            ],
        )
        if not file_path:
            return
        try:
            img = load_image_rgb(file_path)
        except Exception as exc:
            messagebox.showerror("Erro ao abrir imagem", f"Não foi possível ler a imagem:\n{exc}")
            return

        self.image_path = Path(file_path)
        self.full_image = img
        self.preview_source = img.copy()
        self.preview_source.thumbnail((1400, 1400), Image.Resampling.LANCZOS)

        self.lbl_image_info.configure(
            text=f"{self.image_path.name}\n{img.width} × {img.height} px",
            text_color=TEXT_NAVY,
        )

        if self.var_fit_mode.get() == FitMode.KEEP_ASPECT.value:
            self._sync_aspect_from("width")

        self._update_layout_and_preview()

    def _select_sizing_mode(self, mode: str) -> None:
        self.var_sizing_mode.set(mode)
        self._update_sizing_visibility()
        self._schedule_update()

    def _update_sizing_visibility(self) -> None:
        is_dims = self.var_sizing_mode.get() == "Por Medidas"
        if is_dims:
            self.btn_tab_dims.configure(
                fg_color=BLUE_PRIMARY, hover_color=BLUE_HOVER, text_color="#FFFFFF"
            )
            self.btn_tab_sheets.configure(
                fg_color="transparent", hover_color="#E6EFFB", text_color=TEXT_NAVY
            )
            self.frame_sheets.pack_forget()
            self.frame_dims.pack(fill="x")
        else:
            self.btn_tab_sheets.configure(
                fg_color=BLUE_PRIMARY, hover_color=BLUE_HOVER, text_color="#FFFFFF"
            )
            self.btn_tab_dims.configure(
                fg_color="transparent", hover_color="#E6EFFB", text_color=TEXT_NAVY
            )
            self.frame_dims.pack_forget()
            self.frame_sheets.pack(fill="x")

    def _on_aspect_switch_toggled(self) -> None:
        if self.var_keep_aspect.get():
            self.var_fit_mode.set(FitMode.KEEP_ASPECT.value)
            if self.full_image is not None:
                self._sync_aspect_from(self._last_edited_dim)
        else:
            self.var_fit_mode.set(self.var_unlocked_fit.get())
        self._update_fit_visibility()
        self._schedule_update()

    def _on_unlocked_fit_changed(self, value: str) -> None:
        self.var_unlocked_fit.set(value)
        if not self.var_keep_aspect.get():
            self.var_fit_mode.set(value)
        self._schedule_update()

    def _update_fit_visibility(self) -> None:
        if self.var_keep_aspect.get():
            self.frame_unlocked_fit.pack_forget()
        else:
            self.frame_unlocked_fit.pack(
                fill="x", padx=8, pady=(0, 4), after=self.switch_aspect.master
            )

    def _toggle_advanced(self) -> None:
        self._advanced_open = not self._advanced_open
        if self._advanced_open:
            self.btn_advanced_toggle.configure(
                text="⚙  Opções avançadas (corte e colagem)  ▴"
            )
            self.frame_advanced.pack(
                fill="x", padx=8, pady=(0, 10), after=self.btn_advanced_toggle
            )
        else:
            self.btn_advanced_toggle.configure(
                text="⚙  Opções avançadas (corte e colagem)  ▾"
            )
            self.frame_advanced.pack_forget()

    def _on_unit_changed(self, new_unit: str) -> None:
        """Converte valores digitados ao alternar entre cm e m."""
        self._syncing_fields = True
        try:
            w = _parse_float(self.var_width.get())
            h = _parse_float(self.var_height.get())
            if new_unit == DimensionUnit.M.value:
                if w is not None:
                    self.var_width.set(_fmt_br(w / 100.0, 2))
                if h is not None:
                    self.var_height.set(_fmt_br(h / 100.0, 2))
            else:
                if w is not None:
                    self.var_width.set(_fmt_br(w * 100.0, 1))
                if h is not None:
                    self.var_height.set(_fmt_br(h * 100.0, 1))
        finally:
            self._syncing_fields = False
        self._schedule_update()

    def _on_dim_typed(self, which: str) -> None:
        if self._syncing_fields:
            return
        self._last_edited_dim = which
        if self.var_fit_mode.get() == FitMode.KEEP_ASPECT.value and self.full_image is not None:
            self._sync_aspect_from(which)
        self._schedule_update()

    def _sync_aspect_from(self, source: str) -> None:
        if self.full_image is None:
            return
        aspect = self.full_image.width / self.full_image.height
        decimals = 2 if self.var_unit.get() == DimensionUnit.M.value else 1

        self._syncing_fields = True
        try:
            if source == "width":
                w = _parse_float(self.var_width.get())
                if w is not None and w > 0:
                    self.var_height.set(_fmt_br(w / aspect, decimals))
            else:
                h = _parse_float(self.var_height.get())
                if h is not None and h > 0:
                    self.var_width.set(_fmt_br(h * aspect, decimals))
        finally:
            self._syncing_fields = False

    def _schedule_update(self, delay_ms: int = 80) -> None:
        if self._preview_job is not None:
            self.after_cancel(self._preview_job)
        self._preview_job = self.after(delay_ms, self._update_layout_and_preview)

    # ------------------------------------------------------------------
    # Montagem de configuração e recálculo
    # ------------------------------------------------------------------
    def _build_config(self) -> PosterConfig:
        sizing_mode = (
            SizingMode.DIMENSIONS
            if self.var_sizing_mode.get() == "Por Medidas"
            else SizingMode.SHEETS
        )
        unit = DimensionUnit(self.var_unit.get())
        factor_to_mm = 1000.0 if unit == DimensionUnit.M else 10.0

        w_val = _parse_float(self.var_width.get())
        h_val = _parse_float(self.var_height.get())
        if sizing_mode == SizingMode.DIMENSIONS:
            if w_val is None or h_val is None or w_val <= 0 or h_val <= 0:
                raise ValueError("Informe largura e altura válidas (maiores que zero).")
            target_w_mm = w_val * factor_to_mm
            target_h_mm = h_val * factor_to_mm
        else:
            target_w_mm = (w_val or 100.0) * factor_to_mm
            target_h_mm = (h_val or 100.0) * factor_to_mm

        cols = _parse_int(self.var_cols.get())
        rows = _parse_int(self.var_rows.get())
        if sizing_mode == SizingMode.SHEETS:
            if cols is None or rows is None or cols < 1 or rows < 1:
                raise ValueError("Informe um número válido de colunas e linhas (mínimo 1).")
            if cols > 50 or rows > 50:
                raise ValueError("Limite máximo de 50 colunas ou 50 linhas.")
        else:
            cols = cols or 4
            rows = rows or 5

        margin_mm = _parse_float(self.var_margin.get())
        overlap_mm = _parse_float(self.var_overlap.get())
        if margin_mm is None or overlap_mm is None:
            raise ValueError("Informe margem e sobreposição em milímetros (ex.: 10).")

        return PosterConfig(
            paper=PaperFormat(self.var_paper.get()),
            orientation=Orientation(self.var_orientation.get()),
            sizing_mode=sizing_mode,
            unit=unit,
            target_width_mm=target_w_mm,
            target_height_mm=target_h_mm,
            target_cols=cols,
            target_rows=rows,
            fit_mode=FitMode(self.var_fit_mode.get()),
            margin_mm=margin_mm,
            overlap_mm=overlap_mm,
            draw_cut_marks=self.var_cut_marks.get(),
            draw_labels=self.var_labels.get(),
            include_assembly_map=self.var_assembly_map.get(),
            skip_blank_pages=self.var_skip_blank.get(),
        )

    def _update_layout_and_preview(self) -> None:
        self._preview_job = None
        if self.full_image is None:
            self._render_empty_canvas()
            return

        try:
            config = self._build_config()
            plan = compute_layout(
                self.full_image.width,
                self.full_image.height,
                config,
                image_for_blank_check=self.preview_source if config.skip_blank_pages else None,
            )
            if plan.total_tiles > 400:
                raise ValueError(
                    f"O tamanho escolhido gera {plan.total_tiles} folhas (limite de segurança: 400)."
                )
        except ValueError as exc:
            self.current_plan = None
            self.lbl_error.configure(text=str(exc))
            self.btn_export.configure_button(state="disabled")
            return

        self.lbl_error.configure(text="")
        self.current_plan = plan
        if not self._is_exporting and not self._is_updating:
            self.btn_export.configure_button(state="normal")

        self._update_stat_cards(plan, config)
        self._render_preview_canvas(plan, config)

    def _update_stat_cards(self, plan: LayoutPlan, config: PosterConfig) -> None:
        w_cm = plan.poster_width_mm / 10.0
        h_cm = plan.poster_height_mm / 10.0
        self.card_size_val.configure(text=f"{_fmt_br(w_cm, 1)} × {_fmt_br(h_cm, 1)} cm")
        self.card_size_sub.configure(
            text=f"{_fmt_br(w_cm / 100.0, 2)} × {_fmt_br(h_cm / 100.0, 2)} m  •  {config.fit_mode.value}"
        )

        to_print = len(plan.printable_tiles) if config.skip_blank_pages else plan.total_tiles
        sheets_txt = f"{to_print} folha" if to_print == 1 else f"{to_print} folhas"
        self.card_sheets_val.configure(text=f"{sheets_txt} ({plan.cols} × {plan.rows})")
        sub_sheets = f"{config.paper.value} {config.orientation.value}"
        if config.skip_blank_pages and plan.blank_tiles > 0:
            sub_sheets += f"  •  {plan.blank_tiles} em branco ignoradas"
        self.card_sheets_sub.configure(text=sub_sheets)

        color_by_q = {
            QualityLevel.GOOD: SUCCESS_TEXT,
            QualityLevel.MEDIUM: WARNING_TEXT,
            QualityLevel.LOW: DANGER_TEXT,
        }
        hint_by_q = {
            QualityLevel.GOOD: "Ótima nitidez para impressão",
            QualityLevel.MEDIUM: "Boa para pôster visto a ~1 m",
            QualityLevel.LOW: "Pode ficar pixelada neste tamanho",
        }
        self.card_dpi_val.configure(
            text=f"{plan.effective_dpi:.0f} DPI · {plan.quality_level.value}",
            text_color=color_by_q[plan.quality_level],
        )
        self.card_dpi_sub.configure(text=hint_by_q[plan.quality_level])

    # ------------------------------------------------------------------
    # Renderização do Preview no Canvas (Tema Claro)
    # ------------------------------------------------------------------
    def _render_empty_canvas(self) -> None:
        c = self.preview_canvas
        c.delete("all")
        c.configure(cursor="hand2")
        cw = max(c.winfo_width(), 420)
        ch = max(c.winfo_height(), 320)

        box_w, box_h = min(380, cw - 60), 170
        x0, y0 = (cw - box_w) / 2, (ch - box_h) / 2
        c.create_rectangle(
            x0,
            y0,
            x0 + box_w,
            y0 + box_h,
            fill="#FFFFFF",
            outline="#CBD8EC",
            dash=(6, 4),
            width=2,
        )
        c.create_text(
            cw / 2,
            ch / 2 - 18,
            text="Pré-visualização da grade de corte",
            fill=TEXT_NAVY,
            font=("Segoe UI", 15, "bold"),
        )
        c.create_text(
            cw / 2,
            ch / 2 + 12,
            text="Clique aqui ou em 'Escolher...' para carregar uma imagem",
            fill=TEXT_MUTED,
            font=("Segoe UI", 11),
        )

    def _render_preview_canvas(self, plan: LayoutPlan, config: PosterConfig) -> None:
        c = self.preview_canvas
        c.delete("all")
        c.configure(cursor="arrow")
        cw = c.winfo_width()
        ch = c.winfo_height()
        if cw < 60 or ch < 60 or self.preview_source is None:
            return

        pad_left = 68
        pad_top = 46
        pad_right = 32
        pad_bottom = 30
        avail_w = max(40, cw - pad_left - pad_right)
        avail_h = max(40, ch - pad_top - pad_bottom)

        scale = min(avail_w / plan.grid_width_mm, avail_h / plan.grid_height_mm)
        grid_w_px = plan.grid_width_mm * scale
        grid_h_px = plan.grid_height_mm * scale

        ox = pad_left + (avail_w - grid_w_px) / 2.0
        oy = pad_top + (avail_h - grid_h_px) / 2.0

        # Sombra suave clara e área total das folhas
        c.create_rectangle(
            ox + 5,
            oy + 5,
            ox + grid_w_px + 5,
            oy + grid_h_px + 5,
            fill="#DCE5F2",
            outline="",
        )
        c.create_rectangle(
            ox,
            oy,
            ox + grid_w_px,
            oy + grid_h_px,
            fill="#FFFFFF",
            outline="#CBD5E1",
            width=1,
        )

        # Recorta a preview_source na mesma proporção do crop_box da imagem original
        sx_ratio = self.preview_source.width / plan.image_width_px
        sy_ratio = self.preview_source.height / plan.image_height_px
        cl, ct, cr, cb = plan.crop_box_px
        cropped = self.preview_source.crop(
            (
                int(round(cl * sx_ratio)),
                int(round(ct * sy_ratio)),
                max(1, int(round(cr * sx_ratio))),
                max(1, int(round(cb * sy_ratio))),
            )
        )

        poster_w_px = max(1, int(round(plan.poster_width_mm * scale)))
        poster_h_px = max(1, int(round(plan.poster_height_mm * scale)))
        resized = cropped.resize((poster_w_px, poster_h_px), Image.Resampling.LANCZOS)
        self._canvas_photo = ImageTk.PhotoImage(resized)
        c.create_image(ox, oy, image=self._canvas_photo, anchor="nw")

        # Grade das folhas + sobreposição
        for tile in plan.tiles:
            x0 = ox + tile.grid_x_mm * scale
            y0 = oy + tile.grid_y_mm * scale
            cell_w = (
                plan.printable_width_mm if tile.col == plan.cols - 1 else plan.step_width_mm
            ) * scale
            cell_h = (
                plan.printable_height_mm if tile.row == plan.rows - 1 else plan.step_height_mm
            ) * scale
            x1 = x0 + cell_w
            y1 = y0 + cell_h

            if tile.is_blank and config.skip_blank_pages:
                c.create_rectangle(
                    x0,
                    y0,
                    x1,
                    y1,
                    fill="#E2E8F0",
                    stipple="gray50",
                    outline="#94A3B8",
                )

            c.create_rectangle(x0, y0, x1, y1, outline=BLUE_PRIMARY, width=1.4)

            if plan.overlap_mm > 0.1:
                ov_px = plan.overlap_mm * scale
                if tile.has_right_neighbor and ov_px >= 2.0:
                    c.create_line(
                        x1 + ov_px,
                        y0,
                        x1 + ov_px,
                        y1,
                        fill="#F59E0B",
                        dash=(3, 3),
                        width=1,
                    )
                if tile.has_bottom_neighbor and ov_px >= 2.0:
                    c.create_line(
                        x0,
                        y1 + ov_px,
                        x1,
                        y1 + ov_px,
                        fill="#F59E0B",
                        dash=(3, 3),
                        width=1,
                    )

            if cell_w >= 46 and cell_h >= 24:
                tag = tile.label if not (tile.is_blank and config.skip_blank_pages) else "branco"
                cx = (x0 + x1) / 2.0
                cy = (y0 + y1) / 2.0
                pill_w = min(cell_w - 6, 52)
                pill_h = 18
                c.create_rectangle(
                    cx - pill_w / 2,
                    cy - pill_h / 2,
                    cx + pill_w / 2,
                    cy + pill_h / 2,
                    fill="#FFFFFF",
                    outline=BLUE_PRIMARY,
                    width=1,
                )
                c.create_text(
                    cx,
                    cy,
                    text=tag,
                    fill=TEXT_NAVY,
                    font=("Segoe UI", 8, "bold"),
                )

        # Contorno da medida exata do pôster
        c.create_rectangle(
            ox,
            oy,
            ox + poster_w_px,
            oy + poster_h_px,
            outline="#16A34A",
            width=2,
        )

        # Cotas dimensionais
        w_cm = _fmt_br(plan.poster_width_mm / 10.0, 1)
        h_cm = _fmt_br(plan.poster_height_mm / 10.0, 1)

        c.create_line(ox, oy - 13, ox + poster_w_px, oy - 13, fill=TEXT_MUTED, arrow=tk.BOTH)
        c.create_text(
            ox + poster_w_px / 2.0,
            oy - 26,
            text=f"{w_cm} cm",
            fill=TEXT_NAVY,
            font=("Segoe UI", 10, "bold"),
        )

        c.create_line(ox - 13, oy, ox - 13, oy + poster_h_px, fill=TEXT_MUTED, arrow=tk.BOTH)
        c.create_text(
            ox - 36,
            oy + poster_h_px / 2.0,
            text=f"{h_cm}\ncm",
            fill=TEXT_NAVY,
            font=("Segoe UI", 9, "bold"),
            justify="center",
        )

    # ------------------------------------------------------------------
    # Exportação de PDF em thread separada
    # ------------------------------------------------------------------
    def _export_pdf(self) -> None:
        if self.full_image is None or self.current_plan is None or self._is_exporting:
            return

        try:
            config = self._build_config()
            plan = compute_layout(
                self.full_image.width,
                self.full_image.height,
                config,
                image_for_blank_check=self.full_image if config.skip_blank_pages else None,
            )
        except ValueError as exc:
            messagebox.showwarning("Configuração inválida", str(exc))
            return

        default_name = (
            f"{self.image_path.stem}_poster_"
            f"{int(round(plan.poster_width_mm / 10))}x{int(round(plan.poster_height_mm / 10))}cm.pdf"
            if self.image_path
            else "poster.pdf"
        )
        out_path = filedialog.asksaveasfilename(
            title="Salvar PDF do Pôster",
            defaultextension=".pdf",
            initialfile=default_name,
            filetypes=[("Documento PDF", "*.pdf")],
        )
        if not out_path:
            return

        self._is_exporting = True
        self.btn_export.configure_button(state="disabled", text="Gerando PDF...")
        self.progress_bar.set(0)
        self.progress_bar.pack(fill="x", pady=(0, 4), before=self.btn_export)
        self.lbl_status.configure(text="Iniciando geração do PDF...")
        self.lbl_status.pack(anchor="w", pady=(0, 6), before=self.btn_export)

        img_ref = self.full_image

        def worker() -> None:
            try:
                def on_progress(done: int, total: int, msg: str) -> None:
                    frac = done / max(total, 1)
                    self.after(0, lambda: self._set_export_progress(frac, msg))

                result = export_poster_pdf(
                    img_ref,
                    plan,
                    config,
                    out_path,
                    progress_callback=on_progress,
                )
                self.after(0, lambda: self._on_export_done(result))
            except Exception as exc:
                self.after(0, lambda err=exc: self._on_export_error(err))

        threading.Thread(target=worker, daemon=True).start()

    def _set_export_progress(self, fraction: float, message: str) -> None:
        self.progress_bar.set(max(0.0, min(1.0, fraction)))
        self.lbl_status.configure(text=message)

    def _on_export_done(self, result: dict[str, int | str]) -> None:
        self._is_exporting = False
        self.progress_bar.pack_forget()
        self.lbl_status.pack_forget()
        self.btn_export.configure_button(state="normal", text="Gerar PDF do Pôster")

        out_path = str(result["output_path"])
        pages = result["pages_written"]
        open_now = messagebox.askyesno(
            "PDF gerado com sucesso!",
            f"O arquivo foi salvo com {pages} página(s) em:\n{out_path}\n\n"
            "Lembrete: imprima em 'Tamanho Real' / 'Escala 100%'.\n\n"
            "Deseja abrir o PDF agora?",
        )
        if open_now:
            try:
                os.startfile(out_path)  # type: ignore[attr-defined]
            except Exception as exc:
                messagebox.showinfo(
                    "Aviso", f"PDF salvo, mas não foi possível abrir automaticamente:\n{exc}"
                )

    def _on_export_error(self, exc: Exception) -> None:
        self._is_exporting = False
        self.progress_bar.pack_forget()
        self.lbl_status.pack_forget()
        self.btn_export.configure_button(state="normal", text="Gerar PDF do Pôster")
        messagebox.showerror("Erro ao gerar PDF", f"Ocorreu um erro durante a exportação:\n{exc}")

    # ------------------------------------------------------------------
    # Atualização automática via GitHub Releases
    # ------------------------------------------------------------------
    def _check_updates_async(self, manual: bool = False) -> None:
        if self._is_updating:
            return
        if manual:
            self.btn_check_update.configure(state="disabled", text="Checando...")

        def worker() -> None:
            try:
                info = check_for_updates()
                self.after(0, lambda: self._on_update_check_done(info, manual))
            except Exception as exc:
                self.after(0, lambda err=exc: self._on_update_check_error(err, manual))

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_check_done(self, info: UpdateInfo | None, manual: bool) -> None:
        self.btn_check_update.configure(state="normal", text="Atualizar")
        if info is None:
            if manual:
                messagebox.showinfo(
                    "Tudo atualizado",
                    f"Você já está usando a versão mais recente do {APP_NAME} (v{__version__}).",
                )
            return

        notes_block = f"\n\nNovidades:\n{info.notes}" if info.notes else ""
        answer = messagebox.askyesno(
            f"Nova versão disponível — v{info.version_name}",
            f"Uma nova versão do {APP_NAME} está disponível!\n"
            f"Versão atual: v{__version__}  →  Nova versão: v{info.version_name}"
            f"{notes_block}\n\n"
            "Deseja baixar e atualizar agora?",
        )
        if answer:
            self._start_update_download(info)

    def _on_update_check_error(self, exc: Exception, manual: bool) -> None:
        self.btn_check_update.configure(state="normal", text="Atualizar")
        if manual:
            messagebox.showwarning(
                "Não foi possível verificar atualizações",
                f"Verifique sua conexão com a internet.\n\nDetalhes: {exc}",
            )

    def _start_update_download(self, info: UpdateInfo) -> None:
        if self._is_updating or self._is_exporting:
            return
        self._is_updating = True
        self.btn_check_update.configure(state="disabled", text="Baixando...")
        self.btn_export.configure_button(state="disabled")
        self.progress_bar.set(0)
        self.progress_bar.pack(fill="x", pady=(0, 4), before=self.btn_export)
        self.lbl_status.configure(text=f"Baixando {APP_NAME} v{info.version_name}...")
        self.lbl_status.pack(anchor="w", pady=(0, 6), before=self.btn_export)

        def worker() -> None:
            try:
                def on_dl_progress(downloaded: int, total: int) -> None:
                    frac = (downloaded / total) if total > 0 else 0.5
                    mb = downloaded / (1024 * 1024)
                    msg = (
                        f"Baixando v{info.version_name}... {mb:.1f} MB"
                        if total <= 0
                        else f"Baixando v{info.version_name}... {int(frac * 100)}%"
                    )
                    self.after(0, lambda f=frac, m=msg: self._set_export_progress(f, m))

                downloaded_path = download_update(info, progress_callback=on_dl_progress)
                self.after(0, lambda: self._finish_update_install(info, downloaded_path))
            except Exception as exc:
                self.after(0, lambda err=exc: self._on_update_download_error(err, info))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_update_install(self, info: UpdateInfo, downloaded_path: Path) -> None:
        self._is_updating = False
        self.progress_bar.pack_forget()
        self.lbl_status.pack_forget()
        self.btn_check_update.configure(state="normal", text="Atualizar")
        if self.current_plan is not None:
            self.btn_export.configure_button(state="normal")

        if is_frozen_executable():
            try:
                apply_windows_exe_update(downloaded_path)
                messagebox.showinfo(
                    "Atualização pronta",
                    f"A versão v{info.version_name} foi baixada e validada com sucesso.\n"
                    f"O {APP_NAME} vai reiniciar automaticamente agora.",
                )
                self.destroy()
            except Exception as exc:
                messagebox.showerror("Erro ao aplicar atualização", str(exc))
        else:
            messagebox.showinfo(
                "Atualização baixada (modo desenvolvimento)",
                f"O executável da versão v{info.version_name} foi baixado e validado em:\n"
                f"{downloaded_path}\n\n"
                "Como você está rodando pelo código-fonte Python, a pasta será aberta.",
            )
            try:
                os.startfile(str(downloaded_path.parent))  # type: ignore[attr-defined]
            except Exception:
                webbrowser.open(info.release_url)

    def _on_update_download_error(self, exc: Exception, info: UpdateInfo) -> None:
        self._is_updating = False
        self.progress_bar.pack_forget()
        self.lbl_status.pack_forget()
        self.btn_check_update.configure(state="normal", text="Atualizar")
        if self.current_plan is not None:
            self.btn_export.configure_button(state="normal")
        open_web = messagebox.askyesno(
            "Falha ao baixar atualização",
            f"Não foi possível baixar a atualização automaticamente:\n{exc}\n\n"
            "Deseja abrir a página da versão no navegador?",
        )
        if open_web:
            webbrowser.open(info.release_url)


def run_app() -> None:
    app = PosterPrintApp()
    app.mainloop()
