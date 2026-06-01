import socket
import threading
import time
import sys
from pynput import keyboard

from clipboard.cli import clipboard_read, clipboard_write
from client.ai import AIAssistant



#HOST = "18.205.192.137"      # Marcel's EC2 IP
#HOST = "3.17.131.8"    # AJ's EC2 IP
HOST = "127.0.0.1"
PORT = 5050

keyboard_controller = keyboard.Controller()

class ClipboardClient:
    #client object that stores the socket connection
    def __init__(self):
        self.sock = None
        self.last_clip = ""
        self.ignore_next_clipboard = False
        self.lock = threading.Lock()
        self.msg_lock = threading.Lock()
        self.running = False
        self.ask_passphrase = None
        self.joined = False
        self.recv_thread = None
        self.watch_thread = None
        self.join_success_callback = None
        self.clipboard_history = []
        self.max_history = 20
        self.ai_assistant = None # Jack: AI assistant object
        self.ai_active = False # Tracks if the AI is active
        self.ai_results = [] # list of {"input": str, "output": str} for AI history
        self.on_ai_error = None # Used to send backend exceptions safely to the UI
        self.ai_lock = threading.Lock()
        self.on_user_list = None #run when new user list received
        self.current_users = [] #stores current users in the room
        self.on_server_message = None #when normal server messagr received
        self.room_passphrase = ""
        self.on_passphrase = None
        self.multicopy_enabled = False
    
    def set_passphrase_display_callback(self, callback):
        self.on_passphrase = callback    
    
    def set_user_list_callback(self, callback):
        self.on_user_list = callback

    def set_server_message_callback(self, callback):
        self.on_server_message = callback
    
    def connect(self, host, port):
        #create TCP socket and connect to server
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((host, port))
            self.running = True
        except Exception as e:
            print("Connection error:", e)
            self.sock = None
            self.running = False
            raise

    def connect_single(self, host, port,username):
        try:
            self.connect(host, port)

            msg = f"JOIN_SINGLE|{username}".encode()
            self.sock.sendall(len(msg).to_bytes(4, "big") + msg)

            return True
        except Exception as e:
            print("Connection error:", e)
            return False

    def join_room(self,room,username):
        if self.sock:
            msg = f"JOIN|{room}|{username}".encode()
            self.sock.sendall(len(msg).to_bytes(4,"big")+msg)

    def add_ai_result(self, prompt, response):
        """Use the thread lock to add the (prompt, response) pair to the AI results history"""
        with self.ai_lock:
            self.ai_results.append({
                "input": prompt,
                "output": response
            })

    def get_ai_results(self):
        """Get the history of AI prompts and responses"""
        with self.ai_lock:
            return list(self.ai_results)

    def ai_assist(self):
        """Start AI assistant using new AI module"""
        self.ai_active = True
        if self.ai_assistant is None:
            self.ai_assistant = AIAssistant(self)
        self.ai_assistant.start()

    def stop_ai(self):
        if self.ai_assistant:
            self.ai_active = False
            self.ai_assistant.stop()
    
    def process_ai_prompt(self, prompt: str) -> str:
        # placeholder: local AI or API
        return f"[AI response to]: {prompt}"

    def add_to_history(self, payload):
        if not payload:
            return

        if self.clipboard_history and self.clipboard_history[-1] == payload:
            return

        self.clipboard_history.append(payload)

        if len(self.clipboard_history) > self.max_history:
            self.clipboard_history.pop(0)

    def get_history(self):
        with self.lock:
            return list(self.clipboard_history)

    def clear_history(self):
        with self.lock:
            self.clipboard_history.clear()

    def clear_ai_history(self):
        """Clear AI entries"""
        with self.ai_lock:
            self.ai_results = []

    def clear_ai_entry(self, index):
        """Clear AI entry for the given index"""
        with self.ai_lock:
            if 0 <= index < len(self.ai_results):
                self.ai_results.pop(index)

    # multi-copy methods

    def set_multicopy(self, enabled: bool):
        self.multicopy_enabled = enabled

        if self.sock is None or not self.running:
            return

        try:
            text = "FEATURE|MULTICOPY|ON" if enabled else "FEATURE|MULTICOPY|OFF"
            msg = text.encode()
            self.sock.sendall(len(msg).to_bytes(4, "big") + msg)
        except Exception as e:
            print("Error setting multicopy:", e)
            raise

    def activate_multicopy_slot(self, index):

        if not self.multicopy_enabled:
            return
    
        slots = self.get_multicopy_slots()

        if index < 0 or index >= len(slots):
            return

        item = slots[index]

        # Write full payload (TEXT|...) to clipboard
        clipboard_write(item)

        self.ignore_next_clipboard = True
        self.set_last_clip(item)

        # Simulate Cmd+V (paste)
        with keyboard_controller.pressed(keyboard.Key.cmd):
            keyboard_controller.press('v')
            keyboard_controller.release('v')

    def add_to_multicopy(self, payload):
        if not payload:
            return

        if not hasattr(self, "multicopy_slots"):
            self.multicopy_slots = []

        # do not add duplicate consecutive copy
        if self.multicopy_slots and self.multicopy_slots[-1] == payload:
            return

        # optional: avoid duplicates anywhere in the list
        if payload in self.multicopy_slots:
            self.multicopy_slots.remove(payload)

        self.multicopy_slots.append(payload)

        # keep only 9 most recent
        if len(self.multicopy_slots) > 9:
            self.multicopy_slots.pop(0)


    def get_multicopy_slots(self):
        if not hasattr(self, "multicopy_slots"):
            self.multicopy_slots = []
        return list(self.multicopy_slots)


    def clear_multicopy_slots(self):
        if not hasattr(self, "multicopy_slots"):
            self.multicopy_slots = []
        self.multicopy_slots.clear()


    def paste_multicopy_slot(self, index):
        if not hasattr(self, "multicopy_slots"):
            self.multicopy_slots = []

        if index < 0 or index >= len(self.multicopy_slots):
            return

        payload = self.multicopy_slots[index]

        try:
            clipboard_write(payload)
            self.ignore_next_clipboard = True
            self.set_last_clip(payload)

            # if connected, also share to room
            if self.sock is not None and self.running and self.joined:
                msg = payload.encode()
                self.sock.sendall(len(msg).to_bytes(4, "big") + msg)

            self.add_to_history(payload)

        except Exception as e:
            print("Error pasting multicopy slot:", e)

    def send_clipboard(self, text):
        if not text:
            return

        if self.sock is None or not self.running or not self.joined:
            return

        try:
            clipboard_write(text)
            self.ignore_next_clipboard = True

            if self.multicopy_enabled:
                self.add_to_multicopy(text)

            msg = text.encode()
            length = len(msg).to_bytes(4, "big")
            self.sock.sendall(length + msg)

            self.add_to_history(text)
            self.set_last_clip(text)

        except Exception as e:
            print("Error sending clipboard:", e)
    
    def disconnect(self):
        self.running = False
        self.joined = False

        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

        # wait for threads to stop
        if self.recv_thread and self.recv_thread.is_alive():
            self.recv_thread.join(timeout=1)

        if self.watch_thread and self.watch_thread.is_alive():
            self.watch_thread.join(timeout=1)
            
    def set_passphrase(self, callback):
        self.ask_passphrase = callback
        
    def send_passphrase(self,response):
        if not self.sock or not self.running:
            return
        
        reply = f"PASS|{response}".encode()
        self.sock.sendall(len(reply).to_bytes(4,"big")+reply)
    
    def set_join_success_callback(self, callback):
        self.join_success_callback = callback
        
    def set_last_clip(self,val):
        with self.lock:
            self.last_clip = val
            
    def get_last_clip(self):
        with self.lock:
            return self.last_clip
    
    def startReceive(self):
        if self.recv_thread is None or not self.recv_thread.is_alive():
            self.recv_thread = threading.Thread(target=self.receive_loop, daemon = True)
            self.recv_thread.start()
            
    def startClipboardWatch(self):
        if self.watch_thread is None or not self.watch_thread.is_alive():
            self.watch_thread = threading.Thread(target=self.watch_clipboard, daemon=True)
            self.watch_thread.start()
    
    # receive exactly N bytes
    def recv_exact(self, size):
        data = b""
        while len(data) < size:
            ##if client not running or socket doesn't exist, stop immediately
            if not self.running or self.sock is None:
                return None
            try:
                packet = self.sock.recv(size - len(data))
            except OSError: ##if socket gets closed while thread is still blocked in recv() but client is shutting down on purpose, return None. if not raise error 
                if not self.running:
                    return None
                raise
            if not packet:
                return None
            data += packet
        return data
        # ----- receive from server -----
    
    def receive_loop(self):
        while self.running:
            try:
                # read message length
                length_bytes = self.recv_exact(4)
                if not length_bytes:
                    break

                length = int.from_bytes(length_bytes, "big")

                # read full message
                msg_bytes = self.recv_exact(length)
                if not msg_bytes:
                    break

                text = msg_bytes.decode()

                prev = self.get_last_clip()

                if text != prev:
                    with self.msg_lock:
                        if text.startswith("IMG|"):
                            print("Received image")
                        
                        elif text.startswith("MSG|"):
                            print("Server Message: ", repr(text))
                            
                            joined_now = False 
                            
                            if self.on_server_message:
                                self.on_server_message(text[4:]) 
                            
                            if text.startswith("MSG|Room created. Passphrase:"):
                                self.room_passphrase = text.split("Passphrase:", 1)[1].strip()
                                if self.on_passphrase:
                                    self.on_passphrase(self.room_passphrase)
                            # join success cases
                            if text.startswith("MSG|Room created."):
                                self.joined = True

                            
                            elif text.startswith("MSG|OK. Joined room") or text.startswith("MSG|OK. Joined private room"):
                                self.joined = True
                                joined_now = True
                                self.startClipboardWatch()

                            elif "Wrong passphrase" in text:
                                self.joined = False
                                
                            if joined_now and self.join_success_callback:
                                self.join_success_callback()

                            continue
                        
                        elif text.startswith("ASK|"):
                            print(text)
                            if self.ask_passphrase:
                                self.ask_passphrase(text)
                            else:
                                response = input("Passphrase: ").strip()
                                self.send_passphrase(response)
                            continue
                        
                        #see if message cpntaons the room's user list
                        elif text.startswith("USERS|"):
                                #get part after users
                                raw = text.split("|", 1)[1]
                                #split names by commas
                                users = [u for u in raw.split(",") if u.strip()]
                                #save updated list
                                self.current_users = users
                                #if userlist callback func set, send the list (ui in use)
                                if self.on_user_list:
                                    self.on_user_list(users)
                                continue
                        else:
                            print("Received text:", repr(text))

                    clipboard_write(text)
                    self.add_to_history(text)

                    self.ignore_next_clipboard = True

                    self.set_last_clip(text)

            except Exception as e:
                print("Receive error:", e)
                break
        self.running = False
        self.joined = False
    
        # ----- watch local clipboard -----
    def watch_clipboard(self):
        while self.running:
            try:
                if not self.joined:
                    time.sleep(0.1)
                    continue 
                
                current = clipboard_read()

                if current is None:
                    current = ""

                # Ignore the clipboard change we just wrote from the network
                if self.ignore_next_clipboard:
                    self.ignore_next_clipboard = False
                    time.sleep(.5)
                    continue

                prev = self.get_last_clip()

                if current and current != prev:
                    with self.msg_lock:
                        if current.startswith("IMG|"):
                            print("Sending image")
                        else:
                            print("Sending text:", repr(current))

                    if self.sock is None or not self.running or not self.joined:
                        break

                    # Save to MultiCopy slots if enabled
                    if self.multicopy_enabled:
                        self.add_to_multicopy(current)

                    if self.multicopy_enabled:
                        print("Adding to multicopy:", repr(current))
                        self.add_to_multicopy(current)

                    msg = current.encode()
                    length = len(msg).to_bytes(4, "big")
                    self.sock.sendall(length + msg)

                    # Only add to clipboard history if AI is not selected
                    if not self.ai_active:
                        self.add_to_history(current)

                    # Only send clipboard content to AI if it's enabled
                    if self.ai_active:
                        clean = current
                        if clean.startswith("TEXT|"):
                            clean = clean[len("TEXT|"):]
                        if clean.startswith("TEXT:"):
                            clean = clean[len("TEXT:"):].strip()
                        self.ai_assistant.enqueue_clipboard(clean)

                    self.set_last_clip(current)

                time.sleep(0.5)

            except Exception as e:
                print("Watch error:", e)
                break
            
    def start(self):
        self.startReceive()
        
client = ClipboardClient()



if __name__ == "__main__":
    if len(sys.argv) < 5:
        print("Usage:")
        print("  python -m client.client <host> <port> <room> <username>")
        print("  python -m client.client <host> <port> --single <username>")
        sys.exit(1)

    host = sys.argv[1]
    port = int(sys.argv[2])

    client = ClipboardClient()

    try:
        if sys.argv[3] == "--single":
            username = sys.argv[4]
            client.connect_single(host, port, username)
            client.startReceive()
        else:
            room = sys.argv[3]
            username = sys.argv[4]
            client.connect(host, port)
            client.startReceive()
            client.join_room(room, username)

        while client.running:
            time.sleep(0.5)

    except KeyboardInterrupt:
        print("\nDisconnecting...")
        client.disconnect()
    except Exception as e:
        print("Connection Failed:", e)
        client.disconnect()










