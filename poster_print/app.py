from __future__ import annotations

import os
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image, ImageTk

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

# Paleta limpa (dark mode moderno)
BG_APP = "#11161F"
BG_PANEL = "#181F2B"
BG_CARD = "#1F2837"
BG_CANVAS = "#0D1118"
BORDER_SUBTLE = "#2B3648"
TEXT_PRIMARY = "#F1F5F9"
TEXT_MUTED = "#94A3B8"
ACCENT = "#2563EB"
ACCENT_HOVER = "#1D4ED8"
SUCCESS = "#16A34A"
WARNING = "#D97706"
DANGER = "#DC2626"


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


class PosterPrintApp(ctk.CTk):
    def __init__(self, auto_check_updates: bool = True) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title(f"{APP_NAME} v{__version__} — Impressão de Imagens em Pôster")
        self.geometry("1180x760")
        self.minsize(960, 640)
        self.configure(fg_color=BG_APP)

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
        self._last_edited_dim: str = "width"  # "width" ou "height"

        # Variáveis de controle
        self.var_sizing_mode = tk.StringVar(value="Por Medidas")
        self.var_unit = tk.StringVar(value=DimensionUnit.CM.value)
        self.var_width = tk.StringVar(value="100,0")
        self.var_height = tk.StringVar(value="180,0")
        self.var_cols = tk.StringVar(value="4")
        self.var_rows = tk.StringVar(value="5")
        self.var_fit_mode = tk.StringVar(value=FitMode.KEEP_ASPECT.value)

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
        self._render_empty_canvas()

        if auto_check_updates:
            self.after(1500, lambda: self._check_updates_async(manual=False))

    # ------------------------------------------------------------------
    # Construção da interface
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Painel esquerdo (controles)
        sidebar_outer = ctk.CTkFrame(
            self,
            width=375,
            corner_radius=0,
            fg_color=BG_PANEL,
            border_width=0,
        )
        sidebar_outer.grid(row=0, column=0, sticky="nsew")
        sidebar_outer.grid_propagate(False)
        sidebar_outer.grid_rowconfigure(1, weight=1)
        sidebar_outer.grid_columnconfigure(0, weight=1)

        # Cabeçalho da barra lateral
        header = ctk.CTkFrame(sidebar_outer, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 8))

        title_row = ctk.CTkFrame(header, fg_color="transparent")
        title_row.pack(fill="x")
        ctk.CTkLabel(
            title_row,
            text=APP_NAME,
            font=ctk.CTkFont(size=21, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(side="left")
        ctk.CTkLabel(
            title_row,
            text=f"v{__version__}",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#60A5FA",
        ).pack(side="left", padx=(6, 0), pady=(4, 0))
        self.btn_check_update = ctk.CTkButton(
            title_row,
            text="Atualizar",
            width=74,
            height=24,
            font=ctk.CTkFont(size=11),
            fg_color="#232D3F",
            hover_color="#314058",
            text_color=TEXT_PRIMARY,
            command=lambda: self._check_updates_async(manual=True),
        )
        self.btn_check_update.pack(side="right")

        ctk.CTkLabel(
            header,
            text="Redimensione e divida imagens em PDF para imprimir",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", pady=(2, 0))

        # Área rolável dos controles
        scroll = ctk.CTkScrollableFrame(
            sidebar_outer,
            fg_color="transparent",
            scrollbar_button_color="#2D384B",
            scrollbar_button_hover_color="#3B4961",
        )
        scroll.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        scroll.grid_columnconfigure(0, weight=1)

        # 1) Seção Imagem
        sec_img = self._make_section(scroll, "1. Imagem")
        self.btn_open = ctk.CTkButton(
            sec_img,
            text="Selecionar imagem...",
            height=38,
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            command=self._choose_image,
        )
        self.btn_open.pack(fill="x", padx=12, pady=(4, 8))

        self.lbl_image_info = ctk.CTkLabel(
            sec_img,
            text="Nenhuma imagem carregada",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
            justify="left",
            wraplength=300,
        )
        self.lbl_image_info.pack(anchor="w", padx=12, pady=(0, 10))

        # 2) Seção Tamanho do Pôster
        sec_size = self._make_section(scroll, "2. Tamanho do Pôster")

        self.seg_mode = ctk.CTkSegmentedButton(
            sec_size,
            values=["Por Medidas", "Por Folhas"],
            variable=self.var_sizing_mode,
            command=self._on_sizing_mode_changed,
            selected_color=ACCENT,
            selected_hover_color=ACCENT_HOVER,
        )
        self.seg_mode.pack(fill="x", padx=12, pady=(4, 10))

        # Sub-frame: Por Medidas
        self.frame_dims = ctk.CTkFrame(sec_size, fg_color="transparent")
        self.frame_dims.pack(fill="x", padx=12, pady=(0, 8))

        unit_row = ctk.CTkFrame(self.frame_dims, fg_color="transparent")
        unit_row.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(
            unit_row,
            text="Unidade:",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        ).pack(side="left")
        self.seg_unit = ctk.CTkSegmentedButton(
            unit_row,
            values=[DimensionUnit.CM.value, DimensionUnit.M.value],
            variable=self.var_unit,
            width=120,
            command=self._on_unit_changed,
            selected_color=ACCENT,
            selected_hover_color=ACCENT_HOVER,
        )
        self.seg_unit.pack(side="right")

        dims_grid = ctk.CTkFrame(self.frame_dims, fg_color="transparent")
        dims_grid.pack(fill="x")
        dims_grid.grid_columnconfigure((0, 1), weight=1)

        self.lbl_w = ctk.CTkLabel(
            dims_grid, text="Largura (cm)", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED
        )
        self.lbl_w.grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.lbl_h = ctk.CTkLabel(
            dims_grid, text="Altura (cm)", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED
        )
        self.lbl_h.grid(row=0, column=1, sticky="w", padx=(6, 0))

        self.entry_width = ctk.CTkEntry(
            dims_grid, textvariable=self.var_width, height=34, justify="center"
        )
        self.entry_width.grid(row=1, column=0, sticky="ew", padx=(0, 6), pady=(2, 0))
        self.entry_height = ctk.CTkEntry(
            dims_grid, textvariable=self.var_height, height=34, justify="center"
        )
        self.entry_height.grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=(2, 0))

        # Sub-frame: Por Folhas
        self.frame_sheets = ctk.CTkFrame(sec_size, fg_color="transparent")
        sheets_grid = ctk.CTkFrame(self.frame_sheets, fg_color="transparent")
        sheets_grid.pack(fill="x")
        sheets_grid.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(
            sheets_grid,
            text="Colunas (largura)",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        ).grid(row=0, column=0, sticky="w", padx=(0, 6))
        ctk.CTkLabel(
            sheets_grid,
            text="Linhas (altura)",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        ).grid(row=0, column=1, sticky="w", padx=(6, 0))

        cols_box = self._make_stepper(sheets_grid, self.var_cols, delta_cb=self._schedule_update)
        cols_box.grid(row=1, column=0, sticky="ew", padx=(0, 6), pady=(2, 0))
        rows_box = self._make_stepper(sheets_grid, self.var_rows, delta_cb=self._schedule_update)
        rows_box.grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=(2, 0))

        # Ajuste de proporção
        ctk.CTkLabel(
            sec_size,
            text="Proporção da imagem:",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", padx=12, pady=(6, 3))
        self.opt_fit = ctk.CTkOptionMenu(
            sec_size,
            values=[m.value for m in FitMode],
            variable=self.var_fit_mode,
            command=self._on_fit_mode_changed,
            fg_color=BG_APP,
            button_color="#2B3648",
            button_hover_color="#3A4860",
        )
        self.opt_fit.pack(fill="x", padx=12, pady=(0, 12))

        # 3) Seção Papel e Margens
        sec_paper = self._make_section(scroll, "3. Papel e Impressão")

        paper_row = ctk.CTkFrame(sec_paper, fg_color="transparent")
        paper_row.pack(fill="x", padx=12, pady=(4, 8))
        paper_row.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(
            paper_row, text="Tamanho do papel", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED
        ).grid(row=0, column=0, sticky="w", padx=(0, 6))
        ctk.CTkLabel(
            paper_row, text="Orientação", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED
        ).grid(row=0, column=1, sticky="w", padx=(6, 0))

        self.opt_paper = ctk.CTkOptionMenu(
            paper_row,
            values=[p.value for p in PaperFormat],
            variable=self.var_paper,
            command=lambda _: self._schedule_update(),
            fg_color=BG_APP,
            button_color="#2B3648",
            button_hover_color="#3A4860",
        )
        self.opt_paper.grid(row=1, column=0, sticky="ew", padx=(0, 6), pady=(2, 0))

        self.seg_orient = ctk.CTkSegmentedButton(
            paper_row,
            values=[Orientation.PORTRAIT.value, Orientation.LANDSCAPE.value],
            variable=self.var_orientation,
            command=lambda _: self._schedule_update(),
            selected_color=ACCENT,
            selected_hover_color=ACCENT_HOVER,
        )
        self.seg_orient.grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=(2, 0))

        mo_row = ctk.CTkFrame(sec_paper, fg_color="transparent")
        mo_row.pack(fill="x", padx=12, pady=(2, 12))
        mo_row.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(
            mo_row, text="Margem (mm)", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED
        ).grid(row=0, column=0, sticky="w", padx=(0, 6))
        ctk.CTkLabel(
            mo_row,
            text="Sobreposição / aba (mm)",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        ).grid(row=0, column=1, sticky="w", padx=(6, 0))

        self.entry_margin = ctk.CTkEntry(
            mo_row, textvariable=self.var_margin, height=32, justify="center"
        )
        self.entry_margin.grid(row=1, column=0, sticky="ew", padx=(0, 6), pady=(2, 0))
        self.entry_overlap = ctk.CTkEntry(
            mo_row, textvariable=self.var_overlap, height=32, justify="center"
        )
        self.entry_overlap.grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=(2, 0))

        # 4) Seção Opções do PDF
        sec_opts = self._make_section(scroll, "4. Guias de Corte e PDF")
        for text, var in [
            ("Marcas de corte e linhas de sobreposição", self.var_cut_marks),
            ("Numeração das folhas (L1 · C2)", self.var_labels),
            ("Incluir mapa de montagem (1ª página)", self.var_assembly_map),
            ("Ignorar páginas totalmente em branco", self.var_skip_blank),
        ]:
            cb = ctk.CTkCheckBox(
                sec_opts,
                text=text,
                variable=var,
                font=ctk.CTkFont(size=12),
                command=self._schedule_update,
                checkbox_width=18,
                checkbox_height=18,
            )
            cb.pack(anchor="w", padx=12, pady=4)
        ctk.CTkFrame(sec_opts, height=6, fg_color="transparent").pack()

        # Rodapé fixo da barra lateral: botão Exportar + progresso
        export_box = ctk.CTkFrame(sidebar_outer, fg_color=BG_PANEL)
        export_box.grid(row=2, column=0, sticky="ew", padx=16, pady=(4, 16))

        self.lbl_error = ctk.CTkLabel(
            export_box,
            text="",
            font=ctk.CTkFont(size=11),
            text_color="#F87171",
            wraplength=330,
            justify="left",
        )
        self.lbl_error.pack(anchor="w", pady=(0, 4))

        self.progress_bar = ctk.CTkProgressBar(export_box, height=6)
        self.progress_bar.set(0)
        self.progress_bar.pack(fill="x", pady=(0, 6))
        self.progress_bar.pack_forget()

        self.lbl_status = ctk.CTkLabel(
            export_box,
            text="",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_MUTED,
        )
        self.lbl_status.pack(anchor="w", pady=(0, 4))
        self.lbl_status.pack_forget()

        self.btn_export = ctk.CTkButton(
            export_box,
            text="Exportar PDF pronto para imprimir",
            height=44,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=SUCCESS,
            hover_color="#15803D",
            state="disabled",
            command=self._export_pdf,
        )
        self.btn_export.pack(fill="x")

        # ------------------------------------------------------------------
        # Painel direito (Resumo + Canvas de Preview)
        # ------------------------------------------------------------------
        main_area = ctk.CTkFrame(self, fg_color=BG_APP, corner_radius=0)
        main_area.grid(row=0, column=1, sticky="nsew", padx=16, pady=16)
        main_area.grid_rowconfigure(1, weight=1)
        main_area.grid_columnconfigure(0, weight=1)

        # Cards de resumo no topo
        cards_row = ctk.CTkFrame(main_area, fg_color="transparent")
        cards_row.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        cards_row.grid_columnconfigure((0, 1, 2), weight=1)

        self.card_size_val, self.card_size_sub = self._make_stat_card(
            cards_row, 0, "TAMANHO FINAL", "—", "Carregue uma imagem"
        )
        self.card_sheets_val, self.card_sheets_sub = self._make_stat_card(
            cards_row, 1, "FOLHAS PARA IMPRESSÃO", "—", "A4 Vertical"
        )
        self.card_dpi_val, self.card_dpi_sub = self._make_stat_card(
            cards_row, 2, "QUALIDADE ESTIMADA", "—", "Aguardando imagem"
        )

        # Container do Canvas de preview
        canvas_frame = ctk.CTkFrame(
            main_area,
            fg_color=BG_CANVAS,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        canvas_frame.grid(row=1, column=0, sticky="nsew")
        canvas_frame.grid_rowconfigure(0, weight=1)
        canvas_frame.grid_columnconfigure(0, weight=1)

        self.preview_canvas = tk.Canvas(
            canvas_frame,
            bg=BG_CANVAS,
            highlightthickness=0,
            bd=0,
        )
        self.preview_canvas.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)

        # Dica no rodapé
        tip = ctk.CTkLabel(
            main_area,
            text=(
                "Dica de impressão: ao abrir o PDF gerado, marque 'Tamanho Real' / 'Escala 100%' "
                "(desative 'Ajustar à página') para garantir as dimensões exatas em centímetros."
            ),
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        )
        tip.grid(row=2, column=0, sticky="w", pady=(10, 0))

    def _make_section(self, parent: ctk.CTkBaseClass, title: str) -> ctk.CTkFrame:
        card = ctk.CTkFrame(
            parent,
            fg_color=BG_CARD,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        card.pack(fill="x", padx=6, pady=(0, 10))
        ctk.CTkLabel(
            card,
            text=title,
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(anchor="w", padx=12, pady=(10, 4))
        return card

    def _make_stat_card(
        self, parent: ctk.CTkFrame, col: int, title: str, value: str, subtitle: str
    ) -> tuple[ctk.CTkLabel, ctk.CTkLabel]:
        pad_left = 0 if col == 0 else 6
        pad_right = 0 if col == 2 else 6
        card = ctk.CTkFrame(
            parent,
            fg_color=BG_CARD,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        card.grid(row=0, column=col, sticky="ew", padx=(pad_left, pad_right))
        ctk.CTkLabel(
            card,
            text=title,
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", padx=14, pady=(10, 2))
        lbl_val = ctk.CTkLabel(
            card,
            text=value,
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        lbl_val.pack(anchor="w", padx=14)
        lbl_sub = ctk.CTkLabel(
            card,
            text=subtitle,
            font=ctk.CTkFont(size=11),
            text_color=TEXT_MUTED,
        )
        lbl_sub.pack(anchor="w", padx=14, pady=(1, 10))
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
            width=32,
            height=34,
            fg_color="#2B3648",
            hover_color="#3A4860",
            command=lambda: step(-1),
        ).grid(row=0, column=0, padx=(0, 4))

        ctk.CTkEntry(box, textvariable=var, height=34, justify="center").grid(
            row=0, column=1, sticky="ew"
        )

        ctk.CTkButton(
            box,
            text="+",
            width=32,
            height=34,
            fg_color="#2B3648",
            hover_color="#3A4860",
            command=lambda: step(1),
        ).grid(row=0, column=2, padx=(4, 0))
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
            text_color=TEXT_PRIMARY,
        )

        # Ajusta altura inicial mantendo proporção da imagem carregada se em KEEP_ASPECT
        if self.var_fit_mode.get() == FitMode.KEEP_ASPECT.value:
            self._sync_aspect_from("width")

        self._update_layout_and_preview()

    def _on_sizing_mode_changed(self, _value: str) -> None:
        self._update_sizing_visibility()
        self._schedule_update()

    def _update_sizing_visibility(self) -> None:
        if self.var_sizing_mode.get() == "Por Medidas":
            self.frame_sheets.pack_forget()
            self.frame_dims.pack(fill="x", padx=12, pady=(0, 8), after=self.seg_mode)
        else:
            self.frame_dims.pack_forget()
            self.frame_sheets.pack(fill="x", padx=12, pady=(0, 8), after=self.seg_mode)

    def _on_unit_changed(self, new_unit: str) -> None:
        """Converte valores digitados ao alternar entre cm e m."""
        self._syncing_fields = True
        try:
            w = _parse_float(self.var_width.get())
            h = _parse_float(self.var_height.get())
            if new_unit == DimensionUnit.M.value:
                self.lbl_w.configure(text="Largura (m)")
                self.lbl_h.configure(text="Altura (m)")
                if w is not None:
                    self.var_width.set(_fmt_br(w / 100.0, 2))
                if h is not None:
                    self.var_height.set(_fmt_br(h / 100.0, 2))
            else:
                self.lbl_w.configure(text="Largura (cm)")
                self.lbl_h.configure(text="Altura (cm)")
                if w is not None:
                    self.var_width.set(_fmt_br(w * 100.0, 1))
                if h is not None:
                    self.var_height.set(_fmt_br(h * 100.0, 1))
        finally:
            self._syncing_fields = False
        self._schedule_update()

    def _on_fit_mode_changed(self, new_mode: str) -> None:
        if new_mode == FitMode.KEEP_ASPECT.value and self.full_image is not None:
            self._sync_aspect_from(self._last_edited_dim)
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
            self.btn_export.configure(state="disabled")
            return

        self.lbl_error.configure(text="")
        self.current_plan = plan
        if not self._is_exporting:
            self.btn_export.configure(state="normal")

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
            QualityLevel.GOOD: "#4ADE80",
            QualityLevel.MEDIUM: "#FBBF24",
            QualityLevel.LOW: "#F87171",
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
    # Renderização do Preview no Canvas
    # ------------------------------------------------------------------
    def _render_empty_canvas(self) -> None:
        c = self.preview_canvas
        c.delete("all")
        cw = max(c.winfo_width(), 400)
        ch = max(c.winfo_height(), 300)
        c.create_text(
            cw / 2,
            ch / 2 - 14,
            text="Pré-visualização da grade de corte",
            fill=TEXT_PRIMARY,
            font=("Segoe UI", 16, "bold"),
        )
        c.create_text(
            cw / 2,
            ch / 2 + 16,
            text="Clique em 'Selecionar imagem...' no painel esquerdo para começar",
            fill=TEXT_MUTED,
            font=("Segoe UI", 11),
        )

    def _render_preview_canvas(self, plan: LayoutPlan, config: PosterConfig) -> None:
        c = self.preview_canvas
        c.delete("all")
        cw = c.winfo_width()
        ch = c.winfo_height()
        if cw < 60 or ch < 60 or self.preview_source is None:
            return

        pad_left = 64
        pad_top = 42
        pad_right = 28
        pad_bottom = 28
        avail_w = max(40, cw - pad_left - pad_right)
        avail_h = max(40, ch - pad_top - pad_bottom)

        scale = min(avail_w / plan.grid_width_mm, avail_h / plan.grid_height_mm)
        grid_w_px = plan.grid_width_mm * scale
        grid_h_px = plan.grid_height_mm * scale

        ox = pad_left + (avail_w - grid_w_px) / 2.0
        oy = pad_top + (avail_h - grid_h_px) / 2.0

        # Sombra suave e área total da grade de folhas
        c.create_rectangle(
            ox + 4,
            oy + 4,
            ox + grid_w_px + 4,
            oy + grid_h_px + 4,
            fill="#070A0F",
            outline="",
        )
        c.create_rectangle(
            ox,
            oy,
            ox + grid_w_px,
            oy + grid_h_px,
            fill="#F8FAFC",
            outline="#475569",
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

        # Desenha as folhas e a área de sobreposição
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

            # Página em branco ignorada
            if tile.is_blank and config.skip_blank_pages:
                c.create_rectangle(
                    x0,
                    y0,
                    x1,
                    y1,
                    fill="#1E293B",
                    stipple="gray50",
                    outline="#64748B",
                )

            # Linha da grade de corte
            c.create_rectangle(x0, y0, x1, y1, outline="#38BDF8", width=1.4)

            # Faixa de sobreposição visual (traço fino tracejado)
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

            # Rótulo Lx·Cy quando a célula tem espaço suficiente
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
                    fill="#0F172A",
                    outline="#38BDF8",
                    width=1,
                )
                c.create_text(
                    cx,
                    cy,
                    text=tag,
                    fill="#F8FAFC",
                    font=("Segoe UI", 8, "bold"),
                )

        # Contorno verde da medida exata do pôster
        c.create_rectangle(
            ox,
            oy,
            ox + poster_w_px,
            oy + poster_h_px,
            outline="#22C55E",
            width=2,
        )

        # Cotas dimensionais (topo e lateral esquerda)
        w_cm = _fmt_br(plan.poster_width_mm / 10.0, 1)
        h_cm = _fmt_br(plan.poster_height_mm / 10.0, 1)

        # Cota superior (largura)
        c.create_line(ox, oy - 12, ox + poster_w_px, oy - 12, fill="#94A3B8", arrow=tk.BOTH)
        c.create_text(
            ox + poster_w_px / 2.0,
            oy - 24,
            text=f"{w_cm} cm",
            fill=TEXT_PRIMARY,
            font=("Segoe UI", 10, "bold"),
        )

        # Cota esquerda (altura)
        c.create_line(ox - 12, oy, ox - 12, oy + poster_h_px, fill="#94A3B8", arrow=tk.BOTH)
        c.create_text(
            ox - 34,
            oy + poster_h_px / 2.0,
            text=f"{h_cm}\ncm",
            fill=TEXT_PRIMARY,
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
        self.btn_export.configure(state="disabled", text="Gerando PDF...")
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
        self.btn_export.configure(state="normal", text="Exportar PDF pronto para imprimir")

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
                messagebox.showinfo("Aviso", f"PDF salvo, mas não foi possível abrir automaticamente:\n{exc}")

    def _on_export_error(self, exc: Exception) -> None:
        self._is_exporting = False
        self.progress_bar.pack_forget()
        self.lbl_status.pack_forget()
        self.btn_export.configure(state="normal", text="Exportar PDF pronto para imprimir")
        messagebox.showerror("Erro ao gerar PDF", f"Ocorreu um erro durante a exportação:\n{exc}")

    # ------------------------------------------------------------------
    # Atualização automática via GitHub Releases
    # ------------------------------------------------------------------
    def _check_updates_async(self, manual: bool = False) -> None:
        if self._is_updating:
            return
        if manual:
            self.btn_check_update.configure(state="disabled", text="Verificando...")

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
        self.btn_export.configure(state="disabled")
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
            self.btn_export.configure(state="normal")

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
            self.btn_export.configure(state="normal")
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
