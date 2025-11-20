import sys
import os
import uuid
import cv2
import numpy as np
from datetime import datetime
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QSlider, QFileDialog, QMessageBox,
    QFrame, QSizePolicy, QScrollArea, QSplitter, QStatusBar
)
from PyQt6.QtCore import Qt, QTimer, QRect, pyqtSignal, QPoint
from PyQt6.QtGui import QImage, QColor, QFont, QPainter, QPen, QBrush, QPolygon, QCursor

# ==========================================
# WIDGET D'AFFICHAGE VIDÉO
# ==========================================
class VideoFrame(QWidget):
    def __init__(self):
        super().__init__()
        self.current_frame = None
        self.setMinimumSize(640, 360)
        self.setStyleSheet("background-color: #000000;")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_frame(self, frame):
        if frame is not None:
            self.current_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            self.update()

    def paintEvent(self, event):
        if self.current_frame is not None:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            
            widget_w, widget_h = self.width(), self.height()
            frame_h, frame_w = self.current_frame.shape[:2]
            
            # Ratio conservé
            scale = min(widget_w / frame_w, widget_h / frame_h)
            new_w, new_h = int(frame_w * scale), int(frame_h * scale)
            x, y = (widget_w - new_w) // 2, (widget_h - new_h) // 2
            
            q_image = QImage(self.current_frame.data, frame_w, frame_h, 3 * frame_w, QImage.Format.Format_RGB888)
            painter.drawImage(QRect(x, y, new_w, new_h), q_image)

# ==========================================
# WIDGET TIMELINE (DRAG & DROP)
# ==========================================
class TimelineWidget(QWidget):
    position_changed = pyqtSignal(int)
    selection_changed = pyqtSignal(str)
    clip_moved = pyqtSignal() # Signal émis quand on finit de déplacer un clip

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(120)
        self.setStyleSheet("background-color: #1e1e1e;")
        self.setMouseTracking(True) # Important pour le hover
        
        self.clips = []
        self.total_duration = 10000
        self.cursor_position = 0
        self.selected_clip_id = None
        
        # Config affichage
        self.pixels_per_second = 50
        self.header_height = 30
        self.track_height = 60
        
        # État du Drag & Drop
        self.is_dragging = False
        self.drag_start_x = 0
        self.drag_offset_ms = 0 # Décalage entre le clic et le début du clip
        self.dragging_clip = None

    def set_clips(self, clips):
        self.clips = clips
        self.update_length()
        self.update()

    def update_length(self):
        # Calcule la fin du dernier clip pour ajuster la largeur
        max_end = 0
        for clip in self.clips:
            end = clip.start_time + clip.get_duration()
            if end > max_end: max_end = end
            
        # On garde une marge de 5 secondes minimum à la fin
        duration_sec = max(10, (max_end / 1000) + 5)
        self.total_duration = int(duration_sec * 1000)
        
        width = int(duration_sec * self.pixels_per_second)
        self.setFixedSize(max(self.parent().width(), width), self.height())

    def set_cursor(self, position_ms):
        self.cursor_position = position_ms
        self.update()

    def ms_to_px(self, ms):
        return int((ms / 1000) * self.pixels_per_second)

    def px_to_ms(self, px):
        return int((px / self.pixels_per_second) * 1000)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 1. Fond
        painter.fillRect(self.rect(), QColor("#1e1e1e"))

        # 2. Règle temporelle (Header)
        painter.fillRect(0, 0, self.width(), self.header_height, QColor("#2d2d2d"))
        painter.setPen(QColor("#888888"))
        
        end_sec = int(self.width() / self.pixels_per_second)
        for sec in range(end_sec + 1):
            x = sec * self.pixels_per_second
            if sec % 5 == 0:
                painter.drawLine(x, 0, x, self.header_height)
                painter.drawText(x + 2, 20, f"{sec}s")
            else:
                painter.drawLine(x, self.header_height - 8, x, self.header_height)

        # 3. Clips
        track_y = self.header_height + 15
        
        for clip in self.clips:
            x = self.ms_to_px(clip.start_time)
            w = self.ms_to_px(clip.get_duration())
            rect = QRect(x, track_y, w, self.track_height)
            
            # Style normal vs sélectionné vs drag
            if clip.id == self.selected_clip_id:
                fill_color = QColor("#5c9aff") 
                border_color = QColor("#ffffff")
                if clip == self.dragging_clip:
                    fill_color = QColor("#4a80d6") # Plus foncé quand on drag
            else:
                fill_color = QColor("#3a3a3a")
                border_color = QColor("#555555")

            painter.setBrush(QBrush(fill_color))
            painter.setPen(QPen(border_color, 1))
            painter.drawRoundedRect(rect, 4, 4)

            # Nom du clip
            painter.setPen(QColor("#ffffff"))
            painter.drawText(rect.adjusted(5, 0, -5, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, clip.name)

        # 4. Tête de lecture (Playhead)
        cursor_x = self.ms_to_px(self.cursor_position)
        painter.setPen(QPen(QColor("#ff4444"), 1))
        painter.drawLine(cursor_x, 0, cursor_x, self.height())
        
        painter.setBrush(QBrush(QColor("#ff4444")))
        head = QPolygon([QPoint(cursor_x - 6, 0), QPoint(cursor_x + 6, 0), QPoint(cursor_x, 12)])
        painter.drawPolygon(head)

    def mousePressEvent(self, event):
        pos_ms = self.px_to_ms(event.pos().x())
        
        # Zone des clips (Y)
        track_y_start = self.header_height + 15
        track_y_end = track_y_start + self.track_height
        in_track_zone = track_y_start <= event.pos().y() <= track_y_end
        
        # 1. Clic dans la règle (Header) -> Seek uniquement
        if event.pos().y() <= self.header_height:
            self.cursor_position = max(0, pos_ms)
            self.position_changed.emit(self.cursor_position)
            self.update()
            return

        # 2. Clic dans la zone des pistes -> Sélection ou Drag
        clicked_clip = None
        if in_track_zone:
            for clip in self.clips:
                if clip.start_time <= pos_ms < clip.start_time + clip.get_duration():
                    clicked_clip = clip
                    break
        
        if clicked_clip:
            self.selected_clip_id = clicked_clip.id
            self.selection_changed.emit(clicked_clip.id)
            
            # Initialisation du Drag
            if event.button() == Qt.MouseButton.LeftButton:
                self.is_dragging = True
                self.dragging_clip = clicked_clip
                self.drag_offset_ms = pos_ms - clicked_clip.start_time
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
        else:
            # Clic dans le vide -> Désélectionner et déplacer le curseur
            self.selected_clip_id = None
            self.selection_changed.emit("")
            self.cursor_position = max(0, pos_ms)
            self.position_changed.emit(self.cursor_position)
        
        self.update()

    def mouseMoveEvent(self, event):
        pos_ms = self.px_to_ms(event.pos().x())
        
        # Gestion du Dragging
        if self.is_dragging and self.dragging_clip:
            new_start = pos_ms - self.drag_offset_ms
            # Magnétisme basique : ne pas aller < 0
            if new_start < 0: new_start = 0
            
            self.dragging_clip.start_time = new_start
            self.update_length() # Agrandir la timeline si on pousse à droite
            self.update()
            return

        # Gestion du curseur souris (Hover)
        track_y_start = self.header_height + 15
        track_y_end = track_y_start + self.track_height
        in_track_zone = track_y_start <= event.pos().y() <= track_y_end
        
        hover_clip = False
        if in_track_zone:
            for clip in self.clips:
                if clip.start_time <= pos_ms < clip.start_time + clip.get_duration():
                    hover_clip = True
                    break
        
        if hover_clip:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, event):
        if self.is_dragging:
            self.is_dragging = False
            self.dragging_clip = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.clip_moved.emit() # Signaler que le mouvement est fini
        
        self.update()

# ==========================================
# LOGIQUE MÉTIER (CLIPS)
# ==========================================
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
        cap.release()
        
        self.in_point = 0
        self.out_point = self.total_duration
        self.opacity = 1.0
        self.effects = {'brightness': 0, 'contrast': 0, 'saturation': 0, 'blur': 0}
        
        self._capture = None
    
    def get_duration(self):
        return self.out_point - self.in_point
    
    def _ensure_capture_open(self):
        if self._capture is None or not self._capture.isOpened():
            self._capture = cv2.VideoCapture(self.source_path)
    
    def release_capture(self):
        if self._capture is not None:
            self._capture.release()
            self._capture = None
    
    def get_frame_at(self, time_ms):
        try:
            self._ensure_capture_open()
            actual_time = int(time_ms + self.in_point)
            if actual_time >= self.total_duration: return None
                
            frame_num = int((actual_time / 1000) * self.fps)
            self._capture.set(cv2.CAP_PROP_POS_FRAMES, frame_num)
            ret, frame = self._capture.read()
            
            if ret:
                self._apply_effects(frame)
                return frame
            return None
        except:
            return None
    
    def _apply_effects(self, frame):
        # Optimisation : ne rien faire si les effets sont à 0
        if all(v == 0 for v in self.effects.values()): return

        if self.effects['brightness'] != 0:
            frame[:] = np.clip(frame.astype(float) + self.effects['brightness'] * 2.55, 0, 255).astype(np.uint8)
        
        if self.effects['contrast'] != 0:
            factor = (259 * (self.effects['contrast'] + 255)) / (255 * (259 - self.effects['contrast']))
            frame[:] = np.clip(factor * (frame.astype(float) - 128) + 128, 0, 255).astype(np.uint8)
        
        if self.effects['saturation'] != 0:
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV).astype(np.float32)
            hsv[:, :, 1] = np.clip(hsv[:, :, 1] * (1 + self.effects['saturation'] / 100), 0, 255)
            frame[:] = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)
            
        if self.effects['blur'] > 0:
            k = int(self.effects['blur'] * 2) | 1 
            frame[:] = cv2.GaussianBlur(frame, (k, k), 0)

# ==========================================
# APPLICATION PRINCIPALE
# ==========================================
class VideoEditorApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Éditeur Vidéo - PythonCut")
        self.setGeometry(100, 100, 1600, 900)
        self.setStyleSheet("""
            QMainWindow { background-color: #2b2b2b; color: white; }
            QLabel { color: white; }
            QFrame { border: none; }
            QPushButton { background-color: #444; color: white; border-radius: 4px; padding: 6px; }
            QPushButton:hover { background-color: #555; }
            QSlider::groove:horizontal { border: 1px solid #333; height: 6px; background: #222; }
            QSlider::handle:horizontal { background: #0078d7; width: 14px; margin: -4px 0; border-radius: 7px; }
        """)
        
        self.timeline_clips = []
        self.selected_clip = None
        self.playback_position = 0
        self.is_playing = False
        
        self.playback_timer = QTimer()
        self.playback_timer.timeout.connect(self.update_playback)
        self.last_playback_time = None
        
        self.setup_ui()
        self.render_preview()

    def setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        # Splitter Principal
        main_splitter = QSplitter(Qt.Orientation.Vertical)
        
        # --- Zone Supérieure (Preview & Properties) ---
        top_splitter = QSplitter(Qt.Orientation.Horizontal)
        
        # 1. Preview
        preview_container = QWidget()
        preview_layout = QVBoxLayout(preview_container)
        
        self.video_frame = VideoFrame()
        preview_layout.addWidget(self.video_frame)
        
        transport_layout = QHBoxLayout()
        self.play_btn = QPushButton("▶ Lecture")
        self.play_btn.clicked.connect(self.toggle_playback)
        transport_layout.addWidget(self.play_btn)
        
        self.timecode_label = QLabel("00:00:00")
        self.timecode_label.setFont(QFont("Monospace", 12))
        transport_layout.addWidget(self.timecode_label)
        preview_layout.addLayout(transport_layout)
        
        top_splitter.addWidget(preview_container)
        
        # 2. Propriétés
        props_container = self.setup_properties_panel()
        top_splitter.addWidget(props_container)
        top_splitter.setStretchFactor(0, 2)
        
        main_splitter.addWidget(top_splitter)
        
        # --- Zone Inférieure (Timeline) ---
        bottom_container = QWidget()
        bottom_layout = QVBoxLayout(bottom_container)
        
        # Barre d'outils épurée
        tools = QHBoxLayout()
        
        btn_add = QPushButton("➕ Média")
        btn_add.clicked.connect(self.add_video_clip)
        tools.addWidget(btn_add)
        
        btn_split = QPushButton("✂️ Couper")
        btn_split.clicked.connect(self.split_clip_at_playhead)
        tools.addWidget(btn_split)
        
        btn_del = QPushButton("🗑️ Supprimer")
        btn_del.clicked.connect(self.remove_selected_clip)
        tools.addWidget(btn_del)
        
        tools.addStretch()
        
        # Zoom
        lbl_zoom = QLabel("🔍")
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(10, 150)
        self.zoom_slider.setValue(50)
        self.zoom_slider.setFixedWidth(120)
        self.zoom_slider.valueChanged.connect(self.on_zoom_changed)
        tools.addWidget(lbl_zoom)
        tools.addWidget(self.zoom_slider)
        
        bottom_layout.addLayout(tools)
        
        # Timeline Scrollable
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.timeline_widget = TimelineWidget()
        self.timeline_widget.position_changed.connect(self.on_timeline_seek)
        self.timeline_widget.selection_changed.connect(self.on_clip_selected)
        self.timeline_widget.clip_moved.connect(self.render_preview) # Re-render quand on lâche le clip
        
        self.scroll_area.setWidget(self.timeline_widget)
        bottom_layout.addWidget(self.scroll_area)
        
        main_splitter.addWidget(bottom_container)
        main_splitter.setStretchFactor(0, 6)
        main_splitter.setStretchFactor(1, 4)
        main_layout.addWidget(main_splitter)
        
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)

    def setup_properties_panel(self):
        frame = QFrame()
        frame.setStyleSheet("background-color: #333; padding: 10px;")
        layout = QVBoxLayout(frame)
        
        layout.addWidget(QLabel("<b>PROPRIÉTÉS</b>"))
        self.lbl_clip_name = QLabel("Sélectionner un clip")
        self.lbl_clip_name.setStyleSheet("color: #aaa;")
        layout.addWidget(self.lbl_clip_name)
        layout.addSpacing(10)
        
        self.effect_controls = {}
        
        def create_slider(name, key, v_min, v_max):
            lbl = QLabel(f"{name}: 0")
            sld = QSlider(Qt.Orientation.Horizontal)
            sld.setRange(v_min, v_max)
            sld.valueChanged.connect(lambda v: self.update_effect(key, v, lbl, name))
            layout.addWidget(lbl)
            layout.addWidget(sld)
            self.effect_controls[key] = (lbl, sld)

        create_slider("Luminosité", "brightness", -100, 100)
        create_slider("Contraste", "contrast", -100, 100)
        create_slider("Saturation", "saturation", -100, 100)
        create_slider("Flou", "blur", 0, 50)
        
        layout.addStretch()
        return frame

    def on_timeline_seek(self, pos_ms):
        self.playback_position = pos_ms
        self.update_timecode()
        self.render_preview()

    def on_clip_selected(self, clip_id):
        if not clip_id:
            self.selected_clip = None
            self.lbl_clip_name.setText("Aucun clip sélectionné")
            return

        self.selected_clip = next((c for c in self.timeline_clips if c.id == clip_id), None)
        if self.selected_clip:
            self.lbl_clip_name.setText(f"📹 {self.selected_clip.name}")
            self.refresh_properties_ui()
            self.render_preview()

    def on_zoom_changed(self, value):
        self.timeline_widget.pixels_per_second = value
        self.timeline_widget.update_length()
        self.timeline_widget.update()

    def refresh_properties_ui(self):
        if not self.selected_clip: return
        ef = self.selected_clip.effects
        
        mapping = {
            'brightness': ("Luminosité", ef['brightness']),
            'contrast': ("Contraste", ef['contrast']),
            'saturation': ("Saturation", ef['saturation']),
            'blur': ("Flou", ef['blur'])
        }
        
        for k, (lbl_text, val) in mapping.items():
            lbl, sld = self.effect_controls[k]
            sld.blockSignals(True)
            sld.setValue(int(val))
            sld.blockSignals(False)
            lbl.setText(f"{lbl_text}: {int(val)}")

    def update_effect(self, key, value, label, name):
        if self.selected_clip:
            self.selected_clip.effects[key] = value
            label.setText(f"{name}: {value}")
            self.render_preview()

    def add_video_clip(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Ajouter", "", "Video (*.mp4 *.avi *.mov)")
        if not paths: return
        
        for p in paths:
            # Par défaut, on ajoute à la suite du dernier clip
            start = 0
            if self.timeline_clips:
                last = self.timeline_clips[-1]
                start = last.start_time + last.get_duration() + 100 # Petit espace
            
            try:
                clip = VideoClip(p, start_time=start)
                self.timeline_clips.append(clip)
            except: pass
            
        self.timeline_widget.set_clips(self.timeline_clips)
        self.status_bar.showMessage("Média ajouté")

    def remove_selected_clip(self):
        if self.selected_clip and self.selected_clip in self.timeline_clips:
            self.timeline_clips.remove(self.selected_clip)
            self.selected_clip.release_capture()
            self.selected_clip = None
            self.timeline_widget.set_clips(self.timeline_clips)
            self.render_preview()

    def split_clip_at_playhead(self):
        # Trouver le clip sous la tête de lecture
        target_clip = None
        for clip in self.timeline_clips:
            if clip.start_time <= self.playback_position < clip.start_time + clip.get_duration():
                target_clip = clip
                break
        
        if not target_clip: return

        split_point = int(self.playback_position - target_clip.start_time + target_clip.in_point)
        
        # Empêcher coupes aux extrémités
        if split_point < target_clip.in_point + 50 or split_point > target_clip.out_point - 50:
            return

        # Créer partie droite
        new_clip = VideoClip(target_clip.source_path)
        new_clip.in_point = split_point
        new_clip.out_point = target_clip.out_point
        new_clip.start_time = self.playback_position
        new_clip.effects = target_clip.effects.copy()
        
        # Ajuster partie gauche
        target_clip.out_point = split_point
        
        self.timeline_clips.append(new_clip)
        self.timeline_widget.set_clips(self.timeline_clips)
        self.render_preview()

    def render_preview(self):
        if not self.timeline_clips:
            self.video_frame.set_frame(np.zeros((360, 640, 3), np.uint8))
            return

        # Gestion superposition : on prend le clip le plus "haut" (dernier ajouté) à cette position
        visible_clip = None
        for clip in reversed(self.timeline_clips):
            if clip.start_time <= self.playback_position < clip.start_time + clip.get_duration():
                visible_clip = clip
                break
        
        if visible_clip:
            frame = visible_clip.get_frame_at(self.playback_position - visible_clip.start_time)
            if frame is not None:
                self.video_frame.set_frame(frame)
            else:
                self.video_frame.set_frame(np.zeros((360, 640, 3), np.uint8))
        else:
            self.video_frame.set_frame(np.zeros((360, 640, 3), np.uint8))

    def toggle_playback(self):
        if self.is_playing:
            self.is_playing = False
            self.playback_timer.stop()
            self.play_btn.setText("▶ Lecture")
            self.last_playback_time = None
        else:
            self.is_playing = True
            self.play_btn.setText("⏸ Pause")
            self.last_playback_time = datetime.now()
            self.playback_timer.start(30)

    def update_playback(self):
        if not self.is_playing: return
        now = datetime.now()
        if self.last_playback_time:
            delta = (now - self.last_playback_time).total_seconds() * 1000
            self.playback_position += delta
            
            if self.playback_position >= self.timeline_widget.total_duration:
                self.toggle_playback()
            
            self.timeline_widget.set_cursor(self.playback_position)
            self.update_timecode()
            self.render_preview()
            
            # Auto-scroll timeline si nécessaire
            cursor_px = self.timeline_widget.ms_to_px(self.playback_position)
            scroll_x = self.scroll_area.horizontalScrollBar().value()
            viewport_w = self.scroll_area.viewport().width()
            
            if cursor_px > scroll_x + viewport_w - 50:
                self.scroll_area.horizontalScrollBar().setValue(int(cursor_px - viewport_w * 0.5))
                
        self.last_playback_time = now

    def update_timecode(self):
        seconds = int(self.playback_position / 1000)
        m, s = divmod(seconds, 60)
        h, m = divmod(m, 60)
        self.timecode_label.setText(f"{h:02d}:{m:02d}:{s:02d}")

    def closeEvent(self, event):
        for c in self.timeline_clips: c.release_capture()
        event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = VideoEditorApp()
    window.show()
    sys.exit(app.exec())