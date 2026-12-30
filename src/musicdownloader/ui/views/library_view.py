"""Library organizer and batch ID3 tag editor view."""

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
from musicdownloader.ui.theme import get_theme_colors
from musicdownloader.ui.widgets.stat_card import StatCard
from musicdownloader.ui.workers import ScanLibraryWorker, start_worker


def _format_duration(seconds: float) -> str:
    if seconds <= 0:
        return "00:00"
    total = int(round(seconds))
    m, s = divmod(total, 60)
    return f"{m:02d}:{s:02d}"


def _format_size(size_bytes: int) -> str:
    if size_bytes >= 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    return f"{size_bytes / 1024:.0f} KB"


class LibraryView(QWidget):
    """Scan, inspect, clean tags, detect duplicates/corrupts, and organize music by subgenre."""

    status_message = Signal(str)
    library_changed = Signal(list)

    COL_ARTIST = 0
    COL_TITLE = 1
    COL_GENRE = 2
    COL_FOLDER = 3
    COL_DURATION = 4
    COL_BITRATE = 5
    COL_SIZE = 6
    COL_COVER = 7
    COL_ISSUES = 8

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
        root.setContentsMargins(20, 18, 20, 14)
        root.setSpacing(12)

        # Header
        hdr = QVBoxLayout()
        hdr.setSpacing(2)
        title = QLabel("Biblioteca & Tags (rekordbox)")
        title.setObjectName("SectionTitle")
        subtitle = QLabel("Escaneá tu carpeta de música, limpiá títulos/géneros en lote, detectá duplicados/corruptos y reorganizá subcarpetas.")
        subtitle.setObjectName("SectionSubtitle")
        hdr.addWidget(title)
        hdr.addWidget(subtitle)
        root.addLayout(hdr)

        # Folder selector bar
        dir_bar = QHBoxLayout()
        dir_bar.setSpacing(8)
        self.dir_input = QLineEdit(self.current_dir)
        btn_browse = QPushButton("Elegir carpeta...")
        btn_browse.clicked.connect(self._choose_dir)
        self.btn_scan = QPushButton("Escanear biblioteca")
        self.btn_scan.setObjectName("PrimaryButton")
        self.btn_scan.clicked.connect(self.scan_now)
        dir_bar.addWidget(QLabel("Carpeta:"))
        dir_bar.addWidget(self.dir_input, 1)
        dir_bar.addWidget(btn_browse)
        dir_bar.addWidget(self.btn_scan)
        root.addLayout(dir_bar)

        # Stats
        stats = QHBoxLayout()
        stats.setSpacing(10)
        self.card_tracks = StatCard("Pistas", "0", "#38bdf8")
        self.card_genres = StatCard("Géneros", "0", "#10b981")
        self.card_issues = StatCard("Con alertas", "0", "#f59e0b")
        self.card_dups = StatCard("Duplicados", "0", "#a78bfa")
        self.card_corrupt = StatCard("Corruptas", "0", "#f43f5e")
        for c in (self.card_tracks, self.card_genres, self.card_issues, self.card_dups, self.card_corrupt):
            stats.addWidget(c)
        root.addLayout(stats)

        # Filter bar
        flt = QHBoxLayout()
        flt.setSpacing(8)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Buscar por artista, título, archivo o género...")
        self.search_input.textChanged.connect(self._apply_filters)

        self.genre_filter = QComboBox()
        self.genre_filter.setMinimumWidth(180)
        self.genre_filter.addItem("Todos los géneros")
        self.genre_filter.currentTextChanged.connect(self._apply_filters)

        self.issue_filter = QComboBox()
        self.issue_filter.setMinimumWidth(175)
        self.issue_filter.addItems([
            "Todos los estados",
            "Con alertas",
            "Género genérico / Music",
            "Tags incompletos",
            "Sin carátula",
            "Título sucio",
            "Duplicados",
            "Corruptas",
        ])
        self.issue_filter.currentTextChanged.connect(self._apply_filters)

        flt.addWidget(self.search_input, 1)
        flt.addWidget(self.genre_filter)
        flt.addWidget(self.issue_filter)
        root.addLayout(flt)

        # Table
        self.table = QTableWidget(0, 9)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.setHorizontalHeaderLabels([
            "Artista",
            "Título",
            "Género (Tag)",
            "Carpeta",
            "Duración",
            "Bitrate",
            "Peso",
            "Carátula",
            "Alertas",
        ])
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(self.COL_ARTIST, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(self.COL_TITLE, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(self.COL_GENRE, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(self.COL_FOLDER, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(self.COL_DURATION, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(self.COL_BITRATE, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(self.COL_SIZE, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(self.COL_COVER, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(self.COL_ISSUES, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(self.COL_ARTIST, 165)
        self.table.setColumnWidth(self.COL_GENRE, 175)
        self.table.setColumnWidth(self.COL_FOLDER, 145)
        self.table.setColumnWidth(self.COL_ISSUES, 180)
        self.table.verticalHeader().setVisible(False)
        self.table.itemChanged.connect(self._on_cell_edited)
        root.addWidget(self.table, 1)

        # Batch actions bar
        actions = QHBoxLayout()
        actions.setSpacing(8)
        btn_set_genre = QPushButton("Asignar género")
        btn_set_genre.clicked.connect(self._batch_set_genre)
        btn_clean = QPushButton("Limpiar tags")
        btn_clean.clicked.connect(self._batch_clean_tags)
        btn_auto = QPushButton("Auto-clasificar")
        btn_auto.clicked.connect(self._batch_auto_classify)
        btn_cover = QPushButton("Incrustar carátula")
        btn_cover.clicked.connect(self._batch_embed_cover)
        btn_organize = QPushButton("Organizar en carpetas")
        btn_organize.setObjectName("SuccessButton")
        btn_organize.clicked.connect(self._organize_library)
        btn_del_corrupt = QPushButton("Eliminar corruptas")
        btn_del_corrupt.setObjectName("DangerButton")
        btn_del_corrupt.clicked.connect(self._delete_corrupt)
        btn_del_sel = QPushButton("Borrar sel.")
        btn_del_sel.clicked.connect(self._delete_selected)

        for b in (btn_set_genre, btn_clean, btn_auto, btn_cover, btn_organize, btn_del_corrupt, btn_del_sel):
            actions.addWidget(b)
        actions.addStretch(1)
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
        self.btn_scan.setText("Escanear biblioteca")
        if error:
            QMessageBox.warning(self, "Error al escanear", error)
            return
        self.tracks = tracks
        self._recompute_duplicates_and_stats()
        self._refresh_genre_filter()
        self._apply_filters()
        self.library_changed.emit(self.tracks)
        self.status_message.emit(f"Biblioteca escaneada: {len(self.tracks)} pistas encontradas.")

    def _recompute_duplicates_and_stats(self) -> None:
        dup_groups = find_duplicates(self.tracks)
        self._duplicate_paths = {t.path for g in dup_groups for t in g.tracks}
        genres = {(t.genre or t.folder_genre or "Sin Clasificar").strip() for t in self.tracks}
        with_issues = sum(1 for t in self.tracks if t.issue_flags or t.path in self._duplicate_paths)
        corrupt = sum(1 for t in self.tracks if t.is_corrupt)

        self.card_tracks.set_value(len(self.tracks))
        self.card_genres.set_value(len(genres))
        self.card_issues.set_value(with_issues)
        self.card_dups.set_value(len(self._duplicate_paths))
        self.card_corrupt.set_value(corrupt)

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
        isf = self.issue_filter.currentText()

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
            is_dup = t.path in self._duplicate_paths
            if isf == "Con alertas" and not (t.issue_flags or is_dup):
                continue
            elif isf == "Género genérico / Music" and "género genérico" not in t.issue_flags:
                continue
            elif isf == "Tags incompletos" and "tags incompletos" not in t.issue_flags:
                continue
            elif isf == "Sin carátula" and "sin carátula" not in t.issue_flags:
                continue
            elif isf == "Título sucio" and "título sucio" not in t.issue_flags:
                continue
            elif isf == "Duplicados" and not is_dup:
                continue
            elif isf == "Corruptas" and not t.is_corrupt:
                continue
            out.append(t)

        self._filtered = out
        self._populate_table()

    def _populate_table(self) -> None:
        self._updating_table = True
        try:
            self.table.setRowCount(len(self._filtered))
            for row, t in enumerate(self._filtered):
                a_item = QTableWidgetItem(t.artist)
                t_item = QTableWidgetItem(t.title or Path(t.filename).stem)
                g_item = QTableWidgetItem(t.genre)

                f_item = QTableWidgetItem(t.folder_genre)
                f_item.setFlags(f_item.flags() & ~Qt.ItemFlag.ItemIsEditable)

                d_item = QTableWidgetItem(_format_duration(t.duration_sec))
                d_item.setFlags(d_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                d_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                br_item = QTableWidgetItem(f"{t.bitrate_kbps}k" if t.bitrate_kbps else "-")
                br_item.setFlags(br_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                br_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                sz_item = QTableWidgetItem(_format_size(t.size_bytes))
                sz_item.setFlags(sz_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                sz_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                colors = get_theme_colors(self.config.theme)
                cov_item = QTableWidgetItem("Sí" if t.has_cover else "No")
                cov_item.setFlags(cov_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                cov_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                cov_item.setForeground(QColor(colors["success"] if t.has_cover else colors["subtle"]))

                flags = list(t.issue_flags)
                if t.path in self._duplicate_paths:
                    flags.append("duplicado")
                iss_item = QTableWidgetItem(", ".join(flags) if flags else "OK")
                iss_item.setFlags(iss_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if t.is_corrupt:
                    iss_item.setForeground(QColor(colors["danger"]))
                elif flags:
                    iss_item.setForeground(QColor(colors["warning"]))
                else:
                    iss_item.setForeground(QColor(colors["success"]))

                self.table.setItem(row, self.COL_ARTIST, a_item)
                self.table.setItem(row, self.COL_TITLE, t_item)
                self.table.setItem(row, self.COL_GENRE, g_item)
                self.table.setItem(row, self.COL_FOLDER, f_item)
                self.table.setItem(row, self.COL_DURATION, d_item)
                self.table.setItem(row, self.COL_BITRATE, br_item)
                self.table.setItem(row, self.COL_SIZE, sz_item)
                self.table.setItem(row, self.COL_COVER, cov_item)
                self.table.setItem(row, self.COL_ISSUES, iss_item)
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

        if col == self.COL_ARTIST:
            if write_audio_tags(track.path, artist=val):
                track.artist = val
                self.status_message.emit(f"Artista actualizado: {track.filename}")
        elif col == self.COL_TITLE:
            if write_audio_tags(track.path, title=val):
                track.title = val
                self.status_message.emit(f"Título actualizado: {track.filename}")
        elif col == self.COL_GENRE:
            if write_audio_tags(track.path, genre=val):
                track.genre = val
                self._refresh_genre_filter()
                self._recompute_duplicates_and_stats()
                self.library_changed.emit(self.tracks)
                self.status_message.emit(f"Género actualizado: {track.filename}")

    def _selected_tracks(self) -> list[LibraryTrack]:
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        if rows:
            return [self._filtered[r] for r in rows if 0 <= r < len(self._filtered)]
        return list(self._filtered)

    def _batch_set_genre(self) -> None:
        targets = self._selected_tracks()
        if not targets:
            return
        genre, ok = QInputDialog.getItem(
            self,
            "Asignar género en lote",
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
        self._recompute_duplicates_and_stats()
        self._refresh_genre_filter()
        self._apply_filters()
        self.library_changed.emit(self.tracks)
        self.status_message.emit(f"Género '{genre}' aplicado a {updated} pistas.")

    def _batch_clean_tags(self) -> None:
        targets = self._selected_tracks()
        if not targets:
            return
        updated = 0
        for t in targets:
            ok, _, _, _ = clean_track_metadata_in_place(t)
            if ok:
                updated += 1
        QMessageBox.information(self, "Tags limpiados", f"Se limpiaron y guardaron los tags ID3v2.3/MP4 de {updated} pista(s). Reescaneando...")
        self.scan_now()

    def _batch_auto_classify(self) -> None:
        targets = self._selected_tracks()
        if not targets:
            return
        changed = 0
        for t in targets:
            suggested = suggest_subgenre(t.artist or t.filename, t.title, fallback="")
            if suggested and suggested != "Sin Clasificar":
                if write_audio_tags(t.path, genre=suggested):
                    t.genre = suggested
                    t.issue_flags = [f for f in t.issue_flags if f != "género genérico"]
                    changed += 1
        self._recompute_duplicates_and_stats()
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

    def _organize_library(self) -> None:
        if not self.tracks:
            return
        reply = QMessageBox.question(
            self,
            "Organizar carpetas por subgénero",
            f"Se moverán las pistas dentro de subcarpetas por género en:\n{self.current_dir}\n\n"
            "Además se sincronizarán los tags de género, se limpiarán archivos sobrantes (.webp/.part) y carpetas vacías.\n¿Continuar?",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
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
            "Biblioteca organizada",
            f"Pistas movidas: {moved}\nErrores: {errors}",
        )
        self.scan_now()

    def _delete_corrupt(self) -> None:
        corrupt = [t for t in self.tracks if t.is_corrupt]
        if not corrupt:
            QMessageBox.information(self, "Sin corruptas", "No se detectaron archivos corruptos o vacíos.")
            return
        reply = QMessageBox.question(
            self,
            "Eliminar archivos corruptos",
            f"Se eliminarán permanentemente {len(corrupt)} archivo(s) corrupto(s) o menores a {self.config.min_valid_size_kb} KB.\n¿Continuar?",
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
        c = get_theme_colors(theme)
        self.card_tracks.set_accent(c["accent"])
        self.card_genres.set_accent(c["success"])
        self.card_issues.set_accent(c["warning"])
        self.card_dups.set_accent(c["purple"])
        self.card_corrupt.set_accent(c["danger"])
        if self._filtered:
            self._populate_table()
