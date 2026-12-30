"""rekordbox export view: generate M3U8 playlists and DJ_PLAYLISTS XML collection."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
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
from musicdownloader.core.library import scan_library
from musicdownloader.core.models import LibraryTrack
from musicdownloader.core.rekordbox import export_m3u8_playlists, export_rekordbox_xml


class RekordboxView(QWidget):
    """Export clean playlists and XML collection directly compatible with rekordbox."""

    status_message = Signal(str)

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self.tracks: list[LibraryTrack] = []
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 14)
        root.setSpacing(12)

        title = QLabel("Exportar a rekordbox")
        title.setObjectName("SectionTitle")
        subtitle = QLabel("Generá playlists .m3u8 por subgénero o un archivo XML completo con Artist, Title, Genre y playlists listas para importar.")
        subtitle.setObjectName("SectionSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        # Export dir card
        dest_box = QGroupBox("Carpeta de exportación")
        dest_layout = QHBoxLayout(dest_box)
        default_export = self.config.rekordbox_export_dir or str(Path(self.config.output_dir) / "rekordbox_export")
        self.export_dir_input = QLineEdit(default_export)
        btn_browse = QPushButton("Elegir...")
        btn_browse.clicked.connect(self._choose_export_dir)
        btn_refresh = QPushButton("Actualizar desde biblioteca")
        btn_refresh.clicked.connect(self._rescan_library)
        dest_layout.addWidget(self.export_dir_input, 1)
        dest_layout.addWidget(btn_browse)
        dest_layout.addWidget(btn_refresh)
        root.addWidget(dest_box)

        # Options
        opts_row = QHBoxLayout()
        self.cb_include_all = QCheckBox("Incluir playlist maestra '00 - Toda la Biblioteca.m3u8'")
        self.cb_include_all.setChecked(True)
        self.cb_relative = QCheckBox("Usar rutas relativas en .m3u8")
        self.cb_relative.setChecked(False)
        self.folder_name_input = QLineEdit("MusicDownloader")
        self.folder_name_input.setMaximumWidth(200)
        opts_row.addWidget(self.cb_include_all)
        opts_row.addWidget(self.cb_relative)
        opts_row.addStretch(1)
        opts_row.addWidget(QLabel("Carpeta raíz XML:"))
        opts_row.addWidget(self.folder_name_input)
        root.addLayout(opts_row)

        # Preview table
        self.table = QTableWidget(0, 2)
        self.table.setAlternatingRowColors(True)
        self.table.setHorizontalHeaderLabels(["Playlist / Subgénero", "Cantidad de pistas válidas"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        root.addWidget(self.table, 1)

        # Export buttons
        btns = QHBoxLayout()
        btns.setSpacing(10)
        btn_m3u8 = QPushButton("Exportar playlists .m3u8")
        btn_m3u8.setObjectName("PrimaryButton")
        btn_m3u8.setMinimumHeight(40)
        btn_m3u8.clicked.connect(self._export_m3u8)

        btn_xml = QPushButton("Exportar colección XML (rekordbox)")
        btn_xml.setObjectName("SuccessButton")
        btn_xml.setMinimumHeight(40)
        btn_xml.clicked.connect(self._export_xml)

        btns.addWidget(btn_m3u8)
        btns.addWidget(btn_xml)
        btns.addStretch(1)
        root.addLayout(btns)

        # Instructions card
        guide = QFrame()
        guide.setObjectName("Card")
        gl = QVBoxLayout(guide)
        gl.setContentsMargins(14, 12, 14, 12)
        gtitle = QLabel("Cómo importarlo en rekordbox (sin editar tags a mano)")
        gtitle.setStyleSheet("font-weight: 700; color: #38bdf8;")
        gbody = QLabel(
            "1. Con XML (recomendado): abrí rekordbox → Preferencias → Avanzado → Base de datos → "
            "seleccioná el archivo rekordbox_collection.xml en 'Imported Library'. Luego abrí el panel "
            "rekordbox xml a la izquierda, hacé clic derecho en la carpeta y elegí 'Import Playlist'.\n"
            "2. Con .m3u8: simplemente arrastrá los archivos .m3u8 al árbol de Playlists de rekordbox.\n"
            "3. Tip: si actualizaste tags de pistas ya importadas, seleccionalas → clic derecho → Reload Tags."
        )
        gbody.setWordWrap(True)
        gbody.setObjectName("MutedLabel")
        gl.addWidget(gtitle)
        gl.addWidget(gbody)
        root.addWidget(guide)

    def set_tracks(self, tracks: list[LibraryTrack]) -> None:
        self.tracks = list(tracks)
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        valid = [t for t in self.tracks if not t.is_corrupt]
        counts = Counter((t.genre or t.folder_genre or "Sin Clasificar").strip() for t in valid)
        self.table.setRowCount(len(counts))
        for row, (genre, count) in enumerate(sorted(counts.items())):
            g_item = QTableWidgetItem(genre)
            g_item.setFlags(g_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            c_item = QTableWidgetItem(str(count))
            c_item.setFlags(c_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, 0, g_item)
            self.table.setItem(row, 1, c_item)

    def _choose_export_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Elegir carpeta de exportación", self.export_dir_input.text())
        if chosen:
            self.export_dir_input.setText(chosen)
            self.config.rekordbox_export_dir = chosen
            self.config.save()

    def _ensure_tracks(self) -> bool:
        if self.tracks:
            return True
        if Path(self.config.output_dir).exists():
            self._rescan_library()
        return bool(self.tracks)

    def _rescan_library(self) -> None:
        folder = Path(self.config.output_dir)
        if not folder.exists():
            QMessageBox.information(self, "Sin biblioteca", f"No existe la carpeta de descargas:\n{folder}")
            return
        self.tracks = scan_library(folder, min_valid_size_kb=self.config.min_valid_size_kb)
        self._refresh_preview()
        self.status_message.emit(f"Vista rekordbox actualizada ({len(self.tracks)} pistas).")

    def _export_m3u8(self) -> None:
        if not self._ensure_tracks():
            QMessageBox.information(self, "Sin pistas", "Escaneá primero tu biblioteca en la pestaña Biblioteca.")
            return
        export_dir = self.export_dir_input.text().strip()
        created = export_m3u8_playlists(
            self.tracks,
            export_dir,
            include_all_playlist=self.cb_include_all.isChecked(),
            use_relative_paths=self.cb_relative.isChecked(),
        )
        self.config.rekordbox_export_dir = export_dir
        self.config.save()
        QMessageBox.information(
            self,
            "Playlists exportadas",
            f"Se generaron {len(created)} archivo(s) .m3u8 en:\n{export_dir}",
        )
        self.status_message.emit(f"Exportadas {len(created)} playlists .m3u8.")

    def _export_xml(self) -> None:
        if not self._ensure_tracks():
            QMessageBox.information(self, "Sin pistas", "Escaneá primero tu biblioteca en la pestaña Biblioteca.")
            return
        export_dir = Path(self.export_dir_input.text().strip())
        out_xml = export_dir / "rekordbox_collection.xml"
        export_rekordbox_xml(
            self.tracks,
            out_xml,
            root_folder_name=self.folder_name_input.text().strip() or "MusicDownloader",
        )
        self.config.rekordbox_export_dir = str(export_dir)
        self.config.save()
        QMessageBox.information(
            self,
            "XML de rekordbox generado",
            f"Archivo creado correctamente en:\n{out_xml}",
        )
        self.status_message.emit(f"XML exportado: {out_xml}")
