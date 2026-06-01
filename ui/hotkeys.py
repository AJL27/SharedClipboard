from pynput import keyboard
import socket

HOST = "127.0.0.1"
PORT = 5052

pressed = set()

def send_slot(index: int):
    try:
        with socket.create_connection((HOST, PORT), timeout=1) as s:
            s.sendall(f"SLOT:{index}\n".encode())
    except OSError:
        pass

def on_press(key):
    try:
        pressed.add(key)

        ctrl_down = keyboard.Key.ctrl_l in pressed or keyboard.Key.ctrl_r in pressed

        if ctrl_down and hasattr(key, "char") and key.char and key.char.isdigit():
            index = int(key.char) - 1
            if 0 <= index < 9:
                print(f"Hotkey triggered: {index}", flush=True)
                send_slot(index)

    except Exception as e:
        print("Hotkey error:", e, flush=True)

def on_release(key):
    pressed.discard(key)

listener = keyboard.Listener(on_press=on_press, on_release=on_release)
listener.start()
listener.join()