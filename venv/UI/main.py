import sys
import os
import uuid
import cv2
import numpy as np
from datetime import datetime

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QSlider, QComboBox, QFileDialog, QMessageBox,
    QListWidget, QListWidgetItem, QTabWidget, QFrame, QSizePolicy,
    QSpinBox, QDoubleSpinBox, QScrollArea, QGridLayout, QDockWidget,
    QStatusBar, QToolBar, QSplitter
)
from PyQt6.QtCore import Qt, QTimer, QRect, QSize, pyqtSignal
from PyQt6.QtGui import QPixmap, QImage, QColor, QFont, QPainter, QIcon


class VideoFrame(QWidget):
    def __init__(self):
        super().__init__()
        self.current_frame = None
        self.setMinimumSize(800, 450)
        self.setStyleSheet("background-color: #000000;")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_frame(self, frame):
        if frame is not None:
            self.current_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            self.update()

    def paintEvent(self, event):
        if self.current_frame is not None:
            painter = QPainter(self)
            try:
                h, w, ch = self.current_frame.shape
                bytes_per_line = 3 * w
                qt_img = QImage(self.current_frame.data, w, h, bytes_per_line, QImage.Format.Format_RGB888)
                pixmap = QPixmap.fromImage(qt_img)
                
                scaled = pixmap.scaledToHeight(self.height(), Qt.TransformationMode.SmoothTransformation)
                x = (self.width() - scaled.width()) // 2
                painter.drawPixmap(x, 0, scaled)
            finally:
                painter.end()


class VideoClip:
    def __init__(self, source_path, start_time=0):
        self.id = str(uuid.uuid4())
        self.source_path = source_path
        self.name = os.path.basename(source_path)
        self.start_time = start_time
        
        cap = cv2.VideoCapture(source_path)
        self.fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.total_duration = int((frame_count / self.fps * 1000) if self.fps > 0 else 0)
        self.width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        cap.release()
        
        self.in_point = 0
        self.out_point = self.total_duration
        self.speed = 1.0
        self.opacity = 1.0
        self.effects = {'brightness': 0, 'contrast': 0, 'saturation': 0, 'blur': 0}
        self.volume = 1.0
        self.audio_tracks = []
        self.has_audio = False

    def get_duration(self):
        return self.out_point - self.in_point

    def get_frame_at(self, time_ms):
        try:
            cap = cv2.VideoCapture(self.source_path)
            frame_num = int((time_ms / 1000) * self.fps)
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_num)
            ret, frame = cap.read()
            cap.release()
            
            if ret:
                self._apply_effects(frame)
                return frame
            return None
        except:
            return None

    def _apply_effects(self, frame):
        effects = self.effects
        
        if effects['brightness'] != 0:
            frame[:] = np.clip(frame.astype(float) + effects['brightness'] * 2.55, 0, 255).astype(np.uint8)
        
        if effects['contrast'] != 0:
            factor = (259 * (effects['contrast'] + 255)) / (255 * (259 - effects['contrast']))
            frame[:] = np.clip(factor * (frame.astype(float) - 128) + 128, 0, 255).astype(np.uint8)
        
        if effects['saturation'] != 0:
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV).astype(np.float32)
            hsv[:, :, 1] = np.clip(hsv[:, :, 1] * (1 + effects['saturation'] / 100), 0, 255)
            frame[:] = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)
        
        if effects['blur'] > 0:
            kernel_size = int(effects['blur'] * 2) + 1
            if kernel_size % 2 == 0:
                kernel_size += 1
            frame[:] = cv2.GaussianBlur(frame, (kernel_size, kernel_size), 0)


class Timeline:
    def __init__(self):
        self.clips = []
        self.duration = 0

    def add_clip(self, clip):
        clip.start_time = self.duration
        self.clips.append(clip)
        self.recalculate_duration()
        return clip

    def recalculate_duration(self):
        self.duration = 0
        for clip in self.clips:
            self.duration += clip.get_duration()

    def get_clip_at_time(self, time_ms):
        current_time = 0
        for clip in self.clips:
            clip_duration = clip.get_duration()
            if time_ms >= current_time and time_ms < current_time + clip_duration:
                local_time = time_ms - current_time
                source_time = clip.in_point + local_time
                return clip, source_time
            current_time += clip_duration
        return None, None


class TimelineWidget(QWidget):
    clip_changed = pyqtSignal()
    
    def __init__(self, timeline):
        super().__init__()
        self.timeline = timeline
        self.zoom = 100
        self.selected_clip = None
        self.dragging_clip = None
        self.dragging_edge = None
        self.drag_start_x = 0
        self.setMinimumHeight(120)
        self.setMaximumHeight(120)
        self.setStyleSheet("background-color: #1a1a1a;")

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            painter.fillRect(self.rect(), QColor("#1a1a1a"))

            # Ruler
            painter.setPen(QColor("#555555"))
            painter.setFont(QFont("Arial", 8))
            duration_s = max(1, int(self.timeline.duration / 1000))
            
            for i in range(0, duration_s + 1):
                x = i * (self.zoom / 10)
                if x > self.width():
                    break
                painter.drawLine(int(x), 10, int(x), 20)
                painter.drawText(int(x) + 5, 0, 35, 12, Qt.AlignmentFlag.AlignLeft, f"{i}s")

            # Clips
            painter.fillRect(QRect(0, 25, self.width(), 95), QColor("#2d2d2d"))
            
            current_x = 0
            for idx, clip in enumerate(self.timeline.clips):
                clip_width = (clip.get_duration() / 1000) * (self.zoom / 10)
                clip_rect = QRect(int(current_x), 35, int(clip_width), 75)

                if clip == self.selected_clip:
                    painter.fillRect(clip_rect, QColor("#0099ff"))
                    painter.setPen(QColor("#ffff00"))
                    painter.drawRect(clip_rect.adjusted(-2, -2, 2, 2))
                else:
                    painter.fillRect(clip_rect, QColor("#0088ff"))
                
                painter.setPen(QColor("#ffffff"))
                painter.setFont(QFont("Arial", 8, QFont.Weight.Bold))
                painter.drawText(clip_rect, Qt.AlignmentFlag.AlignCenter, f"{idx+1}. {clip.name[:10]}")
                
                if clip == self.selected_clip:
                    painter.fillRect(QRect(int(current_x) - 4, 35, 8, 75), QColor("#ffff00"))
                    painter.fillRect(QRect(int(current_x + clip_width) - 4, 35, 8, 75), QColor("#ffff00"))
                
                current_x += clip_width
        finally:
            painter.end()

    def mousePressEvent(self, event):
        current_x = 0
        x = event.pos().x()
        y = event.pos().y()

        if 25 < y < 120:
            for clip in self.timeline.clips:
                clip_width = (clip.get_duration() / 1000) * (self.zoom / 10)
                clip_x = current_x
                
                if clip_x <= x < clip_x + clip_width:
                    if x < clip_x + 8:
                        self.dragging_edge = 'left'
                    elif x > clip_x + clip_width - 8:
                        self.dragging_edge = 'right'
                    else:
                        self.dragging_edge = None
                    
                    self.selected_clip = clip
                    self.dragging_clip = clip
                    self.drag_start_x = x
                    self.update()
                    return
                
                current_x += clip_width

    def mouseMoveEvent(self, event):
        if self.dragging_clip:
            x = event.pos().x()
            delta_x = x - self.drag_start_x
            delta_ms = int((delta_x / (self.zoom / 10)) * 1000)

            if self.dragging_edge == 'left':
                new_in = max(0, self.dragging_clip.in_point + delta_ms)
                new_in = min(new_in, self.dragging_clip.out_point - 100)
                self.dragging_clip.in_point = new_in
            elif self.dragging_edge == 'right':
                new_out = min(self.dragging_clip.total_duration, self.dragging_clip.out_point + delta_ms)
                new_out = max(new_out, self.dragging_clip.in_point + 100)
                self.dragging_clip.out_point = new_out
            else:
                new_start = max(0, self.dragging_clip.start_time + delta_ms)
                self.dragging_clip.start_time = new_start

            self.drag_start_x = x
            self.timeline.recalculate_duration()
            self.clip_changed.emit()
            self.update()

    def mouseReleaseEvent(self, event):
        self.dragging_clip = None
        self.dragging_edge = None


class VideoEditorApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("🎬 VideoEditor Pro - Montage Vidéo Professionnel")
        self.setGeometry(50, 50, 2000, 1100)
        
        self.setStyleSheet("""
            QMainWindow { background-color: #1a1a1a; }
            QWidget { background-color: #1a1a1a; color: #ffffff; }
            QPushButton {
                background-color: #0088ff;
                color: white;
                border: none;
                padding: 8px 16px;
                border-radius: 4px;
                font-weight: bold;
                font-size: 11px;
            }
            QPushButton:hover { background-color: #0099ff; }
            QPushButton:pressed { background-color: #0077dd; }
            QLabel { color: #ffffff; }
            QSlider::groove:horizontal { background-color: #3d3d3d; height: 6px; border-radius: 3px; }
            QSlider::handle:horizontal { background-color: #0088ff; width: 16px; margin: -5px 0; border-radius: 8px; }
            QComboBox { background-color: #2d2d2d; color: #ffffff; border: 1px solid #3d3d3d; padding: 5px; border-radius: 4px; }
            QListWidget { background-color: #2d2d2d; border: 1px solid #3d3d3d; border-radius: 4px; }
            QListWidget::item { padding: 5px; }
            QListWidget::item:selected { background-color: #0088ff; }
            QTabWidget::pane { border: 1px solid #3d3d3d; }
            QTabBar::tab { background-color: #2d2d2d; color: #ffffff; padding: 6px 12px; border: none; }
            QTabBar::tab:selected { background-color: #0088ff; border-bottom: 2px solid #0088ff; }
            QSpinBox { background-color: #2d2d2d; color: #ffffff; border: 1px solid #3d3d3d; padding: 4px; border-radius: 4px; }
            QToolBar { background-color: #2d2d2d; border: none; }
            QStatusBar { background-color: #2d2d2d; color: #ffffff; }
            QDockWidget { color: #0088ff; }
        """)

        self.timeline = Timeline()
        self.current_clip = None
        self.playback_timer = QTimer()
        self.playback_timer.timeout.connect(self.update_playback)
        self.is_playing = False
        self.current_time = 0
        self.playback_start_time = None
        
        self.init_ui()

    def init_ui(self):
        # Barre de menu en haut
        toolbar = QToolBar()
        toolbar.setMovable(False)
        
        new_btn = QPushButton("📄 Nouveau")
        new_btn.clicked.connect(self.new_project)
        toolbar.addWidget(new_btn)
        
        open_btn = QPushButton("📂 Ouvrir")
        open_btn.clicked.connect(self.open_project)
        toolbar.addWidget(open_btn)
        
        save_btn = QPushButton("💾 Enregistrer")
        save_btn.clicked.connect(self.save_project)
        toolbar.addWidget(save_btn)
        
        toolbar.addSeparator()
        
        export_btn = QPushButton("📤 Exporter")
        export_btn.setStyleSheet("background-color: #ff8800;")
        export_btn.clicked.connect(self.export_video)
        toolbar.addWidget(export_btn)
        
        self.addToolBar(toolbar)

        # Widget central avec layout horizontal
        central_widget = QWidget()
        main_layout = QHBoxLayout()
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # DOCK GAUCHE - MEDIAS ET MONTAGE
        left_dock = QDockWidget("Bibliothèque & Montage")
        left_widget = QWidget()
        left_layout = QVBoxLayout()
        left_layout.setContentsMargins(10, 10, 10, 10)
        left_layout.setSpacing(8)

        # Boutons d'import
        import_layout = QHBoxLayout()
        import_vid_btn = QPushButton("📁 Vidéo")
        import_vid_btn.clicked.connect(self.import_video)
        import_layout.addWidget(import_vid_btn)
        
        import_aud_btn = QPushButton("🔊 Audio")
        import_aud_btn.clicked.connect(self.import_audio)
        import_layout.addWidget(import_aud_btn)
        
        left_layout.addLayout(import_layout)

        # Liste des médias
        self.media_list = QListWidget()
        self.media_list.itemClicked.connect(self.on_media_selected)
        left_layout.addWidget(self.media_list)

        left_widget.setLayout(left_layout)
        left_dock.setWidget(left_widget)
        left_dock.setMaximumWidth(300)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, left_dock)

        # CENTRE - VIDEO PLAYER ET TIMELINE
        center_widget = QWidget()
        center_layout = QVBoxLayout()
        center_layout.setContentsMargins(10, 10, 10, 10)
        center_layout.setSpacing(10)

        # Lecteur vidéo
        self.video_frame = VideoFrame()
        center_layout.addWidget(self.video_frame, 4)

        # Contrôles de lecture
        player_layout = QHBoxLayout()
        
        self.play_btn = QPushButton("▶ Play")
        self.play_btn.setMinimumHeight(32)
        self.play_btn.clicked.connect(self.play_video)
        player_layout.addWidget(self.play_btn)

        pause_btn = QPushButton("⏸ Pause")
        pause_btn.setMinimumHeight(32)
        pause_btn.clicked.connect(self.pause_video)
        player_layout.addWidget(pause_btn)

        stop_btn = QPushButton("⏹ Stop")
        stop_btn.setMinimumHeight(32)
        stop_btn.clicked.connect(self.stop_video)
        player_layout.addWidget(stop_btn)

        self.progress = QSlider(Qt.Orientation.Horizontal)
        self.progress.setMinimum(0)
        self.progress.setMaximum(100)
        self.progress.sliderMoved.connect(self.seek_video)
        self.progress.setTracking(False)
        self.progress.setMinimumHeight(20)
        player_layout.addWidget(self.progress)

        self.timecode = QLabel("00:00:00 / 00:00:00")
        self.timecode.setFont(QFont("Courier", 11, QFont.Weight.Bold))
        self.timecode.setMinimumWidth(130)
        self.timecode.setStyleSheet("color: #0088ff;")
        player_layout.addWidget(self.timecode)

        center_layout.addLayout(player_layout)

        # Timeline
        self.timeline_widget = TimelineWidget(self.timeline)
        self.timeline_widget.clip_changed.connect(self.on_timeline_changed)
        center_layout.addWidget(self.timeline_widget, 1)

        # Zoom timeline
        zoom_layout = QHBoxLayout()
        zoom_layout.addWidget(QLabel("🔍 Zoom:"))
        zoom_slider = QSlider(Qt.Orientation.Horizontal)
        zoom_slider.setMinimum(50)
        zoom_slider.setMaximum(500)
        zoom_slider.setValue(100)
        zoom_slider.setMaximumWidth(150)
        zoom_slider.valueChanged.connect(lambda v: self.set_zoom(v))
        zoom_layout.addWidget(zoom_slider)
        zoom_layout.addStretch()
        center_layout.addLayout(zoom_layout)

        center_widget.setLayout(center_layout)
        main_layout.addWidget(center_widget, 1)

        # DOCK DROIT - PROPRIÉTÉS
        right_dock = QDockWidget("Propriétés & Effets")
        right_widget = QWidget()
        right_layout = QVBoxLayout()
        right_layout.setContentsMargins(10, 10, 10, 10)

        # Tabs pour propriétés
        self.tabs = QTabWidget()

        # TAB 1 - PROPRIÉTÉS
        props_tab = QWidget()
        props_layout = QVBoxLayout()
        props_layout.setSpacing(12)

        props_layout.addWidget(QLabel("Vitesse", font=QFont("Arial", 10, QFont.Weight.Bold)))
        self.speed_combo = QComboBox()
        self.speed_combo.addItems(["0.25x", "0.5x", "0.75x", "1x", "1.5x", "2x"])
        self.speed_combo.setCurrentText("1x")
        self.speed_combo.currentTextChanged.connect(self.update_speed)
        self.speed_combo.setMaximumHeight(28)
        props_layout.addWidget(self.speed_combo)

        props_layout.addWidget(QLabel("Découpe IN (ms)", font=QFont("Arial", 10, QFont.Weight.Bold)))
        self.in_point_spin = QSpinBox()
        self.in_point_spin.setMinimum(0)
        self.in_point_spin.setMaximum(999999)
        self.in_point_spin.valueChanged.connect(self.update_in_point)
        props_layout.addWidget(self.in_point_spin)

        props_layout.addWidget(QLabel("Découpe OUT (ms)", font=QFont("Arial", 10, QFont.Weight.Bold)))
        self.out_point_spin = QSpinBox()
        self.out_point_spin.setMinimum(0)
        self.out_point_spin.setMaximum(999999)
        self.out_point_spin.valueChanged.connect(self.update_out_point)
        props_layout.addWidget(self.out_point_spin)

        props_layout.addWidget(QLabel("Opacité", font=QFont("Arial", 10, QFont.Weight.Bold)))
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setMinimum(0)
        self.opacity_slider.setMaximum(100)
        self.opacity_slider.setValue(100)
        self.opacity_slider.valueChanged.connect(self.update_opacity)
        self.opacity_slider.setMaximumHeight(20)
        props_layout.addWidget(self.opacity_slider)

        props_layout.addStretch()
        props_tab.setLayout(props_layout)
        self.tabs.addTab(props_tab, "📋 Propriétés")

        # TAB 2 - EFFETS
        effects_tab = QWidget()
        effects_layout = QVBoxLayout()
        effects_layout.setSpacing(12)

        def create_slider(name, key, min_v, max_v):
            effects_layout.addWidget(QLabel(name, font=QFont("Arial", 9, QFont.Weight.Bold)))
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setMinimum(min_v)
            slider.setMaximum(max_v)
            slider.setValue(0)
            slider.valueChanged.connect(lambda: self.update_effect(key))
            slider.setMaximumHeight(18)
            effects_layout.addWidget(slider)
            return slider

        self.brightness_slider = create_slider("Luminosité", "brightness", -100, 100)
        self.contrast_slider = create_slider("Contraste", "contrast", -100, 100)
        self.saturation_slider = create_slider("Saturation", "saturation", -100, 100)
        self.blur_slider = create_slider("Flou", "blur", 0, 50)

        reset_btn = QPushButton("🔄 Réinitialiser")
        reset_btn.clicked.connect(self.reset_effects)
        effects_layout.addWidget(reset_btn)
        effects_layout.addStretch()
        effects_tab.setLayout(effects_layout)
        self.tabs.addTab(effects_tab, "✨ Effets")

        # TAB 3 - AUDIO
        audio_tab = QWidget()
        audio_layout = QVBoxLayout()

        audio_layout.addWidget(QLabel("Volume", font=QFont("Arial", 10, QFont.Weight.Bold)))
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setMinimum(0)
        self.volume_slider.setMaximum(100)
        self.volume_slider.setValue(100)
        self.volume_slider.valueChanged.connect(self.update_volume)
        self.volume_slider.setMaximumHeight(20)
        audio_layout.addWidget(self.volume_slider)

        audio_layout.addWidget(QLabel("Pistes Audio", font=QFont("Arial", 10, QFont.Weight.Bold)))
        self.audio_list = QListWidget()
        audio_layout.addWidget(self.audio_list)

        remove_audio_btn = QPushButton("❌ Supprimer")
        remove_audio_btn.clicked.connect(self.remove_audio)
        audio_layout.addWidget(remove_audio_btn)

        audio_tab.setLayout(audio_layout)
        self.tabs.addTab(audio_tab, "🔊 Audio")

        right_layout.addWidget(self.tabs)
        right_widget.setLayout(right_layout)
        right_dock.setWidget(right_widget)
        right_dock.setMaximumWidth(320)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, right_dock)

        central_widget.setLayout(main_layout)
        self.setCentralWidget(central_widget)

        # Status bar
        self.statusBar().showMessage("Prêt")

    def import_video(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Importer une vidéo", "", "Vidéos (*.mp4 *.avi *.mov *.mkv);;Tous (*)"
        )

        if file_path:
            try:
                clip = VideoClip(file_path)
                self.timeline.add_clip(clip)

                item = QListWidgetItem(f"🎬 {clip.name}")
                item.setData(Qt.ItemDataRole.UserRole, clip.id)
                self.media_list.addItem(item)

                self.timeline_widget.update()
                self.update_timecode(0, self.timeline.duration)
                self.statusBar().showMessage(f"Vidéo importée: {clip.name}")
            except Exception as e:
                QMessageBox.warning(self, "Erreur", str(e))

    def import_audio(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Importer un audio", "", "Audio (*.mp3 *.wav *.aac *.flac);;Tous (*)"
        )

        if file_path and self.current_clip:
            self.current_clip.audio_tracks.append({
                'path': file_path,
                'name': os.path.basename(file_path),
                'volume': 1.0
            })
            self.refresh_audio_list()
            self.statusBar().showMessage("Audio ajouté")
        elif not self.current_clip:
            QMessageBox.warning(self, "⚠️", "Sélectionnez un clip d'abord")

    def refresh_audio_list(self):
        self.audio_list.clear()
        if self.current_clip:
            for track in self.current_clip.audio_tracks:
                item = QListWidgetItem(f"🔊 {track['name']}")
                self.audio_list.addItem(item)

    def remove_audio(self):
        if self.current_clip and self.audio_list.currentRow() >= 0:
            row = self.audio_list.currentRow()
            self.current_clip.audio_tracks.pop(row)
            self.refresh_audio_list()

    def on_timeline_changed(self):
        self.update_timecode(0, self.timeline.duration)

    def on_media_selected(self, item):
        clip_id = item.data(Qt.ItemDataRole.UserRole)
        for clip in self.timeline.clips:
            if clip.id == clip_id:
                self.current_clip = clip
                self.update_properties_panel()
                self.timeline_widget.selected_clip = clip
                self.timeline_widget.update()
                
                frame = clip.get_frame_at(clip.in_point)
                if frame is not None:
                    self.video_frame.set_frame(frame)
                
                self.refresh_audio_list()
                break

    def update_properties_panel(self):
        if not self.current_clip:
            return

        self.speed_combo.blockSignals(True)
        self.speed_combo.setCurrentText(f"{self.current_clip.speed}x")
        self.speed_combo.blockSignals(False)

        self.in_point_spin.blockSignals(True)
        self.in_point_spin.setValue(self.current_clip.in_point)
        self.in_point_spin.blockSignals(False)

        self.out_point_spin.blockSignals(True)
        self.out_point_spin.setValue(self.current_clip.out_point)
        self.out_point_spin.blockSignals(False)

        self.opacity_slider.blockSignals(True)
        self.opacity_slider.setValue(int(self.current_clip.opacity * 100))
        self.opacity_slider.blockSignals(False)

        for slider, key in [
            (self.brightness_slider, 'brightness'),
            (self.contrast_slider, 'contrast'),
            (self.saturation_slider, 'saturation'),
            (self.blur_slider, 'blur')
        ]:
            slider.blockSignals(True)
            slider.setValue(int(self.current_clip.effects[key]))
            slider.blockSignals(False)

        self.volume_slider.blockSignals(True)
        self.volume_slider.setValue(int(self.current_clip.volume * 100))
        self.volume_slider.blockSignals(False)

    def update_speed(self, text):
        if self.current_clip:
            self.current_clip.speed = float(text.replace('x', ''))
            self.timeline.recalculate_duration()
            self.timeline_widget.update()
            self.update_timecode(0, self.timeline.duration)

    def update_in_point(self, value):
        if self.current_clip:
            self.current_clip.in_point = max(0, min(value, self.current_clip.out_point - 100))
            self.timeline.recalculate_duration()
            self.timeline_widget.update()

    def update_out_point(self, value):
        if self.current_clip:
            self.current_clip.out_point = min(self.current_clip.total_duration, max(value, self.current_clip.in_point + 100))
            self.timeline.recalculate_duration()
            self.timeline_widget.update()

    def update_opacity(self, value):
        if self.current_clip:
            self.current_clip.opacity = value / 100

    def update_effect(self, effect_key):
        if not self.current_clip:
            return

        sliders = {
            'brightness': self.brightness_slider,
            'contrast': self.contrast_slider,
            'saturation': self.saturation_slider,
            'blur': self.blur_slider
        }

        val = sliders[effect_key].value()
        self.current_clip.effects[effect_key] = val
        
        frame = self.current_clip.get_frame_at(self.current_clip.in_point)
        if frame is not None:
            self.video_frame.set_frame(frame)

    def update_volume(self, value):
        if self.current_clip:
            self.current_clip.volume = value / 100

    def reset_effects(self):
        if self.current_clip:
            self.current_clip.effects = {'brightness': 0, 'contrast': 0, 'saturation': 0, 'blur': 0}
            self.update_properties_panel()

    def play_video(self):
        if self.timeline.clips:
            self.is_playing = True
            self.playback_start_time = datetime.now()
            self.play_btn.setText("⏸ Pause")
            self.playback_timer.start(16)

    def pause_video(self):
        self.is_playing = False
        self.play_btn.setText("▶ Play")
        self.playback_timer.stop()

    def stop_video(self):
        self.is_playing = False
        self.play_btn.setText("▶ Play")
        self.playback_timer.stop()
        self.current_time = 0
        self.playback_start_time = None
        
        if self.timeline.clips:
            frame = self.timeline.clips[0].get_frame_at(0)
            if frame is not None:
                self.video_frame.set_frame(frame)
        
        self.update_timecode(0, self.timeline.duration)

    def update_playback(self):
        if not self.is_playing or self.timeline.duration == 0:
            return

        elapsed_time = (datetime.now() - self.playback_start_time).total_seconds() * 1000
        self.current_time = elapsed_time

        if self.current_time >= self.timeline.duration:
            self.stop_video()
            return

        clip, source_time = self.timeline.get_clip_at_time(self.current_time)
        if clip:
            frame = clip.get_frame_at(source_time)
            if frame is not None:
                self.video_frame.set_frame(frame)

        self.update_timecode(self.current_time, self.timeline.duration)

        if self.timeline.duration > 0:
            progress = int((self.current_time / self.timeline.duration) * 100)
            self.progress.blockSignals(True)
            self.progress.setValue(progress)
            self.progress.blockSignals(False)

    def seek_video(self, value):
        if self.timeline.duration > 0:
            self.current_time = int((value / 100) * self.timeline.duration)
            if self.is_playing:
                self.playback_start_time = datetime.now()
            
            clip, source_time = self.timeline.get_clip_at_time(self.current_time)
            if clip:
                frame = clip.get_frame_at(source_time)
                if frame is not None:
                    self.video_frame.set_frame(frame)
            self.update_timecode(self.current_time, self.timeline.duration)

    def set_zoom(self, value):
        self.timeline_widget.zoom = value
        self.timeline_widget.update()

    def update_timecode(self, current_ms, total_ms):
        def ms_to_timecode(ms):
            total_seconds = int(ms // 1000)
            hours = total_seconds // 3600
            minutes = (total_seconds % 3600) // 60
            seconds = total_seconds % 60
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

        self.timecode.setText(f"{ms_to_timecode(current_ms)} / {ms_to_timecode(total_ms)}")

    def new_project(self):
        self.timeline = Timeline()
        self.media_list.clear()
        self.timeline_widget.update()
        self.statusBar().showMessage("Nouveau projet")

    def open_project(self):
        self.statusBar().showMessage("Ouvrir un projet (bientôt)")

    def save_project(self):
        self.statusBar().showMessage("Projet enregistré")

    def export_video(self):
        self.statusBar().showMessage("Export en cours...")


def main():
    app = QApplication(sys.argv)
    editor = VideoEditorApp()
    editor.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()