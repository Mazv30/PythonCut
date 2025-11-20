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
from PyQt6.QtGui import QImage, QColor, QFont, QPainter, QPen, QBrush, QPolygon, QCursor, QAction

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
        else:
            self.current_frame = None
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        
        if self.current_frame is not None:
            widget_w, widget_h = self.width(), self.height()
            frame_h, frame_w = self.current_frame.shape[:2]
            
            # Ratio conservé
            scale = min(widget_w / frame_w, widget_h / frame_h)
            new_w, new_h = int(frame_w * scale), int(frame_h * scale)
            x, y = (widget_w - new_w) // 2, (widget_h - new_h) // 2
            
            q_image = QImage(self.current_frame.data, frame_w, frame_h, 3 * frame_w, QImage.Format.Format_RGB888)
            painter.drawImage(QRect(x, y, new_w, new_h), q_image)
        else:
            # Écran noir si pas d'image
            painter.fillRect(self.rect(), QColor("#000000"))

# ==========================================
# WIDGET TIMELINE (ANTI-COLLISION)
# ==========================================
class TimelineWidget(QWidget):
    position_changed = pyqtSignal(int)
    selection_changed = pyqtSignal(str)
    clip_moved = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(140)
        self.setStyleSheet("background-color: #1e1e1e;")
        self.setMouseTracking(True)
        
        self.clips = []
        self.total_duration = 10000
        self.cursor_position = 0
        self.selected_clip_id = None
        
        self.pixels_per_second = 50
        self.header_height = 30
        self.track_height = 70
        
        # Variables Drag & Drop
        self.is_dragging = False
        self.drag_start_x = 0
        self.drag_offset_ms = 0
        self.dragging_clip = None
        
        # Limites de déplacement (Collision)
        self.drag_min_limit = 0
        self.drag_max_limit = float('inf')

    def set_clips(self, clips):
        self.clips = clips
        self.update_length()
        self.update()

    def update_length(self):
        max_end = 0
        for clip in self.clips:
            end = clip.start_time + clip.get_duration()
            if end > max_end: max_end = end
            
        duration_sec = max(10, (max_end / 1000) + 5)
        self.total_duration = int(duration_sec * 1000)
        
        # Ajuster la largeur du widget pour le scroll
        width = int(duration_sec * self.pixels_per_second)
        # On s'assure que le widget est au moins aussi large que la fenêtre
        parent_width = self.parent().width() if self.parent() else 800
        self.setFixedSize(max(parent_width, width), self.height())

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

        # 2. Règle temporelle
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
        
        # On dessine les clips
        for clip in self.clips:
            x = self.ms_to_px(clip.start_time)
            w = self.ms_to_px(clip.get_duration())
            rect = QRect(x, track_y, w, self.track_height)
            
            if clip.id == self.selected_clip_id:
                fill_color = QColor("#5c9aff") 
                border_color = QColor("#ffffff")
                if clip == self.dragging_clip:
                    fill_color = QColor("#4a80d6")
            else:
                fill_color = QColor("#3a3a3a")
                border_color = QColor("#555555")

            painter.setBrush(QBrush(fill_color))
            painter.setPen(QPen(border_color, 1))
            painter.drawRoundedRect(rect, 4, 4)

            # Nom du clip + Infos
            painter.setPen(QColor("#ffffff"))
            font = painter.font()
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(rect.adjusted(5, 5, -5, 0), Qt.AlignmentFlag.AlignLeft, clip.name)
            
            # Durée
            font.setBold(False)
            font.setPointSize(8)
            painter.setFont(font)
            dur_txt = f"{clip.get_duration()/1000:.1f}s"
            painter.drawText(rect.adjusted(5, 20, -5, 0), Qt.AlignmentFlag.AlignLeft, dur_txt)

        # 4. Tête de lecture
        cursor_x = self.ms_to_px(self.cursor_position)
        painter.setPen(QPen(QColor("#ff4444"), 1))
        painter.drawLine(cursor_x, 0, cursor_x, self.height())
        
        painter.setBrush(QBrush(QColor("#ff4444")))
        head = QPolygon([QPoint(cursor_x - 6, 0), QPoint(cursor_x + 6, 0), QPoint(cursor_x, 12)])
        painter.drawPolygon(head)

    def mousePressEvent(self, event):
        pos_ms = self.px_to_ms(event.pos().x())
        
        # Zone des clips
        track_y_start = self.header_height + 15
        track_y_end = track_y_start + self.track_height
        in_track_zone = track_y_start <= event.pos().y() <= track_y_end
        
        # Clic Header -> Seek
        if event.pos().y() <= self.header_height:
            self.cursor_position = max(0, pos_ms)
            self.position_changed.emit(self.cursor_position)
            self.update()
            return

        # Clic Track -> Select / Drag
        clicked_clip = None
        if in_track_zone:
            for clip in self.clips:
                if clip.start_time <= pos_ms < clip.start_time + clip.get_duration():
                    clicked_clip = clip
                    break
        
        if clicked_clip:
            self.selected_clip_id = clicked_clip.id
            self.selection_changed.emit(clicked_clip.id)
            
            if event.button() == Qt.MouseButton.LeftButton:
                self.is_dragging = True
                self.dragging_clip = clicked_clip
                self.drag_offset_ms = pos_ms - clicked_clip.start_time
                
                # === CALCUL DES LIMITES DE COLLISION ===
                # On trie les clips par temps pour trouver les voisins
                sorted_clips = sorted(self.clips, key=lambda c: c.start_time)
                idx = sorted_clips.index(clicked_clip)
                
                # Voisin de gauche (Limite min)
                if idx > 0:
                    prev_clip = sorted_clips[idx - 1]
                    self.drag_min_limit = prev_clip.start_time + prev_clip.get_duration()
                else:
                    self.drag_min_limit = 0 # Début de la timeline
                
                # Voisin de droite (Limite max)
                if idx < len(sorted_clips) - 1:
                    next_clip = sorted_clips[idx + 1]
                    # Le clip ne peut pas aller plus loin que : début du suivant - sa propre durée
                    self.drag_max_limit = next_clip.start_time - clicked_clip.get_duration()
                else:
                    self.drag_max_limit = float('inf') # Pas de limite à droite

                self.setCursor(Qt.CursorShape.ClosedHandCursor)
        else:
            self.selected_clip_id = None
            self.selection_changed.emit("")
            # Seek si on clique dans le vide
            self.cursor_position = max(0, pos_ms)
            self.position_changed.emit(self.cursor_position)
        
        self.update()

    def mouseMoveEvent(self, event):
        pos_ms = self.px_to_ms(event.pos().x())
        
        if self.is_dragging and self.dragging_clip:
            # Position théorique
            raw_start = pos_ms - self.drag_offset_ms
            
            # Application des limites (Anti-Overlap)
            new_start = max(self.drag_min_limit, min(self.drag_max_limit, raw_start))
            
            self.dragging_clip.start_time = int(new_start)
            self.update_length()
            self.update()
            return

        # Hover effect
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
            self.clip_moved.emit()
        
        self.update()

# ==========================================
# LOGIQUE MÉTIER
# ==========================================
class VideoClip:
    def __init__(self, source_path, start_time=0):
        self.id = str(uuid.uuid4())
        self.source_path = source_path
        self.name = os.path.basename(source_path)
        self.start_time = int(start_time)
        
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
        self.setWindowTitle("Éditeur Vidéo Pro - PythonCut")
        self.setGeometry(100, 100, 1600, 900)
        self.setStyleSheet("""
            QMainWindow { background-color: #2b2b2b; color: white; }
            QMenuBar { background-color: #2b2b2b; color: white; }
            QMenuBar::item:selected { background-color: #3a3a3a; }
            QMenu { background-color: #333; color: white; border: 1px solid #555; }
            QMenu::item:selected { background-color: #0078d7; }
            QLabel { color: white; }
            QPushButton { background-color: #444; color: white; border: none; border-radius: 4px; padding: 8px; }
            QPushButton:hover { background-color: #555; }
            QSlider::groove:horizontal { border: 1px solid #333; height: 6px; background: #222; }
            QSlider::handle:horizontal { background: #0078d7; width: 14px; margin: -4px 0; border-radius: 7px; }
            QStatusBar { color: #aaa; }
        """)
        
        self.timeline_clips = []
        self.selected_clip = None
        self.playback_position = 0
        self.is_playing = False
        
        self.playback_timer = QTimer()
        self.playback_timer.timeout.connect(self.update_playback)
        self.last_playback_time = None
        
        self.setup_ui()
        self.setup_menu_bar() # MENU RESTAURÉ
        self.render_preview()

    def setup_menu_bar(self):
        menubar = self.menuBar()
        
        # Menu Fichier
        file_menu = menubar.addMenu("Fichier")
        
        new_act = QAction("Nouveau Projet", self)
        new_act.setShortcut("Ctrl+N")
        new_act.triggered.connect(self.new_project)
        file_menu.addAction(new_act)
        
        open_act = QAction("Ouvrir Projet...", self)
        open_act.setShortcut("Ctrl+O")
        open_act.triggered.connect(lambda: QMessageBox.information(self, "Info", "Fonctionnalité à venir (JSON/Pickle)"))
        file_menu.addAction(open_act)
        
        file_menu.addSeparator()
        
        export_act = QAction("Exporter Vidéo...", self)
        export_act.setShortcut("Ctrl+E")
        export_act.triggered.connect(self.export_video)
        file_menu.addAction(export_act)
        
        file_menu.addSeparator()
        
        quit_act = QAction("Quitter", self)
        quit_act.setShortcut("Ctrl+Q")
        quit_act.triggered.connect(self.close)
        file_menu.addAction(quit_act)
        
        # Menu Aide
        help_menu = menubar.addMenu("Aide")
        about_act = QAction("À propos", self)
        about_act.triggered.connect(lambda: QMessageBox.about(self, "À propos", "PythonCut Video Editor v1.0"))
        help_menu.addAction(about_act)

    def setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        main_splitter = QSplitter(Qt.Orientation.Vertical)
        
        # HAUT: Preview + Properties
        top_splitter = QSplitter(Qt.Orientation.Horizontal)
        
        # Preview
        preview_container = QWidget()
        preview_layout = QVBoxLayout(preview_container)
        self.video_frame = VideoFrame()
        preview_layout.addWidget(self.video_frame)
        
        transport = QHBoxLayout()
        self.play_btn = QPushButton("▶ Lecture")
        self.play_btn.clicked.connect(self.toggle_playback)
        transport.addWidget(self.play_btn)
        self.timecode_label = QLabel("00:00:00")
        self.timecode_label.setFont(QFont("Monospace", 12))
        transport.addWidget(self.timecode_label)
        preview_layout.addLayout(transport)
        top_splitter.addWidget(preview_container)
        
        # Props
        props_container = self.setup_properties_panel()
        top_splitter.addWidget(props_container)
        top_splitter.setStretchFactor(0, 3)
        main_splitter.addWidget(top_splitter)
        
        # BAS: Timeline
        bottom_container = QWidget()
        bottom_layout = QVBoxLayout(bottom_container)
        
        tools = QHBoxLayout()
        btn_add = QPushButton("➕ Ajouter Média")
        btn_add.clicked.connect(self.add_video_clip)
        tools.addWidget(btn_add)
        
        btn_split = QPushButton("✂️ Couper")
        btn_split.clicked.connect(self.split_clip_at_playhead)
        tools.addWidget(btn_split)
        
        btn_del = QPushButton("🗑️ Supprimer")
        btn_del.clicked.connect(self.remove_selected_clip)
        tools.addWidget(btn_del)
        
        tools.addStretch()
        lbl_zoom = QLabel("🔍")
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(10, 200)
        self.zoom_slider.setValue(50)
        self.zoom_slider.setFixedWidth(120)
        self.zoom_slider.valueChanged.connect(self.on_zoom_changed)
        tools.addWidget(lbl_zoom)
        tools.addWidget(self.zoom_slider)
        bottom_layout.addLayout(tools)
        
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.timeline_widget = TimelineWidget()
        self.timeline_widget.position_changed.connect(self.on_timeline_seek)
        self.timeline_widget.selection_changed.connect(self.on_clip_selected)
        self.timeline_widget.clip_moved.connect(self.on_clip_moved)
        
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
        self.lbl_clip_name = QLabel("Aucune sélection")
        self.lbl_clip_name.setStyleSheet("color: #aaa; font-style: italic;")
        layout.addWidget(self.lbl_clip_name)
        layout.addSpacing(10)
        
        self.effect_controls = {}
        def add_ctrl(name, key, vmin, vmax):
            l = QLabel(f"{name}: 0")
            s = QSlider(Qt.Orientation.Horizontal)
            s.setRange(vmin, vmax)
            s.valueChanged.connect(lambda v: self.update_effect(key, v, l, name))
            layout.addWidget(l)
            layout.addWidget(s)
            self.effect_controls[key] = (l, s)
            
        add_ctrl("Luminosité", "brightness", -100, 100)
        add_ctrl("Contraste", "contrast", -100, 100)
        add_ctrl("Saturation", "saturation", -100, 100)
        add_ctrl("Flou", "blur", 0, 50)
        layout.addStretch()
        return frame

    # ================= LOGIQUE =================

    def new_project(self):
        res = QMessageBox.question(self, "Nouveau Projet", "Tout effacer ?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if res == QMessageBox.StandardButton.Yes:
            self.is_playing = False
            self.playback_timer.stop()
            self.play_btn.setText("▶ Lecture")
            
            for c in self.timeline_clips: c.release_capture()
            self.timeline_clips.clear()
            self.selected_clip = None
            self.playback_position = 0
            
            self.timeline_widget.set_clips([])
            self.timeline_widget.set_cursor(0)
            self.render_preview()
            self.status_bar.showMessage("Nouveau projet créé")

    def add_video_clip(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Ajouter", "", "Vidéo (*.mp4 *.avi *.mov)")
        if not paths: return
        
        for p in paths:
            # Trouver le dernier temps de fin pour ne pas superposer
            max_end = 0
            for c in self.timeline_clips:
                end = c.start_time + c.get_duration()
                if end > max_end: max_end = end
            
            try:
                clip = VideoClip(p, start_time=max_end)
                self.timeline_clips.append(clip)
            except Exception as e:
                print(f"Erreur: {e}")
                
        self.timeline_widget.set_clips(self.timeline_clips)
        self.status_bar.showMessage(f"{len(paths)} clips ajoutés")

    def remove_selected_clip(self):
        if self.selected_clip and self.selected_clip in self.timeline_clips:
            self.timeline_clips.remove(self.selected_clip)
            self.selected_clip.release_capture()
            self.selected_clip = None
            self.timeline_widget.set_clips(self.timeline_clips)
            self.render_preview()
            self.status_bar.showMessage("Clip supprimé")

    def split_clip_at_playhead(self):
        target = None
        for c in self.timeline_clips:
            if c.start_time <= self.playback_position < c.start_time + c.get_duration():
                target = c
                break
        if not target: return
        
        split_pt = int(self.playback_position - target.start_time + target.in_point)
        if split_pt < target.in_point + 100 or split_pt > target.out_point - 100:
            self.status_bar.showMessage("Trop près du bord pour couper")
            return

        # Création partie droite
        new_c = VideoClip(target.source_path)
        new_c.in_point = split_pt
        new_c.out_point = target.out_point
        new_c.effects = target.effects.copy()
        # IMPORTANT: Décaler le nouveau clip pour qu'il soit juste après
        new_c.start_time = self.playback_position 
        
        # Mettre à jour partie gauche
        target.out_point = split_pt
        
        self.timeline_clips.append(new_c)
        self.timeline_widget.set_clips(self.timeline_clips)
        self.render_preview()
        self.status_bar.showMessage("Clip coupé")

    def on_timeline_seek(self, pos_ms):
        self.playback_position = pos_ms
        self.update_timecode()
        self.render_preview()

    def on_clip_selected(self, cid):
        if not cid:
            self.selected_clip = None
            self.lbl_clip_name.setText("Aucun clip")
            return
        self.selected_clip = next((c for c in self.timeline_clips if c.id == cid), None)
        if self.selected_clip:
            self.lbl_clip_name.setText(f"📹 {self.selected_clip.name}")
            self.refresh_props()
            self.render_preview()

    def on_clip_moved(self):
        # Recalculer si nécessaire (ex: pour le rendu)
        self.render_preview()

    def refresh_props(self):
        if not self.selected_clip: return
        ef = self.selected_clip.effects
        mapping = {'brightness': "Luminosité", 'contrast': "Contraste", 
                   'saturation': "Saturation", 'blur': "Flou"}
        for k, name in mapping.items():
            l, s = self.effect_controls[k]
            s.blockSignals(True)
            s.setValue(int(ef[k]))
            s.blockSignals(False)
            l.setText(f"{name}: {int(ef[k])}")

    def update_effect(self, key, val, lbl, name):
        if self.selected_clip:
            self.selected_clip.effects[key] = val
            lbl.setText(f"{name}: {val}")
            self.render_preview()

    def on_zoom_changed(self, v):
        self.timeline_widget.pixels_per_second = v
        self.timeline_widget.update_length()
        self.timeline_widget.update()

    def render_preview(self):
        if not self.timeline_clips:
            self.video_frame.set_frame(None)
            return
        
        # Trouver le clip visible (Single Track logic: un seul clip à la fois)
        visible = None
        for c in self.timeline_clips:
            if c.start_time <= self.playback_position < c.start_time + c.get_duration():
                visible = c
                break
        
        if visible:
            frame = visible.get_frame_at(self.playback_position - visible.start_time)
            self.video_frame.set_frame(frame)
        else:
            self.video_frame.set_frame(None)

    def toggle_playback(self):
        if self.is_playing:
            self.is_playing = False
            self.playback_timer.stop()
            self.play_btn.setText("▶ Lecture")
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
            
            # Auto-scroll
            cpx = self.timeline_widget.ms_to_px(self.playback_position)
            sb = self.scroll_area.horizontalScrollBar()
            vw = self.scroll_area.viewport().width()
            if cpx > sb.value() + vw - 50:
                sb.setValue(int(cpx - vw * 0.5))
        self.last_playback_time = now

    def update_timecode(self):
        tot = int(self.playback_position/1000)
        m, s = divmod(tot, 60)
        h, m = divmod(m, 60)
        self.timecode_label.setText(f"{h:02d}:{m:02d}:{s:02d}")

    def export_video(self):
        if not self.timeline_clips: return
        path, _ = QFileDialog.getSaveFileName(self, "Exporter", "projet.mp4", "MP4 (*.mp4)")
        if not path: return
        
        self.status_bar.showMessage("Exportation en cours...")
        QApplication.processEvents()
        
        # Paramètres d'export
        width, height = 1920, 1080
        fps = 30
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        out = cv2.VideoWriter(path, fourcc, fps, (width, height))
        
        total_dur = self.timeline_widget.total_duration
        t = 0
        step = 1000/fps
        
        # Boucle de rendu
        while t < total_dur:
            # Trouver clip actif
            active = None
            for c in self.timeline_clips:
                if c.start_time <= t < c.start_time + c.get_duration():
                    active = c
                    break
            
            frame = None
            if active:
                frame = active.get_frame_at(t - active.start_time)
            
            if frame is not None:
                frame = cv2.resize(frame, (width, height))
            else:
                frame = np.zeros((height, width, 3), np.uint8)
                
            out.write(frame)
            t += step
            
        out.release()
        self.status_bar.showMessage(f"Export terminé: {path}")
        QMessageBox.information(self, "Succès", "Vidéo exportée !")

    def closeEvent(self, e):
        for c in self.timeline_clips: c.release_capture()
        e.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = VideoEditorApp()
    window.show()
    sys.exit(app.exec())