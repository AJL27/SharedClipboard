import os
import sys
import socket
import subprocess
import rumps

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ICON_PATH = os.path.abspath("paper-clip.png")

STATUS_HOST = "127.0.0.1"
STATUS_PORT = 5051


class MyMenuBarApp(rumps.App):
    def __init__(self):
        super().__init__("", icon=ICON_PATH)

        self.status_item = rumps.MenuItem("Status: Not Sharing")
        self.menu = ["Open UI", self.status_item]
        self.ui_process = None

    @rumps.clicked("Open UI")
    def open_ui(self, _):
        # do not open multiple UI processes
        if self.ui_process and self.ui_process.poll() is None:
            return

        self.ui_process = subprocess.Popen([sys.executable, "-m", "ui.ui"])

    def get_ui_status(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(0.2)
            s.connect((STATUS_HOST, STATUS_PORT))
            status = s.recv(1024).decode().strip()
            s.close()
            return status
        except Exception:
            return "idle"

    @rumps.timer(1)
    def check_status(self, _):
        status = self.get_ui_status()

        if status == "sharing":
            self.status_item.title = "Status: Sharing"
        else:
            self.status_item.title = "Status: Not Sharing"


if __name__ == "__main__":
    MyMenuBarApp().run()