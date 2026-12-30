# Copyright (C) 2026 ManuT18
# SPDX-License-Identifier: GPL-3.0-or-later
"""Simplified Mi Música view combining library cleanup, tags, and rekordbox export."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from musicdownloader.core.config import AppConfig
from musicdownloader.core.library import (
    clean_track_metadata_in_place,
    cleanup_empty_dirs,
    cleanup_leftovers,
    find_duplicates,
    organize_by_genre,
    suggest_subgenre,
)
from musicdownloader.core.metadata import embed_cover_art, write_audio_tags
from musicdownloader.core.models import LibraryTrack
from musicdownloader.core.rekordbox import export_m3u8_playlists, export_rekordbox_xml
from musicdownloader.ui.theme import get_theme_colors
from musicdownloader.ui.workers import ScanLibraryWorker, start_worker


def _format_duration(seconds: float) -> str:
    if seconds <= 0:
        return "00:00"
    total = int(round(seconds))
    m, s = divmod(total, 60)
    return f"{m:02d}:{s:02d}"


class LibraryView(QWidget):
    """Unified library management and rekordbox export page."""

    status_message = Signal(str)
    library_changed = Signal(list)

    COL_ARTIST = 0
    COL_TITLE = 1
    COL_GENRE = 2
    COL_DURATION = 3
    COL_STATUS = 4

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self.tracks: list[LibraryTrack] = []
        self._filtered: list[LibraryTrack] = []
        self._duplicate_paths: set[str] = set()
        self._updating_table = False
        self._scan_thread = None
        self._scan_worker: ScanLibraryWorker | None = None
        self.current_dir: str = config.output_dir

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 16)
        root.setSpacing(14)

        # Header
        hdr = QVBoxLayout()
        hdr.setSpacing(2)
        title = QLabel("Mi Música")
        title.setObjectName("SectionTitle")
        subtitle = QLabel("Revisá tus canciones, ordenalas por subgénero y exportalas listas para rekordbox.")
        subtitle.setObjectName("SectionSubtitle")
        hdr.addWidget(title)
        hdr.addWidget(subtitle)
        root.addLayout(hdr)

        # Folder selector bar
        dir_bar = QHBoxLayout()
        dir_bar.setSpacing(8)
        self.dir_input = QLineEdit(self.current_dir)
        btn_browse = QPushButton("Elegir...")
        btn_browse.clicked.connect(self._choose_dir)
        self.btn_scan = QPushButton("Escanear")
        self.btn_scan.setObjectName("PrimaryButton")
        self.btn_scan.clicked.connect(self.scan_now)
        dir_bar.addWidget(self.dir_input, 1)
        dir_bar.addWidget(btn_browse)
        dir_bar.addWidget(self.btn_scan)
        root.addLayout(dir_bar)

        # Search + genre filter + compact summary
        flt = QHBoxLayout()
        flt.setSpacing(8)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Buscar canción, artista o género...")
        self.search_input.textChanged.connect(self._apply_filters)

        self.genre_filter = QComboBox()
        self.genre_filter.setMinimumWidth(185)
        self.genre_filter.addItem("Todos los géneros")
        self.genre_filter.currentTextChanged.connect(self._apply_filters)

        self.summary_label = QLabel("")
        self.summary_label.setObjectName("MutedLabel")

        flt.addWidget(self.search_input, 1)
        flt.addWidget(self.genre_filter)
        flt.addWidget(self.summary_label)
        root.addLayout(flt)

        # Empty state + clean 5-column table
        self.empty_label = QLabel(
            "Presioná \"Escanear\" para cargar las canciones de tu carpeta.\n"
            "Podés editar Artista, Título o Género haciendo doble clic en cualquier celda."
        )
        self.empty_label.setObjectName("EmptyState")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.empty_label)

        self.table = QTableWidget(0, 5)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.setHorizontalHeaderLabels([
            "Artista",
            "Título",
            "Género",
            "Duración",
            "Estado",
        ])
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(self.COL_ARTIST, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(self.COL_TITLE, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(self.COL_GENRE, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(self.COL_DURATION, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(self.COL_STATUS, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(self.COL_ARTIST, 190)
        self.table.setColumnWidth(self.COL_GENRE, 190)
        self.table.setColumnWidth(self.COL_STATUS, 195)
        self.table.verticalHeader().setVisible(False)
        self.table.itemChanged.connect(self._on_cell_edited)
        self.table.setVisible(False)
        root.addWidget(self.table, 1)

        # Clean bottom action bar
        actions = QHBoxLayout()
        actions.setSpacing(10)

        self.btn_organize = QPushButton("Organizar y limpiar")
        self.btn_organize.setObjectName("PrimaryButton")
        self.btn_organize.setMinimumHeight(40)
        self.btn_organize.clicked.connect(self._organize_and_clean)

        self.btn_export = QPushButton("Exportar a rekordbox ▾")
        self.btn_export.setObjectName("SuccessButton")
        self.btn_export.setMinimumHeight(40)
        export_menu = QMenu(self)
        export_menu.addAction("Exportar colección XML (recomendado)", self._export_xml)
        export_menu.addAction("Exportar playlists .m3u8 por género", self._export_m3u8)
        export_menu.addSeparator()
        export_menu.addAction("¿Cómo importar en rekordbox?", self._show_rekordbox_help)
        self.btn_export.setMenu(export_menu)

        self.btn_more = QPushButton("Más acciones ▾")
        self.btn_more.setObjectName("SubtleButton")
        self.btn_more.setMinimumHeight(40)
        more_menu = QMenu(self)
        more_menu.addAction("Asignar género a seleccionadas...", self._batch_set_genre)
        more_menu.addAction("Auto-clasificar géneros", self._batch_auto_classify)
        more_menu.addAction("Incrustar carátula...", self._batch_embed_cover)
        more_menu.addSeparator()
        more_menu.addAction("Eliminar archivos corruptos", self._delete_corrupt)
        more_menu.addAction("Borrar seleccionadas del disco", self._delete_selected)
        self.btn_more.setMenu(more_menu)

        actions.addWidget(self.btn_organize)
        actions.addWidget(self.btn_export)
        actions.addStretch(1)
        actions.addWidget(self.btn_more)
        root.addLayout(actions)

    def _choose_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Elegir carpeta de música", self.dir_input.text())
        if chosen:
            self.dir_input.setText(chosen)
            self.scan_now()

    def scan_now(self) -> None:
        if self._scan_thread is not None:
            return
        folder = self.dir_input.text().strip()
        if not folder or not Path(folder).exists():
            QMessageBox.warning(self, "Carpeta inexistente", f"No existe la carpeta:\n{folder}")
            return
        self.current_dir = folder
        self.btn_scan.setEnabled(False)
        self.btn_scan.setText("Escaneando...")
        self.status_message.emit(f"Escaneando {folder}...")
        worker = ScanLibraryWorker(folder, self.config.min_valid_size_kb)
        worker.finished.connect(self._on_scan_finished)
        self._scan_thread, self._scan_worker = start_worker(worker, self)

    def _on_scan_finished(self, tracks: list, error: str) -> None:
        self._scan_thread = None
        self._scan_worker = None
        self.btn_scan.setEnabled(True)
        self.btn_scan.setText("Escanear")
        if error:
            QMessageBox.warning(self, "Error al escanear", error)
            return
        self.tracks = tracks
        self._recompute_summary()
        self._refresh_genre_filter()
        self._apply_filters()
        self.library_changed.emit(self.tracks)
        self.status_message.emit(f"{len(self.tracks)} canciones encontradas.")

    def _recompute_summary(self) -> None:
        dup_groups = find_duplicates(self.tracks)
        self._duplicate_paths = {t.path for g in dup_groups for t in g.tracks}
        issues = sum(1 for t in self.tracks if t.issue_flags or t.path in self._duplicate_paths)
        if not self.tracks:
            self.summary_label.setText("")
        elif issues:
            self.summary_label.setText(f"{len(self.tracks)} temas · {issues} para revisar")
        else:
            self.summary_label.setText(f"{len(self.tracks)} temas · Todo listo")

    def _refresh_genre_filter(self) -> None:
        current = self.genre_filter.currentText()
        genres = sorted({(t.genre or t.folder_genre or "Sin Clasificar").strip() for t in self.tracks})
        self.genre_filter.blockSignals(True)
        self.genre_filter.clear()
        self.genre_filter.addItem("Todos los géneros")
        self.genre_filter.addItems(genres)
        if current in genres or current == "Todos los géneros":
            self.genre_filter.setCurrentText(current)
        self.genre_filter.blockSignals(False)

    def _apply_filters(self) -> None:
        q = self.search_input.text().strip().lower()
        gf = self.genre_filter.currentText()

        out: list[LibraryTrack] = []
        for t in self.tracks:
            if q:
                blob = f"{t.artist} {t.title} {t.genre} {t.folder_genre} {t.filename}".lower()
                if q not in blob:
                    continue
            if gf and gf != "Todos los géneros":
                eff_genre = (t.genre or t.folder_genre or "Sin Clasificar").strip()
                if eff_genre != gf:
                    continue
            out.append(t)

        self._filtered = out
        has_rows = bool(self._filtered)
        self.empty_label.setVisible(not has_rows)
        self.table.setVisible(has_rows)
        self._populate_table()

    def _populate_table(self) -> None:
        colors = get_theme_colors(self.config.theme)
        self._updating_table = True
        try:
            self.table.setRowCount(len(self._filtered))
            for row, t in enumerate(self._filtered):
                a_item = QTableWidgetItem(t.artist)
                t_item = QTableWidgetItem(t.title or Path(t.filename).stem)
                g_item = QTableWidgetItem(t.genre or t.folder_genre)

                d_item = QTableWidgetItem(_format_duration(t.duration_sec))
                d_item.setFlags(d_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                d_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                flags = list(t.issue_flags)
                if t.path in self._duplicate_paths:
                    flags.append("duplicado")
                st_item = QTableWidgetItem(", ".join(flags) if flags else "OK")
                st_item.setFlags(st_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if t.is_corrupt:
                    st_item.setForeground(QColor(colors["danger"]))
                elif flags:
                    st_item.setForeground(QColor(colors["warning"]))
                else:
                    st_item.setForeground(QColor(colors["success"]))

                self.table.setItem(row, self.COL_ARTIST, a_item)
                self.table.setItem(row, self.COL_TITLE, t_item)
                self.table.setItem(row, self.COL_GENRE, g_item)
                self.table.setItem(row, self.COL_DURATION, d_item)
                self.table.setItem(row, self.COL_STATUS, st_item)
        finally:
            self._updating_table = False

    def _on_cell_edited(self, item: QTableWidgetItem) -> None:
        if self._updating_table:
            return
        row = item.row()
        if row < 0 or row >= len(self._filtered):
            return
        track = self._filtered[row]
        col = item.column()
        val = item.text().strip()

        if col == self.COL_ARTIST and write_audio_tags(track.path, artist=val):
            track.artist = val
            self.status_message.emit(f"Artista actualizado: {track.filename}")
        elif col == self.COL_TITLE and write_audio_tags(track.path, title=val):
            track.title = val
            self.status_message.emit(f"Título actualizado: {track.filename}")
        elif col == self.COL_GENRE and write_audio_tags(track.path, genre=val):
            track.genre = val
            self._refresh_genre_filter()
            self._recompute_summary()
            self.library_changed.emit(self.tracks)
            self.status_message.emit(f"Género actualizado: {track.filename}")

    def _selected_tracks(self) -> list[LibraryTrack]:
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        if rows:
            return [self._filtered[r] for r in rows if 0 <= r < len(self._filtered)]
        return list(self._filtered)

    def _organize_and_clean(self) -> None:
        if not self.tracks:
            QMessageBox.information(self, "Sin canciones", "Primero presioná \"Escanear\" para cargar tu carpeta.")
            return
        reply = QMessageBox.question(
            self,
            "Organizar y limpiar",
            f"Se van a limpiar los tags (Artista, Título, Género) y ordenar las canciones "
            f"en subcarpetas por género dentro de:\n{self.current_dir}\n\n"
            "También se borrarán archivos sobrantes (.webp/.part) y carpetas vacías.\n¿Continuar?",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        for t in self.tracks:
            clean_track_metadata_in_place(t)
        moved, errors = organize_by_genre(
            self.tracks,
            self.current_dir,
            auto_classify_generic=True,
            sync_tags=True,
            remove_empty_dirs=True,
            remove_leftovers=True,
        )
        cleanup_leftovers(self.current_dir)
        cleanup_empty_dirs(self.current_dir)
        QMessageBox.information(
            self,
            "Listo",
            f"Tags limpiados y carpetas ordenadas.\nPistas movidas: {moved}\nErrores: {errors}",
        )
        self.scan_now()

    def _export_xml(self) -> None:
        if not self.tracks:
            QMessageBox.information(self, "Sin canciones", "Primero escaneá tu biblioteca.")
            return
        export_dir = Path(self.config.rekordbox_export_dir or Path(self.current_dir) / "rekordbox_export")
        out_xml = export_rekordbox_xml(self.tracks, export_dir / "rekordbox_collection.xml")
        self.config.rekordbox_export_dir = str(export_dir)
        self.config.save()
        QMessageBox.information(
            self,
            "XML listo para rekordbox",
            f"Archivo generado en:\n{out_xml}\n\n"
            "En rekordbox: Preferencias → Avanzado → Base de datos → rekordbox xml → elegí ese archivo.",
        )
        self.status_message.emit(f"XML exportado: {out_xml}")

    def _export_m3u8(self) -> None:
        if not self.tracks:
            QMessageBox.information(self, "Sin canciones", "Primero escaneá tu biblioteca.")
            return
        export_dir = Path(self.config.rekordbox_export_dir or Path(self.current_dir) / "rekordbox_export")
        created = export_m3u8_playlists(self.tracks, export_dir, include_all_playlist=True)
        self.config.rekordbox_export_dir = str(export_dir)
        self.config.save()
        QMessageBox.information(
            self,
            "Playlists exportadas",
            f"Se generaron {len(created)} playlists .m3u8 en:\n{export_dir}\n\n"
            "Arrastralas al panel de Playlists de rekordbox.",
        )
        self.status_message.emit(f"Exportadas {len(created)} playlists .m3u8.")

    def _show_rekordbox_help(self) -> None:
        QMessageBox.information(
            self,
            "Cómo importar en rekordbox",
            "1. Opción XML (recomendada):\n"
            "   rekordbox → Preferencias → Avanzado → Base de datos → "
            "seleccioná rekordbox_collection.xml en 'Imported Library'.\n"
            "   Luego abrí 'rekordbox xml' a la izquierda → clic derecho → Import Playlist.\n\n"
            "2. Opción .m3u8:\n"
            "   Arrastrá los archivos .m3u8 directamente al árbol de Playlists.\n\n"
            "3. Si actualizaste tags de pistas ya importadas:\n"
            "   Seleccionalas → clic derecho → Reload Tags.",
        )

    def _batch_set_genre(self) -> None:
        targets = self._selected_tracks()
        if not targets:
            return
        genre, ok = QInputDialog.getItem(
            self,
            "Asignar género",
            f"Nuevo género para {len(targets)} pista(s):",
            self.config.subgenres,
            0,
            True,
        )
        if not ok or not genre.strip():
            return
        genre = genre.strip()
        updated = 0
        for t in targets:
            if write_audio_tags(t.path, genre=genre):
                t.genre = genre
                t.issue_flags = [f for f in t.issue_flags if f != "género genérico"]
                updated += 1
        self._recompute_summary()
        self._refresh_genre_filter()
        self._apply_filters()
        self.library_changed.emit(self.tracks)
        self.status_message.emit(f"Género '{genre}' aplicado a {updated} pistas.")

    def _batch_auto_classify(self) -> None:
        targets = self._selected_tracks()
        if not targets:
            return
        changed = 0
        for t in targets:
            suggested = suggest_subgenre(t.artist or t.filename, t.title, fallback="")
            if suggested and suggested != "Sin Clasificar" and write_audio_tags(t.path, genre=suggested):
                t.genre = suggested
                t.issue_flags = [f for f in t.issue_flags if f != "género genérico"]
                changed += 1
        self._recompute_summary()
        self._refresh_genre_filter()
        self._apply_filters()
        self.library_changed.emit(self.tracks)
        self.status_message.emit(f"Auto-clasificación: {changed} pista(s) etiquetadas.")

    def _batch_embed_cover(self) -> None:
        targets = self._selected_tracks()
        if not targets:
            return
        img_path, _ = QFileDialog.getOpenFileName(
            self,
            "Elegir imagen de carátula",
            str(Path.home()),
            "Imágenes (*.jpg *.jpeg *.png *.webp)",
        )
        if not img_path:
            return
        ok_count = sum(1 for t in targets if embed_cover_art(t.path, img_path))
        self.status_message.emit(f"Carátula incrustada en {ok_count}/{len(targets)} pista(s).")
        self.scan_now()

    def _delete_corrupt(self) -> None:
        corrupt = [t for t in self.tracks if t.is_corrupt]
        if not corrupt:
            QMessageBox.information(self, "Sin corruptas", "No se detectaron archivos corruptos o vacíos.")
            return
        reply = QMessageBox.question(
            self,
            "Eliminar archivos corruptos",
            f"¿Eliminar permanentemente {len(corrupt)} archivo(s) corrupto(s)?",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        deleted = 0
        for t in corrupt:
            try:
                Path(t.path).unlink()
                deleted += 1
            except OSError:
                pass
        self.status_message.emit(f"Se eliminaron {deleted} archivo(s) corruptos.")
        self.scan_now()

    def _delete_selected(self) -> None:
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        if not rows:
            return
        targets = [self._filtered[r] for r in rows if 0 <= r < len(self._filtered)]
        reply = QMessageBox.question(
            self,
            "Borrar archivos seleccionados",
            f"¿Eliminar permanentemente {len(targets)} archivo(s) del disco?",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        deleted = 0
        for t in targets:
            try:
                Path(t.path).unlink()
                deleted += 1
            except OSError:
                pass
        self.status_message.emit(f"Se eliminaron {deleted} archivo(s).")
        self.scan_now()

    def apply_theme(self, theme: str) -> None:
        if self._filtered:
            self._populate_table()
