import platform
import subprocess
import sys
from PIL import ImageGrab
from PIL import Image
import io
import base64
from PIL import ImageFile
from PIL import ImageOps

ImageFile.LOAD_TRUNCATED_IMAGES = True


class ClipboardError(Exception):
    pass


def clipboard_read() -> str:
    system = platform.system()

    try:
        if system == "Darwin":

            image = ImageGrab.grabclipboard()

            if isinstance(image, Image.Image):
                image = ImageOps.exif_transpose(image)
                buffer = io.BytesIO()
                image.save(buffer, format="PNG")

                img_bytes = buffer.getvalue()
                encoded = base64.b64encode(img_bytes).decode("utf-8")

                return "IMG|" + encoded

            proc = subprocess.run(
                ["pbpaste"],
                capture_output=True,
                text=True,
                check=True
            )

            return "TEXT|" + proc.stdout

        raise ClipboardError(f"Unsupported OS: {system}")

    except subprocess.CalledProcessError as e:
        raise ClipboardError(f"Clipboard read failed: {e}") from e


def clipboard_write(text: str) -> None:
    system = platform.system()

    try:
        if system == "Darwin":

            if text.startswith("IMG|"):
                img_data = base64.b64decode(text[4:])
                image = Image.open(io.BytesIO(img_data))

                image = ImageOps.exif_transpose(image)

                path = "/tmp/clipboard_image.png"
                image.save(path)

                subprocess.run([
                    "osascript",
                    "-e",
                    #f'set the clipboard to (read (POSIX file "{path}") as picture)'
                    f'set the clipboard to (read (POSIX file "{path}") as «class PNGf»)'
                ], check=True)

                return

            if text.startswith("TEXT|"):
                subprocess.run(
                    ["pbcopy"],
                    input=text[5:],
                    text=True,
                    check=True
                )
                return

        raise ClipboardError(f"Unsupported OS: {system}")

    except subprocess.CalledProcessError as e:
        raise ClipboardError(f"Clipboard write failed: {e}") from e


if __name__ == "__main__":

    if len(sys.argv) < 2:
        print("Usage:")
        print("  python clipboard.py read")
        print("  python clipboard.py write \"text\"")
        sys.exit(1)

    cmd = sys.argv[1]

    try:
        if cmd == "read":
            print(clipboard_read())

        elif cmd == "write":
            if len(sys.argv) < 3:
                print("Provide text to write.")
                sys.exit(1)

            clipboard_write(sys.argv[2])
            print("Clipboard updated.")

        else:
            print("Unknown command.")
            sys.exit(1)

    except ClipboardError as e:
        print(f"Error: {e}")
        sys.exit(1)