import cv2
import numpy as np
from dearpygui import dearpygui as dpg
import threading
import time

# === Variables globales ===
cap = None
texture_id = None
playing = False
frame_count = 0
fps = 30

# === Fonctions ===

def choose_video(sender, app_data):
    """Ouvre la boîte de dialogue pour sélectionner la vidéo"""
    dpg.show_item("file_dialog_id")

def load_video(sender, app_data):
    """Callback quand un fichier est sélectionné dans la boîte de dialogue"""
    global cap, frame_count, fps
    path = app_data['file_path_name']
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        print("Erreur: impossible de charger la vidéo")
        return
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = cap.get(cv2.CAP_PROP_FPS)
    dpg.set_value("Timeline", 0)
    dpg.configure_item("Timeline", max_value=frame_count)
    print(f"Vidéo chargée: {path}, {frame_count} frames, {fps} fps")

def play_video(sender, app_data):
    global playing
    if cap is None:
        return
    if not playing:
        playing = True
        threading.Thread(target=video_loop, daemon=True).start()

def stop_video(sender, app_data):
    global playing
    playing = False

def video_loop():
    global playing
    while playing and cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            playing = False
            break
        # Conversion OpenCV -> RGBA normalisé
        frame_rgba = cv2.cvtColor(frame, cv2.COLOR_BGR2RGBA)
        frame_normalized = frame_rgba.astype(np.float32) / 255.0
        dpg.set_value(texture_id, frame_normalized.flatten())

        # Mettre à jour slider timeline
        current_frame = int(cap.get(cv2.CAP_PROP_POS_FRAMES))
        dpg.set_value("Timeline", current_frame)

        time.sleep(1 / fps)

def timeline_callback(sender, app_data):
    """Changer la frame quand on bouge le slider"""
    if cap is None:
        return
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(app_data))
    ret, frame = cap.read()
    if ret:
        frame_rgba = cv2.cvtColor(frame, cv2.COLOR_BGR2RGBA)
        frame_normalized = frame_rgba.astype(np.float32) / 255.0
        dpg.set_value(texture_id, frame_normalized.flatten())

# === DearPyGUI ===
dpg.create_context()

# Texture initiale (image noire)
black_frame = np.zeros((480, 640, 3), dtype=np.uint8)
black_rgba = cv2.cvtColor(black_frame, cv2.COLOR_BGR2RGBA)
black_normalized = black_rgba.astype(np.float32) / 255.0

with dpg.texture_registry():
    texture_id = dpg.add_dynamic_texture(640, 480, black_normalized.flatten(), tag="video_texture")

# Fenêtre principale
with dpg.window(label="Éditeur Vidéo", width=700, height=750, pos=(50, 50)):
    dpg.add_text("🎬 Mini Video Editor", color=(255, 215, 0))
    dpg.add_spacing(count=1)

    # Aperçu vidéo
    dpg.add_text("Aperçu vidéo")
    dpg.add_image("video_texture")
    dpg.add_spacing(count=1)

    # Bouton charger vidéo
    dpg.add_button(label="Charger une vidéo", width=200, height=40, callback=choose_video)
    dpg.add_spacing(count=1)

    # Boutons Stop / Play
    with dpg.group(horizontal=True):
        dpg.add_button(label="Stop", width=100, height=40, callback=stop_video)
        dpg.add_spacing(count=1)
        dpg.add_button(label="Play", width=100, height=40, callback=play_video)

    dpg.add_spacing(count=1)

    # Timeline
    dpg.add_slider_int(label="Timeline", default_value=0, min_value=0, max_value=100,
                       width=640, callback=timeline_callback, tag="Timeline")

# File dialog (invisible par défaut)
with dpg.file_dialog(directory_selector=False, show=False, callback=load_video, id="file_dialog_id", width=700, height=400):
    dpg.add_file_extension(".mp4")
    dpg.add_file_extension(".avi")

# Viewport
dpg.create_viewport(title='PythonCut', width=800, height=750)
dpg.setup_dearpygui()
dpg.show_viewport()
dpg.start_dearpygui()
dpg.destroy_context()
