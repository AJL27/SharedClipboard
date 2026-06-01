from pynput import keyboard

controller = keyboard.Controller()
pressed = set()

def on_press(key):
    pressed.add(key)

    try:
        ctrl_down = keyboard.Key.ctrl_l in pressed or keyboard.Key.ctrl_r in pressed

        if ctrl_down and hasattr(key, "char") and key.char == "1":
            print("Ctrl+1 detected → pasting")

            # simulate Cmd+V
            with controller.pressed(keyboard.Key.cmd):
                controller.press('v')
                controller.release('v')

    except Exception as e:
        print("Error:", e)

def on_release(key):
    pressed.discard(key)

listener = keyboard.Listener(on_press=on_press, on_release=on_release)
listener.start()
listener.join()