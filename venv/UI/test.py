from dearpygui import dearpygui as dpg

dpg.create_context()

with dpg.window(label="Boutons sur une ligne"):
    dpg.add_button(label="Charger")
    dpg.add_same_line()               # Prochain widget sur la même ligne
    dpg.add_button(label="Play")
    dpg.add_same_line()
    dpg.add_button(label="Pause")

dpg.create_viewport(title="Exemple", width=400, height=200)
dpg.setup_dearpygui()
dpg.show_viewport()
dpg.start_dearpygui()
dpg.destroy_context()
