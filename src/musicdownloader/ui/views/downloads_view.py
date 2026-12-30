"""Downloads queue view with CSV/text/URL import, editable queue, progress, and live logs."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from musicdownloader.core.config import AppConfig
from musicdownloader.core.csv_io import (
    export_tracks_to_csv,
    parse_text_list,
    read_tracks_from_csv,
)
from musicdownloader.core.library import suggest_subgenre
from musicdownloader.core.models import DownloadStatus, TrackItem
from musicdownloader.ui.theme import get_theme_colors
from musicdownloader.ui.widgets.stat_card import StatCard
from musicdownloader.ui.workers import DownloadWorker, ExpandUrlWorker, start_worker


def _status_color(status: DownloadStatus, theme: str = "dark") -> QColor:
    c = get_theme_colors(theme)
    mapping = {
        DownloadStatus.PENDING: c["muted"],
        DownloadStatus.SEARCHING: c["accent"],
        DownloadStatus.DOWNLOADING: c["primary"],
        DownloadStatus.CONVERTING: c["warning"],
        DownloadStatus.DONE: c["success"],
        DownloadStatus.SKIPPED: c["purple"],
        DownloadStatus.FAILED: c["danger"],
        DownloadStatus.CANCELLED: c["subtle"],
    }
    return QColor(mapping.get(status, c["muted"]))


class PasteListDialog(QDialog):
    """Dialog for pasting a plain list of songs or URLs."""

    def __init__(self, subgenres: list[str], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Pegar lista de canciones o URLs")
        self.resize(560, 380)

        layout = QVBoxLayout(self)
        hint = QLabel(
            "Pegá una canción o URL por línea. Formatos soportados:\n"
            "• Artista - Canción\n"
            "• Artista - Canción | Subgénero\n"
            "• https://www.youtube.com/watch?v=..."
        )
        hint.setObjectName("MutedLabel")
        layout.addWidget(hint)

        genre_row = QHBoxLayout()
        genre_row.addWidget(QLabel("Género por defecto:"))
        self.genre_combo = QComboBox()
        self.genre_combo.setEditable(True)
        self.genre_combo.addItems(subgenres)
        if "Sin Clasificar" in subgenres:
            self.genre_combo.setCurrentText("Sin Clasificar")
        genre_row.addWidget(self.genre_combo, 1)
        layout.addLayout(genre_row)

        self.text_edit = QPlainTextEdit()
        self.text_edit.setPlaceholderText(
            "Soda Stereo - De Música Ligera | Rock Nacional\n"
            "FISHER - Losing It | Tech House\n"
            "Callejero Fino - Tu Turrito | RKT y Turreo"
        )
        layout.addWidget(self.text_edit, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Agregar a la cola")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_tracks(self) -> list[TrackItem]:
        return parse_text_list(self.text_edit.toPlainText(), self.genre_combo.currentText().strip() or "Sin Clasificar")


class DownloadsView(QWidget):
    """Main queue management and download execution page."""

    status_message = Signal(str)
    downloads_completed = Signal()

    COL_ARTIST = 0
    COL_TITLE = 1
    COL_GENRE = 2
    COL_SOURCE = 3
    COL_STATUS = 4
    COL_PROGRESS = 5
    COL_DETAIL = 6

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self.tracks: list[TrackItem] = []
        self._row_by_id: dict[str, int] = {}
        self._updating_table = False
        self._dl_thread = None
        self._dl_worker: DownloadWorker | None = None
        self._url_thread = None
        self._url_worker: ExpandUrlWorker | None = None

        self.setAcceptDrops(True)
        self._build_ui()
        self._refresh_stats()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 14)
        root.setSpacing(12)

        # Header
        header_row = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title = QLabel("Cola de Descargas")
        title.setObjectName("SectionTitle")
        subtitle = QLabel("Arrastrá archivos CSV aquí o importá listas de YouTube para bajar, limpiar y etiquetar automáticamente.")
        subtitle.setObjectName("SectionSubtitle")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header_row.addLayout(title_box, 1)

        self.skip_dups_cb = QCheckBox("Omitir repetidos")
        self.skip_dups_cb.setChecked(True)
        self.skip_dups_cb.setToolTip("Compara contra descargados.txt, nombres de archivo y tags existentes en tu carpeta de descargas.")
        header_row.addWidget(self.skip_dups_cb)
        root.addLayout(header_row)

        # Stat cards
        stats_row = QHBoxLayout()
        stats_row.setSpacing(10)
        self.card_total = StatCard("En cola", "0", "#38bdf8")
        self.card_done = StatCard("Completadas", "0", "#10b981")
        self.card_skipped = StatCard("Omitidas", "0", "#a78bfa")
        self.card_failed = StatCard("Errores", "0", "#f43f5e")
        stats_row.addWidget(self.card_total)
        stats_row.addWidget(self.card_done)
        stats_row.addWidget(self.card_skipped)
        stats_row.addWidget(self.card_failed)
        root.addLayout(stats_row)

        # Toolbar: import / edit
        import_bar = QHBoxLayout()
        import_bar.setSpacing(8)
        self.btn_import_csv = QPushButton("Importar CSV(s)")
        self.btn_import_csv.clicked.connect(self._import_csvs)
        self.btn_paste = QPushButton("Pegar lista")
        self.btn_paste.clicked.connect(self._paste_list)
        self.btn_export_csv = QPushButton("Exportar CSV")
        self.btn_export_csv.clicked.connect(self._export_csv)
        self.btn_autoclassify = QPushButton("Auto-clasificar géneros")
        self.btn_autoclassify.clicked.connect(self._autoclassify_queue)
        self.btn_remove_sel = QPushButton("Quitar seleccionadas")
        self.btn_remove_sel.clicked.connect(self._remove_selected)
        self.btn_clear_done = QPushButton("Limpiar listas")
        self.btn_clear_done.clicked.connect(self._clear_finished)

        for btn in (
            self.btn_import_csv,
            self.btn_paste,
            self.btn_export_csv,
            self.btn_autoclassify,
            self.btn_remove_sel,
            self.btn_clear_done,
        ):
            import_bar.addWidget(btn)
        import_bar.addStretch(1)
        root.addLayout(import_bar)

        # URL / playlist quick bar
        url_bar = QHBoxLayout()
        url_bar.setSpacing(8)
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Pegá una URL de video o playlist de YouTube...")
        self.url_input.returnPressed.connect(self._add_url)
        self.url_genre_combo = QComboBox()
        self.url_genre_combo.setEditable(True)
        self.url_genre_combo.setMinimumWidth(180)
        self.url_genre_combo.addItems(self.config.subgenres)
        if "Sin Clasificar" in self.config.subgenres:
            self.url_genre_combo.setCurrentText("Sin Clasificar")
        self.btn_add_url = QPushButton("Agregar URL / Playlist")
        self.btn_add_url.clicked.connect(self._add_url)
        url_bar.addWidget(self.url_input, 1)
        url_bar.addWidget(self.url_genre_combo)
        url_bar.addWidget(self.btn_add_url)
        root.addLayout(url_bar)

        # Splitter with table and log drawer
        splitter = QSplitter(Qt.Orientation.Vertical)

        self.table = QTableWidget(0, 7)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.setHorizontalHeaderLabels([
            "Artista",
            "Canción / Título",
            "Subgénero",
            "Origen",
            "Estado",
            "Progreso",
            "Detalle",
        ])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(self.COL_ARTIST, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(self.COL_TITLE, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(self.COL_GENRE, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(self.COL_SOURCE, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(self.COL_STATUS, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(self.COL_PROGRESS, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(self.COL_DETAIL, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(self.COL_ARTIST, 175)
        self.table.setColumnWidth(self.COL_GENRE, 175)
        self.table.setColumnWidth(self.COL_PROGRESS, 130)
        self.table.setColumnWidth(self.COL_DETAIL, 210)
        self.table.verticalHeader().setVisible(False)
        self.table.itemChanged.connect(self._on_item_edited)
        splitter.addWidget(self.table)

        log_container = QWidget()
        log_layout = QVBoxLayout(log_container)
        log_layout.setContentsMargins(0, 4, 0, 0)
        log_layout.setSpacing(4)
        log_hdr = QHBoxLayout()
        log_lbl = QLabel("Registro de actividad")
        log_lbl.setObjectName("MutedLabel")
        btn_clear_log = QPushButton("Limpiar log")
        btn_clear_log.setFixedHeight(26)
        btn_clear_log.clicked.connect(lambda: self.log_view.clear())
        log_hdr.addWidget(log_lbl)
        log_hdr.addStretch(1)
        log_hdr.addWidget(btn_clear_log)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(1000)
        self.log_view.setStyleSheet('font-family: "Consolas", "Cascadia Mono", monospace; font-size: 12px;')
        log_layout.addLayout(log_hdr)
        log_layout.addWidget(self.log_view, 1)
        splitter.addWidget(log_container)

        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([420, 130])
        root.addWidget(splitter, 1)

        # Execution controls footer
        ctrl_bar = QHBoxLayout()
        ctrl_bar.setSpacing(10)

        self.btn_start = QPushButton("Iniciar descargas")
        self.btn_start.setObjectName("PrimaryButton")
        self.btn_start.setMinimumHeight(38)
        self.btn_start.clicked.connect(self._start_downloads)

        self.btn_pause = QPushButton("Pausar")
        self.btn_pause.setMinimumHeight(38)
        self.btn_pause.setEnabled(False)
        self.btn_pause.clicked.connect(self._toggle_pause)

        self.btn_cancel = QPushButton("Cancelar")
        self.btn_cancel.setObjectName("DangerButton")
        self.btn_cancel.setMinimumHeight(38)
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self._cancel_downloads)

        self.btn_retry = QPushButton("Reintentar fallidas")
        self.btn_retry.setMinimumHeight(38)
        self.btn_retry.clicked.connect(self._retry_failed)

        self.format_badge = QLabel()
        self.format_badge.setObjectName("MutedLabel")
        self.refresh_format_badge()

        ctrl_bar.addWidget(self.btn_start)
        ctrl_bar.addWidget(self.btn_pause)
        ctrl_bar.addWidget(self.btn_cancel)
        ctrl_bar.addWidget(self.btn_retry)
        ctrl_bar.addStretch(1)
        ctrl_bar.addWidget(self.format_badge)
        root.addLayout(ctrl_bar)

    def refresh_format_badge(self) -> None:
        q = "VBR 0" if self.config.audio_quality == "0" else f"{self.config.audio_quality} kbps"
        self.format_badge.setText(
            f"{self.config.audio_format.upper()} ({q}) · "
            f"{self.config.max_download_workers} hilos red / {self.config.max_ffmpeg_workers} FFmpeg"
        )
        # Keep URL genre combo updated
        cur = self.url_genre_combo.currentText()
        self.url_genre_combo.blockSignals(True)
        self.url_genre_combo.clear()
        self.url_genre_combo.addItems(self.config.subgenres)
        if cur:
            self.url_genre_combo.setCurrentText(cur)
        self.url_genre_combo.blockSignals(False)

    # --- Drag & Drop CSV support ---
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.toLocalFile().lower().endswith(".csv"):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        csv_paths = [
            u.toLocalFile()
            for u in event.mimeData().urls()
            if u.toLocalFile().lower().endswith(".csv")
        ]
        if csv_paths:
            self._load_csv_files(csv_paths)

    # --- Queue manipulation ---
    def _import_csvs(self) -> None:
        start_dir = self.config.last_csv_dir or str(Path.home())
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Seleccionar archivo(s) CSV",
            start_dir,
            "Archivos CSV (*.csv *.txt);;Todos los archivos (*)",
        )
        if not files:
            return
        self.config.last_csv_dir = str(Path(files[0]).parent)
        self.config.save()
        self._load_csv_files(files)

    def _load_csv_files(self, paths: list[str]) -> None:
        added: list[TrackItem] = []
        for p in paths:
            items = read_tracks_from_csv(p)
            added.extend(items)
            self.append_log(f"CSV cargado: {Path(p).name} ({len(items)} temas)")
        if added:
            self.add_tracks(added)
            self.status_message.emit(f"Se agregaron {len(added)} canciones a la cola.")
        else:
            QMessageBox.information(self, "Sin temas", "No se encontraron canciones válidas en los archivos seleccionados.")

    def _paste_list(self) -> None:
        dlg = PasteListDialog(self.config.subgenres, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            items = dlg.get_tracks()
            if items:
                self.add_tracks(items)
                self.append_log(f"Lista pegada: {len(items)} temas agregados.")

    def _add_url(self) -> None:
        url = self.url_input.text().strip()
        if not url:
            return
        if not (url.startswith("http://") or url.startswith("https://")):
            QMessageBox.warning(self, "URL inválida", "Pegá una URL que empiece con https:// o http://")
            return
        if self._url_thread is not None:
            self.status_message.emit("Ya se está leyendo una URL, esperá un segundo...")
            return

        genre = self.url_genre_combo.currentText().strip() or "Sin Clasificar"
        self.btn_add_url.setEnabled(False)
        self.btn_add_url.setText("Leyendo...")
        self.append_log(f"Analizando URL: {url}")

        worker = ExpandUrlWorker(url, genre, self.config)
        worker.finished.connect(self._on_url_expanded)
        self._url_thread, self._url_worker = start_worker(worker, self)

    def _on_url_expanded(self, tracks: list, error: str) -> None:
        self._url_thread = None
        self._url_worker = None
        self.btn_add_url.setEnabled(True)
        self.btn_add_url.setText("Agregar URL / Playlist")
        if error:
            self.append_log(f"Error al leer URL: {error}")
            QMessageBox.warning(self, "Error leyendo URL", error)
            return
        if not tracks:
            self.append_log("No se encontraron videos en esa URL.")
            return
        self.url_input.clear()
        self.add_tracks(tracks)
        self.append_log(f"URL agregada: {len(tracks)} tema(s) añadidos a la cola.")

    def add_tracks(self, items: list[TrackItem]) -> None:
        self._updating_table = True
        try:
            for item in items:
                row = self.table.rowCount()
                self.table.insertRow(row)
                self.tracks.append(item)
                self._row_by_id[item.id] = row
                self._populate_row(row, item)
        finally:
            self._updating_table = False
        self._refresh_stats()

    def _populate_row(self, row: int, item: TrackItem) -> None:
        artist_cell = QTableWidgetItem(item.artist)
        artist_cell.setData(Qt.ItemDataRole.UserRole, item.id)
        title_cell = QTableWidgetItem(item.title)
        genre_cell = QTableWidgetItem(item.genre)

        src_cell = QTableWidgetItem("URL" if item.url else "Búsqueda")
        src_cell.setFlags(src_cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
        src_cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

        status_cell = QTableWidgetItem(item.status.value.capitalize())
        status_cell.setFlags(status_cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
        status_cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        status_cell.setForeground(_status_color(item.status, self.config.theme))

        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(int(round(item.progress)))

        detail_text = item.message
        if item.speed:
            detail_text = f"{item.speed} · ETA {item.eta}" if item.eta else item.speed
        detail_cell = QTableWidgetItem(detail_text)
        detail_cell.setFlags(detail_cell.flags() & ~Qt.ItemFlag.ItemIsEditable)

        self.table.setItem(row, self.COL_ARTIST, artist_cell)
        self.table.setItem(row, self.COL_TITLE, title_cell)
        self.table.setItem(row, self.COL_GENRE, genre_cell)
        self.table.setItem(row, self.COL_SOURCE, src_cell)
        self.table.setItem(row, self.COL_STATUS, status_cell)
        self.table.setCellWidget(row, self.COL_PROGRESS, bar)
        self.table.setItem(row, self.COL_DETAIL, detail_cell)

    def _update_row(self, item: TrackItem) -> None:
        row = self._row_by_id.get(item.id)
        if row is None or row >= self.table.rowCount():
            return
        self._updating_table = True
        try:
            self.table.item(row, self.COL_ARTIST).setText(item.artist)
            self.table.item(row, self.COL_TITLE).setText(item.title)
            self.table.item(row, self.COL_GENRE).setText(item.genre)

            status_item = self.table.item(row, self.COL_STATUS)
            status_item.setText(item.status.value.capitalize())
            status_item.setForeground(_status_color(item.status, self.config.theme))

            bar = self.table.cellWidget(row, self.COL_PROGRESS)
            if isinstance(bar, QProgressBar):
                bar.setValue(int(round(item.progress)))

            detail_text = item.message
            if item.status == DownloadStatus.DOWNLOADING and item.speed:
                detail_text = f"{item.speed} · ETA {item.eta}" if item.eta else item.speed
            self.table.item(row, self.COL_DETAIL).setText(detail_text)
        finally:
            self._updating_table = False
        self._refresh_stats()

    def _on_item_edited(self, cell: QTableWidgetItem) -> None:
        if self._updating_table:
            return
        row = cell.row()
        if row < 0 or row >= len(self.tracks):
            return
        track = self.tracks[row]
        if cell.column() == self.COL_ARTIST:
            track.artist = cell.text().strip()
        elif cell.column() == self.COL_TITLE:
            track.title = cell.text().strip()
        elif cell.column() == self.COL_GENRE:
            track.genre = cell.text().strip() or "Sin Clasificar"

    def _autoclassify_queue(self) -> None:
        changed = 0
        self._updating_table = True
        try:
            for row, track in enumerate(self.tracks):
                suggested = suggest_subgenre(track.artist, track.title, fallback="")
                if suggested and suggested != "Sin Clasificar" and suggested != track.genre:
                    track.genre = suggested
                    self.table.item(row, self.COL_GENRE).setText(suggested)
                    changed += 1
        finally:
            self._updating_table = False
        self.append_log(f"Auto-clasificación aplicada: {changed} subgénero(s) actualizados.")

    def _export_csv(self) -> None:
        if not self.tracks:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar cola a CSV",
            str(Path(self.config.output_dir) / "cola_descargas.csv"),
            "CSV (*.csv)",
        )
        if not path:
            return
        export_tracks_to_csv(self.tracks, path)
        self.append_log(f"Cola exportada a: {path}")

    def _remove_selected(self) -> None:
        if self._dl_thread is not None:
            QMessageBox.information(self, "Descarga activa", "Cancelá o esperá a que termine el lote antes de quitar filas.")
            return
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            if 0 <= r < len(self.tracks):
                self.tracks.pop(r)
        self._rebuild_table()

    def _clear_finished(self) -> None:
        if self._dl_thread is not None:
            return
        self.tracks = [
            t for t in self.tracks
            if t.status not in (DownloadStatus.DONE, DownloadStatus.SKIPPED, DownloadStatus.CANCELLED)
        ]
        self._rebuild_table()

    def _rebuild_table(self) -> None:
        self._updating_table = True
        try:
            self.table.setRowCount(0)
            self._row_by_id.clear()
            for row, item in enumerate(self.tracks):
                self.table.insertRow(row)
                self._row_by_id[item.id] = row
                self._populate_row(row, item)
        finally:
            self._updating_table = False
        self._refresh_stats()

    def _refresh_stats(self) -> None:
        done = sum(1 for t in self.tracks if t.status == DownloadStatus.DONE)
        skipped = sum(1 for t in self.tracks if t.status == DownloadStatus.SKIPPED)
        failed = sum(1 for t in self.tracks if t.status == DownloadStatus.FAILED)
        self.card_total.set_value(len(self.tracks))
        self.card_done.set_value(done)
        self.card_skipped.set_value(skipped)
        self.card_failed.set_value(failed)

    def append_log(self, message: str) -> None:
        self.log_view.appendPlainText(message)

    # --- Download execution ---
    def _start_downloads(self) -> None:
        if self._dl_thread is not None:
            return
        to_run = [t for t in self.tracks if t.status in (DownloadStatus.PENDING, DownloadStatus.CANCELLED)]
        if not to_run:
            QMessageBox.information(self, "Sin pendientes", "Agregá canciones o usá 'Reintentar fallidas'.")
            return
        self._launch_batch(to_run)

    def _retry_failed(self) -> None:
        if self._dl_thread is not None:
            return
        failed = [t for t in self.tracks if t.status == DownloadStatus.FAILED]
        if not failed:
            QMessageBox.information(self, "Sin errores", "No hay canciones fallidas para reintentar.")
            return
        for t in failed:
            t.status = DownloadStatus.PENDING
            t.progress = 0.0
            t.message = "En espera de reintento"
            self._update_row(t)
        self._launch_batch(failed)

    def _launch_batch(self, items: list[TrackItem]) -> None:
        self.btn_start.setEnabled(False)
        self.btn_retry.setEnabled(False)
        self.btn_pause.setEnabled(True)
        self.btn_pause.setText("Pausar")
        self.btn_cancel.setEnabled(True)
        self.status_message.emit(f"Descargando {len(items)} canciones...")

        worker = DownloadWorker(self.config, items, skip_duplicates=self.skip_dups_cb.isChecked())
        worker.track_updated.connect(self._update_row)
        worker.log_message.connect(self.append_log)
        worker.finished.connect(self._on_batch_finished)
        self._dl_thread, self._dl_worker = start_worker(worker, self)

    def _toggle_pause(self) -> None:
        if not self._dl_worker:
            return
        if self._dl_worker.engine.is_paused:
            self._dl_worker.resume()
            self.btn_pause.setText("Pausar")
            self.status_message.emit("Descargas reanudadas.")
        else:
            self._dl_worker.pause()
            self.btn_pause.setText("Reanudar")
            self.status_message.emit("Descargas en pausa.")

    def _cancel_downloads(self) -> None:
        if self._dl_worker:
            self._dl_worker.cancel()
            self.btn_cancel.setEnabled(False)
            self.append_log("Cancelando descargas en curso...")

    def _on_batch_finished(self, summary: dict) -> None:
        self._dl_thread = None
        self._dl_worker = None
        self.btn_start.setEnabled(True)
        self.btn_retry.setEnabled(True)
        self.btn_pause.setEnabled(False)
        self.btn_pause.setText("Pausar")
        self.btn_cancel.setEnabled(False)
        self._refresh_stats()
        self.status_message.emit(
            f"Finalizado: {summary.get('done', 0)} OK · {summary.get('skipped', 0)} omitidas · "
            f"{summary.get('failed', 0)} errores"
        )
        self.downloads_completed.emit()

    def apply_theme(self, theme: str) -> None:
        c = get_theme_colors(theme)
        self.card_total.set_accent(c["accent"])
        self.card_done.set_accent(c["success"])
        self.card_skipped.set_accent(c["purple"])
        self.card_failed.set_accent(c["danger"])
        for row, track in enumerate(self.tracks):
            st_item = self.table.item(row, self.COL_STATUS)
            if st_item is not None:
                st_item.setForeground(_status_color(track.status, theme))

    def is_downloading(self) -> bool:
        return self._dl_thread is not None

    def shutdown(self) -> None:
        if self._dl_worker:
            self._dl_worker.cancel()
        if self._dl_thread:
            self._dl_thread.quit()
            self._dl_thread.wait(3000)
