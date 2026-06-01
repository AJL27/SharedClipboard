import tkinter as tk
from tkinter import ttk
from tkinter import messagebox
from tkinter import filedialog
from client.client import ClipboardClient
from tkinter import simpledialog
import datetime
from dotenv import load_dotenv
import os
import socket
import threading
from pynput import keyboard

client = None

load_dotenv()
PORT = int(os.getenv("PORT", "5050").strip())
EC2_IP = os.getenv("EC2_IP","").strip() 

STATUS_HOST = "127.0.0.1"
STATUS_PORT = 5051

BG = "#d6d6d6"
CARD = "#ffffff"
BORDER = "#d9d9de"
TEXT = "#1f1f24"
SUBTLE = "#6b7280"
BUTTON = "#e9e9ee"
BUTTON_ACTIVE = "#dcdce3"

HOTKEY_HOST = "127.0.0.1"
HOTKEY_PORT = 5052

def start_hotkey_listener():
    """Start the pynput keyboard listener in a daemon thread"""
    
    def run_listener():
        try:
            pressed = set()
            
            def send_slot(index: int):
                try:
                    with socket.create_connection((HOTKEY_HOST, HOTKEY_PORT), timeout=1) as s:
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
        except Exception as e:
            print("Failed to start hotkey listener:", e, flush=True)
    
    threading.Thread(target=run_listener, daemon=True).start()

def start_hotkey_server():
    def run_server():
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((HOTKEY_HOST, HOTKEY_PORT))
        server.listen()

        while True:
            try:
                conn, _ = server.accept()
                try:
                    data = conn.recv(1024).decode().strip()
                    if data.startswith("SLOT:"):
                        index = int(data.split(":")[1])

                        def do_activate():
                            if client is not None and client.joined:
                                client.activate_multicopy_slot(index)

                        root.after(0, do_activate)
                except Exception as e:
                    print("Hotkey server error:", e, flush=True)
                finally:
                    conn.close()
            except Exception as e:
                print("Hotkey server listen error:", e, flush=True)

    threading.Thread(target=run_server, daemon=True).start()

def get_share_status():
    global client
    return "sharing" if client is not None and client.joined else "idle"

def start_status_server():
    def run_status_server():
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        try:
            server.bind((STATUS_HOST, STATUS_PORT))
            server.listen()
        except OSError:
            return

        while True:
            try:
                conn, _ = server.accept()
                try:
                    conn.sendall(get_share_status().encode())
                finally:
                    conn.close()
            except Exception:
                pass

    threading.Thread(target=run_status_server, daemon=True).start()

STATUS_FILE = "/tmp/sharedclipboard_status.txt"
    
def open_session_window(address,room,username, single=False):
    ai_enabled = tk.BooleanVar(value=False) # Start with AI always off
    # Track the list of filtered AI results
    current_filtered_ai = []
    # create new popup window on top of main
    session=tk.Toplevel(root)
    session.title("Shared Clipboard Session")
    session.geometry("920x700") # OG : 500 x 400
    session.minsize(820, 620)
    session.configure(bg=BG)
    passphrase_var = tk.StringVar(value="")

    if single:
        canvas = tk.Canvas(session, bg=BG, highlightthickness=0)
        scrollbar = tk.Scrollbar(session, orient="vertical", command=canvas.yview)

        scrollable_frame = tk.Frame(canvas, bg=BG)

        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        canvas_window = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")

        def resize_canvas(event):
            if canvas.winfo_exists():
                canvas.itemconfig(canvas_window, width=event.width)

        canvas.bind("<Configure>", resize_canvas)
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        def _on_mousewheel(event):
            if not canvas.winfo_exists():
                return

            if getattr(event, "num", None) == 4:
                canvas.yview_scroll(-1, "units")
            elif getattr(event, "num", None) == 5:
                canvas.yview_scroll(1, "units")
            else:
                canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

        canvas.bind("<MouseWheel>", _on_mousewheel)
        canvas.bind("<Button-4>", _on_mousewheel)
        canvas.bind("<Button-5>", _on_mousewheel)

        parent = scrollable_frame

    else:
        parent = session
    

    # Header frame (top: username + connection status)
    header_frame = tk.Frame(parent, bg=BG)
    header_frame.pack(fill="x", pady=(10, 5))

    # Control frame (2nd from top: AI + features (only if single room))
    control_frame = tk.Frame(parent, bg=BG)
    control_frame.pack(fill="x", pady=(5, 5))

    # Main content (3rd from top: clipboard and AI assistant tabs)
    content_frame = tk.Frame(parent, bg=BG)
    content_frame.pack(fill="both", expand=True)
    content_frame.configure(height=500)

    # Footer frame (bottom: disconnect button)
    footer_frame = tk.Frame(parent, bg=BG)
    footer_frame.pack(fill="x", pady=(5, 10))




    # Track which AI model the user is using
    model_var = tk.StringVar(value="local")

    def show_model_info():
        """Display a message box with the info on local vs gemini AI"""
        messagebox.showinfo(
            "AI Models Explained",
            "Local Model:\n"
            "- Runs directly on your computer\n"
            "- No internet required\n"
            "- Faster privacy-focused responses\n"
            "- Limited intelligence (smaller model)\n\n"
            "Gemini Model:\n"
            "- Runs on Google's cloud AI\n"
            "- Requires API key + internet\n"
            "- More powerful and accurate\n"
            "- May have usage limits depending on your account\n\n"
            "You can switch anytime using the dropdown."
        )

    # Add dropdown for model selection
    if single:
        # ===== AI Model Section =====
        model_section = tk.Frame(footer_frame, bg=BG)
        model_section.pack(pady=(10, 15))
        
        tk.Label(
            model_section,
            text="AI Model",
            bg=BG,
            fg="black",
            font=("MS Sans Serif", 11, "bold")
        ).pack(pady=(0, 5))
        
        model_row = tk.Frame(model_section, bg=BG)
        model_row.pack(pady=5)
        
        tk.Label(model_row, text="Select:", bg=BG, fg="black", font=("Helvetica", 10)).pack(side="left", padx=(0, 10))
        
        model_dropdown = tk.OptionMenu(model_row, model_var, "local", "gemini")
        model_dropdown.config(bg="#e9e9ee", relief="flat", font=("Helvetica", 10))
        model_dropdown.pack(side="left", padx=5)
        
        whatis_btn = tk.Label(
            model_row,
            text="What is Local vs Gemini?",
            bg="#e9e9ee",
            fg="black",
            padx=12,
            pady=6,
            font=("Helvetica", 9)
        )
        whatis_btn.pack(side="left", padx=5)
        whatis_btn.bind("<Button-1>", lambda e: show_model_info())

        # Loading progress bar for downloading the local model
        loading_frame = tk.Frame(control_frame, bg=BG)
        loading_frame.pack(fill="x", pady=(5, 5))

        loading_label = tk.Label(
            loading_frame,
            text="Waiting for AI model...",
            bg=BG,
            fg="black",
            font=("MS Sans Serif", 10)
        )
        loading_label.pack(anchor="w")
        loading_label.pack_forget()  # Hidden initially

        progress_bar = ttk.Progressbar(
            loading_frame,
            mode="determinate",
            length=220,
            maximum=100
        )
        progress_bar.pack(anchor="w", pady=(2, 0))
        progress_bar.pack_forget()  # Hidden initially
        progress_bar["value"] = 0

    def on_model_change(*args):
        """Handle model changes"""
        if not client:
            return
        if not hasattr(client, "ai_assistant"):
            return
        if client.ai_assistant is None:
            return

        client.ai_assistant.set_mode(model_var.get())
    model_var.trace_add("write", on_model_change)

    def show_gemini_help():
        """Display a message box with a tutorial on how to get a Gemini API Key"""
        messagebox.showinfo(
            "Get a Gemini API Key",
            "Step-by-step guide:\n\n"
            "1. Go to https://aistudio.google.com/\n"
            "2. Sign in with your Google account\n"
            "3. Click 'Get API Key'\n"
            "4. Create a new API key\n"
            "5. Copy the key\n"
            "6. Paste it into the input field in this app\n\n"
            "Note:\n"
            "- Gemini API has a free tier\n"
            "- You only need to do this once\n"
        )

    # Define api_key_var early so it's available for functions below
    api_key_var = tk.StringVar()

    def test_gemini_key():
        """Test a Gemini API key"""
        if not client or not client.ai_assistant:
            return

        key = api_key_var.get().strip()
        if key:
            client.ai_assistant.set_gemini_key(key)

        try:
            result = client.ai_assistant.process_prompt_gemini("Hello")
            messagebox.showinfo("Gemini Test", f"Success:\n{result}")
        except Exception as e:
            messagebox.showerror("Gemini Test Failed", str(e))

    def save_api_key():
        """Save Gemini API key to client"""
        if not client:
            messagebox.showerror("AI", "Client not initialized")
            return
        if not hasattr(client, "ai_assistant"):
            messagebox.showerror("AI", "AI assistant not attached to client")
            return
        if client.ai_assistant is None:
            messagebox.showerror("AI", "AI assistant not ready yet")
            return
        client.ai_assistant.set_gemini_key(api_key_var.get())
        messagebox.showinfo("AI", "Gemini API key saved!")

    if single:
        # ===== Gemini API Key Section =====
        gemini_section = tk.Frame(footer_frame, bg=BG)
        gemini_section.pack(pady=(0, 10))
        
        tk.Label(
            gemini_section,
            text="Gemini API Key",
            bg=BG,
            fg="black",
            font=("MS Sans Serif", 11, "bold")
        ).pack(pady=(0, 5))
        
        # Entry field
        entry_row = tk.Frame(gemini_section, bg=BG)
        entry_row.pack(pady=5)
        
        tk.Label(entry_row, text="Key:", bg=BG, fg="black", font=("Helvetica", 10)).pack(side="left", padx=(0, 10))
        api_entry = tk.Entry(entry_row, textvariable=api_key_var, width=18, show="*")
        api_entry.pack(side="left", padx=5)
        
        # Buttons row
        button_row = tk.Frame(gemini_section, bg=BG)
        button_row.pack(pady=5)
        
        test_btn = tk.Label(
            button_row,
            text="Test Key",
            bg="#e9e9ee",
            fg="black",
            padx=12,
            pady=6,
            font=("Helvetica", 9)
        )
        test_btn.pack(side="left", padx=5)
        test_btn.bind("<Button-1>", lambda e: test_gemini_key())
        
        save_btn = tk.Label(
            button_row,
            text="Save Key",
            bg="#e9e9ee",
            fg="black",
            padx=12,
            pady=6,
            font=("Helvetica", 9)
        )
        save_btn.pack(side="left", padx=5)
        save_btn.bind("<Button-1>", lambda e: save_api_key())
        
        howto_btn = tk.Label(
            button_row,
            text="How to Get Key?",
            bg="#e9e9ee",
            fg="black",
            padx=12,
            pady=6,
            font=("Helvetica", 9)
        )
        howto_btn.pack(side="left", padx=5)
        howto_btn.bind("<Button-1>", lambda e: show_gemini_help())


    # Add a separate tab for AI related activities
    notebook = ttk.Notebook(content_frame)
    notebook.pack(fill="both", expand=True)
    content_frame.pack_propagate(False)

    # Add a clipboard tab
    clipboard_tab = tk.Frame(notebook, bg=BG)
    notebook.add(clipboard_tab, text="Clipboard")

    # Add multicopy tab (only if single room)
    multicopy_tab = tk.Frame(notebook, bg=BG)
    if single: 
        notebook.add(multicopy_tab, text="MultiCopy")

    tk.Label(
        multicopy_tab,
        text="MultiCopy Slots",
        bg=BG,
        fg="black",
        font=("MS Sans Serif", 12, "bold")
    ).pack(pady=(10, 5))

    multicopy_frame = tk.Frame(
        multicopy_tab,
        bg=CARD,
        bd=1,
        relief="solid",
        highlightthickness=1,
        highlightbackground=BORDER
    )
    multicopy_frame.pack(padx=20, pady=10, fill="both", expand=True)

    multicopy_scroll = tk.Scrollbar(multicopy_frame)
    multicopy_scroll.pack(side="right", fill="y")

    multicopy_list = tk.Listbox(
        multicopy_frame,
        yscrollcommand=multicopy_scroll.set,
        bg="white",
        fg=TEXT,
        font=("Helvetica", 10)
    )
    multicopy_list.pack(side="left", fill="both", expand=True)

    multicopy_scroll.config(command=multicopy_list.yview)

    multicopy_btn_frame = tk.Frame(multicopy_tab, bg=BG)
    multicopy_btn_frame.pack(pady=8)

    def refresh_multicopy():
        if not session.winfo_exists() or client is None:
            return

        multicopy_list.delete(0, tk.END)

        slots = client.get_multicopy_slots()
        for i, item in enumerate(slots, 1):
            if item.startswith("TEXT|"):
                text = item[5:].replace("\n", " ")
                if len(text) > 50:
                    text = text[:50] + "..."
                display = f"{i}. TEXT: {text}"
            elif item.startswith("IMG|"):
                display = f"{i}. IMAGE"
            else:
                display = f"{i}. {item}"

            multicopy_list.insert(tk.END, display)

        session.after(1000, refresh_multicopy)

    def paste_selected_multicopy():
        selection = multicopy_list.curselection()
        if not selection or client is None:
            return

        client.paste_multicopy_slot(selection[0])

    def clear_multicopy_ui():
        if client is not None:
            client.clear_multicopy_slots()
            multicopy_list.delete(0, tk.END)

    #tk.Button(multicopy_btn_frame, text="Paste Selected", command=paste_selected_multicopy).pack(side="left", padx=5)
    #tk.Button(multicopy_btn_frame, text="Clear MultiCopy", command=clear_multicopy_ui).pack(side="left", padx=5)

    save_btn = tk.Label(
        multicopy_btn_frame,
        text="Clear MultiCopy",
        bg="#e9e9ee",
        fg="black",
        padx=18,
        pady=8,
        font=("Helvetica", 10)
    )
    save_btn.pack(side="left", padx=5)
    save_btn.bind("<Button-1>", lambda e: clear_multicopy_ui())

    def activate_multicopy_slot(index):
        print(f"Hotkey Pressed: {index}")
        if client is None:
            return
        client.activate_multicopy_slot(index)

    if single:
        session.bind_all("<Control-Key-1>", lambda e: activate_multicopy_slot(0))
        session.bind_all("<Control-Key-2>", lambda e: activate_multicopy_slot(1))
        session.bind_all("<Control-Key-3>", lambda e: activate_multicopy_slot(2))
        session.bind_all("<Control-Key-4>", lambda e: activate_multicopy_slot(3))
        session.bind_all("<Control-Key-5>", lambda e: activate_multicopy_slot(4))
        session.bind_all("<Control-Key-6>", lambda e: activate_multicopy_slot(5))
        session.bind_all("<Control-Key-7>", lambda e: activate_multicopy_slot(6))
        session.bind_all("<Control-Key-8>", lambda e: activate_multicopy_slot(7))
        session.bind_all("<Control-Key-9>", lambda e: activate_multicopy_slot(8))

    # Add the clipboard search bar
    clipboard_search_var = tk.StringVar()
    # Have the search bar query dynamically (i.e. everytime you type a single letter)
    clipboard_search_var.trace_add("write", lambda *args: refresh_history())

    search_frame = tk.Frame(clipboard_tab, bg=BG)
    search_frame.pack(pady=(5, 0))
    tk.Label(search_frame, text="Search:", bg=BG).pack(side="left")

    clipboard_search_entry = tk.Entry(
        search_frame,
        textvariable=clipboard_search_var,
        width=30
    )
    # Clear search clipboard entry
    clipboard_search_entry.pack(side="left", padx=5)
    clear_search_btn = tk.Label(
        search_frame,
        text="✕",
        bg="#e9e9ee",
        fg="black",
        padx=6,
        pady=2,
        font=("Helvetica", 10, "bold")
    )
    clear_search_btn.pack(side="left", padx=2)
    clear_search_btn.bind("<Button-1>", lambda e: clipboard_search_var.set(""))


# ----- clipboard history + people in room side by side -----
    tk.Label(
        clipboard_tab,
        text="Clipboard + Room Info",
        bg=BG,
        fg="black",
        font=("MS Sans Serif", 12, "bold")
    ).pack(pady=(10, 5))

    clip_people_frame = tk.Frame(
        clipboard_tab,
        bg=CARD,
        bd=1,
        relief="solid",
        highlightthickness=1,
        highlightbackground=BORDER
    )
    clip_people_frame.pack(padx=20, pady=10, fill="x")
    

    # LEFT SIDE: smaller clipboard history
    left_frame = tk.Frame(clip_people_frame, bg=CARD)
    left_frame.pack(side="left", fill="both", expand=True, padx=(0, 10))

    tk.Label(
        left_frame,
        text="Clipboard History",
        bg=CARD,
        fg=TEXT,
        font=("Helvetica", 11, "bold")
    ).pack(anchor="w")

    history_frame = tk.Frame(left_frame, bg=CARD, height=250)
    history_frame.pack(fill="x", expand=False)
    history_frame.pack_propagate(False)

    history_scroll = tk.Scrollbar(history_frame)
    history_scroll.pack(side="right", fill="y")

    history_list = tk.Listbox(
        history_frame,
        width=38,
        yscrollcommand=history_scroll.set,
        bg="white",
        fg=TEXT,
        font=("Helvetica", 10),
        relief="flat",
        bd=0,
        highlightthickness=1,
        highlightbackground=BORDER,
        selectbackground="#dbeafe",
        selectforeground=TEXT
    )
    history_list.pack(side="left", fill="both", expand=True)

    history_scroll.config(command=history_list.yview)
    
    history_btn_frame = tk.Frame(left_frame, bg=CARD)
    history_btn_frame.pack(pady=8, anchor="w")

    # RIGHT SIDE: people in room
    users_list = None

    if not single:
        right_frame = tk.Frame(clip_people_frame, bg=CARD)
        right_frame.pack(side="left", fill="y")

        tk.Label(
            right_frame,
            text="People in Room",
            bg=CARD,
            fg=TEXT,
            font=("Helvetica", 10, "bold")
        ).pack(anchor="w")

        users_list = tk.Listbox(
            right_frame,
            height=5,
            width=20,
            bg="white",
            fg=TEXT,
            font=("Helvetica", 10),
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER,
            selectbackground="#dbeafe",
            selectforeground=TEXT
        )
        users_list.pack(fill="y")

    def copy_selected_history():
        selection = history_list.curselection()
        if not selection or client is None:
            return

        history = client.get_history()
        if not history:
            return

        actual_index = len(history) - 1 - selection[0]
        if 0 <= actual_index < len(history):
            selected_item = history[actual_index]
            client.send_clipboard(selected_item)

    def clear_history_ui():
        if client is not None:
            client.clear_history()
            history_list.delete(0, tk.END)

    def save_clipboard_history():
        """Save the clipboard history to a .txt file"""
        if client is None:
            return
        history = client.get_history()
        if not history:
            messagebox.showinfo("Save", "No clipboard history to save.")
            return
        # Open Save As dialog
        file_path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            initialfile="clipboard_history.txt",
            filetypes=[("Text Files", "*.txt")],
            title="Save Clipboard History As"
        )
        if not file_path:
            return  # user cancelled
        try:
            with open(file_path, "w", encoding="utf-8") as f:
                # Show the most recent -> least recent clipboard copies
                for i, item in enumerate(reversed(history), 1):
                    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    # Clean formatting
                    if item.startswith("TEXT|"):
                        content = item[5:]
                    elif item.startswith("IMG|"):
                        content = "[IMAGE DATA]"
                    else:
                        content = item
                    f.write(f"--- Entry {i} ({timestamp}) ---\n")
                    f.write(content + "\n")
                    f.write("\n" + "="*50 + "\n\n")
            messagebox.showinfo("Save", "Clipboard history saved successfully!")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save file:\n{e}")

    # Button to save the clipboard history to a .txt file
    save_btn = tk.Label(
        history_btn_frame,
        text="Save History",
        bg="#e9e9ee",
        fg="black",
        padx=18,
        pady=8,
        font=("Helvetica", 10)
    )
    save_btn.pack(side="left", padx=5)
    save_btn.bind("<Button-1>", lambda e: save_clipboard_history())

    copy_btn = tk.Label(
        history_btn_frame,
        text="Copy Selected",
        bg="#e9e9ee",
        fg="black",
        padx=18,
        pady=8,
        font=("Helvetica", 10)
    )
    copy_btn.pack(side="left", padx=5)
    copy_btn.bind("<Button-1>", lambda e: copy_selected_history())
    
    clear_btn = tk.Label(
        history_btn_frame,
        text="Clear History",
        bg="#e9e9ee",
        fg="black",
        padx=18,
        pady=8,
        font=("Helvetica", 10)
    )
    clear_btn.pack(side="left", padx=5)
    clear_btn.bind("<Button-1>", lambda e: clear_history_ui())
    

    ai_tab = tk.Frame(notebook, bg=BG)
    ai_tab.columnconfigure(0, weight=1)
    ai_tab.columnconfigure(1, weight=1)
    ai_tab.rowconfigure(0, weight=0)   # header
    ai_tab.rowconfigure(1, weight=0)   # search bar
    ai_tab.rowconfigure(2, weight=1)   # main content (this should expand)
    ai_tab.rowconfigure(3, weight=0)   # buttons stay visible

    # AI status header
    ai_status_header = tk.Label(
        ai_tab,
        text="",
        bg="#B0B0B0",
        fg="black",
        font=("MS Sans Serif", 10),
        relief="sunken",
        bd=1,
        justify="left",
        anchor="w",
        padx=10,
        pady=8
    )
    ai_status_header.grid(
        row=0,
        column=0,
        columnspan=2,
        sticky="ew",
        padx=10,
        pady=(8, 5)
    )
    # Variables for AI status animation
    status_dots = 0
    status_animating = False

    # AI clipboard search bar
    ai_search_var = tk.StringVar()
    ai_search_var.trace_add("write", lambda *args: refresh_ai())

    ai_search_frame = tk.Frame(ai_tab, bg=BG)
    ai_search_frame.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(5, 0))
    tk.Label(ai_search_frame, text="Search:", bg=BG).pack(side="left")

    # Clear AI search bar
    ai_search_entry = tk.Entry(
        ai_search_frame,
        textvariable=ai_search_var,
        width=40
    )
    ai_search_entry.pack(side="left", padx=5)

    save_btn = tk.Label(
        ai_search_frame,
        text="x",
        bg="#e9e9ee",
        fg="black",
        padx=18,
        pady=8,
        font=("Helvetica", 10)
    )
    save_btn.pack(side="left")
    save_btn.bind("<Button-1>", lambda e: ai_search_var.set(""))

    # List of all AI prompts
    prompt_list = tk.Listbox(ai_tab)
    prompt_list.grid(row=2, column=0, sticky="nsew", padx=(10,5), pady=10)

    # List of all AI responses
    response_text = tk.Text(ai_tab, wrap="word")
    response_text.grid(row=2, column=1, sticky="nsew", padx=(5,10), pady=10)

    # Create AI button frame
    ai_btn_frame = tk.Frame(ai_tab, bg=BG)
    ai_btn_frame.grid(row=3, column=0, columnspan=2, pady=5)

    def clear_ai_history():
        """Clear all prompts+response entries in the AI tab"""
        if client is None:
            return

        # Clear backend
        if hasattr(client, "clear_ai_history"):
            client.clear_ai_history()

        # Clear UI
        prompt_list.delete(0, tk.END)
        response_text.delete("1.0", tk.END)

    def delete_selected_ai():
        """Delete a single AI prompt+response entry"""
        selection = prompt_list.curselection()
        if not selection or client is None:
            return
        idx = selection[0]

        results = client.get_ai_results()
        if idx >= len(results):
            return

        # Remove from backend
        if hasattr(client, "clear_ai_entry"):
            client.clear_ai_entry(idx)

        # Remove from UI
        prompt_list.delete(idx)
        response_text.delete("1.0", tk.END)

    def save_ai_history():
        """Save AI prompts and responses to a .txt file"""
        if client is None:
            return
        # Get the results from the AI class
        results = client.get_ai_results()
        if not results:
            messagebox.showinfo("Save", "No AI history to save.")
            return
        # Open "Save As" dialog
        file_path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            initialfile="ai_history.txt",
            filetypes=[("Text Files", "*.txt")],
            title="Save AI History As"
        )
        if not file_path:
            return  # user cancelled the action
        try:
            # Open and write each prompt+response to the file
            with open(file_path, "w", encoding="utf-8") as f:
                for i, item in enumerate(results, 1):
                    prompt = item.get("input", "")
                    response = item.get("output", "")

                    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    f.write(f"--- Entry {i} ({timestamp}) ---\n")
                    f.write(f"Prompt:\n{prompt}\n\n")
                    f.write(f"Response:\n{response}\n")
                    f.write("\n" + "="*50 + "\n\n")
            messagebox.showinfo("Save", "AI history saved successfully!")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save file:\n{e}")

    # Button to save the AI responses
    save_ai_btn = tk.Label(
        ai_btn_frame,
        text="Save AI History",
        bg="#e9e9ee",
        fg="black",
        padx=18,
        pady=8,
        font=("Helvetica", 10)
    )
    save_ai_btn.pack(side="left", padx=5)
    save_ai_btn.bind("<Button-1>", lambda e: save_ai_history())

    # Button to clear AI history
    clear_ai_btn = tk.Label(
        ai_btn_frame,
        text="Clear AI History",
        bg="#e9e9ee",
        fg="black",
        padx=18,
        pady=8,
        font=("Helvetica", 10)
    )
    clear_ai_btn.pack(side="left", padx=5)
    clear_ai_btn.bind("<Button-1>", lambda e: clear_ai_history())

    # Button to delete a single AI history entry
    delete_ai_btn = tk.Label(
        ai_btn_frame,
        text="Delete Selected",
        bg="#e9e9ee",
        fg="black",
        padx=18,
        pady=8,
        font=("Helvetica", 10)
    )
    delete_ai_btn.pack(side="left", padx=5)
    delete_ai_btn.bind("<Button-1>", lambda e: delete_selected_ai())
    
    if single:
        notebook.add(ai_tab, text="AI Assistant")

    def set_ai_checkbox_state(state: str):
        """Function to disable/enable AI checkbox based on loading status"""
        if state == "disabled":
            ai_assist_cb.config(state="disabled")
        elif state == "enabled":
            ai_assist_cb.config(state="normal")
        elif state == "loading":
            ai_assist_cb.config(state="disabled")

    def update_ai_status():
        """Update AI status text (static fallback)"""
        if not ai_enabled.get():
            ai_status_header.config(
                text="AI Assistant: OFF\n"
                    "• Clipboard is recording only\n"
                    "• Enable AI to process copied content",
                    fg="#B00020",
                    bg="#FDECEA"
            )

    def animate_ai_status():
        """Animate the AI ON status"""
        nonlocal status_dots, status_animating

        if not session.winfo_exists():
            return

        if ai_enabled.get():
            status_animating = True

            dots = "." * (status_dots % 4)

            ai_status_header.config(
                text=f"AI Assistant: ON{dots}\n"
                    "• Copy text to analyze automatically\n"
                    "• Select a prompt to view results",
                    fg="#0A7F2E",
                    bg="#E6F4EA"
            )

            status_dots = (status_dots + 1) % 4

        else:
            status_animating = False
            update_ai_status()  # fallback to OFF message

        session.after(400, animate_ai_status)

    animate_ai_status() # Start AI status animation

    def handle_ai_error(msg):
        """Catch backend AI exceptions and display error in a message box"""
        session.after(0, lambda: messagebox.showerror("AI Error", msg))
    client.on_ai_error = handle_ai_error

    def refresh_ai():
        """Refresh the AI tab to get most recent results"""
        nonlocal current_filtered_ai
        
        if not session.winfo_exists() or client is None:
            return
        
        # Update status of AI (ON/OFF)
        update_ai_status()
        
        # AI is disabled flow
        if not ai_enabled.get():
            results = client.get_ai_results()

            selection = prompt_list.curselection()
            selected_idx = selection[0] if selection else None

            filtered_results = []

            # rebuild prompt list
            prompt_list.delete(0, tk.END)

            # Take user search query into account via search bar
            query = ai_search_var.get().lower().strip()
            for item in results:
                prompt = item["input"]
                if query in prompt.lower():
                    prompt_list.insert(tk.END, prompt)
                    filtered_results.append(item)
            # Update current AI results to reflect the new search
            current_filtered_ai = filtered_results

            # Restore selection safely
            if selected_idx is not None and selected_idx < len(filtered_results):
                prompt_list.selection_set(selected_idx)
                prompt_list.activate(selected_idx)

                # Only update response if valid selection
                response_text.delete("1.0", tk.END)
                response_text.insert(
                    tk.END,
                    filtered_results[selected_idx].get("output", "[waiting for response...]")
                )

            session.after(1000, refresh_ai)
            return

        # AI is enabled flow
        if client is not None:
            response_text.delete("1.0", tk.END)
            results = client.get_ai_results()

            current_selection = prompt_list.curselection()

            filtered_results = []

            # rebuild prompt list
            prompt_list.delete(0, tk.END)

            # Take user search query into account via search bar
            query = ai_search_var.get().lower().strip()
            for item in results:
                prompt = item["input"]
                if query in prompt.lower():
                    prompt_list.insert(tk.END, prompt)
                    filtered_results.append(item)
            # Update current AI results to reflect the new search
            current_filtered_ai = filtered_results

            # restore selection
            if current_selection:
                try:
                    prompt_list.selection_set(current_selection[0])
                    prompt_list.activate(current_selection[0])
                except:
                    pass

            # update response automatically
            """"""
            if current_selection:
                idx = current_selection[0]
                if idx < len(current_filtered_ai):
                    response_text.delete("1.0", tk.END)
                    response_text.insert(tk.END, current_filtered_ai[idx].get("output", ""))

        session.after(1000, refresh_ai)

    def on_select(event):
        selection = prompt_list.curselection()
        if not selection:
            return

        idx = selection[0]
        if idx >= len(current_filtered_ai):
            return

        item = current_filtered_ai[idx]

        # Clear current response
        response_text.delete("1.0", tk.END)
        # Insert the response correlating to the prompt selected
        response = item.get("output", "[waiting for response...]")
        response_text.insert(tk.END, response)

    # Insert all the prompts into the list
    prompt_list.bind("<<ListboxSelect>>", on_select)
    for item in client.get_ai_results():
        prompt_list.insert(tk.END, item["input"])

    # Call the refresh_ai loop
    refresh_ai()

    def on_ai_toggle():
        if not single:
            return  # Block AI outside private sessions

        if multicopy_var.get(): # Block AI if MultiCopy is on
                messagebox.showinfo("Feature Conflict", "Turn off MultiCopy before enabling AI.")
                ai_assist_var.set(False)
                return

        if ai_assist_var.get():
            status_dots = 0 # Reset AI status animation
            set_multicopy_checkbox_state("disabled") # Disable MultiCopy when AI is on

            set_ai_checkbox_state("loading") # Disable AI checkbox while turning AI on

            ai_status_msg.config(text="AI is loading...")
            session.update_idletasks()

            # Start "AI is thinking..." animation
            trigger_ai_thinking()

            # Enable AI when checkbox selected
            ai_enabled.set(True)
            # Update AI status display
            update_ai_status()

            def on_model_progress(progress, status):
                def update():
                    # Show progress bar and download info only when first update arrives
                    if progress > 0:
                        loading_label.pack(anchor="w")
                        progress_bar.pack(anchor="w", pady=(2, 0))

                    loading_label.config(text=status)
                    progress_bar["value"] = progress

                    # Hide from UI when done
                    if progress >= 100:
                        session.after(800, lambda: (
                            loading_label.pack_forget(),
                            progress_bar.pack_forget()
                        ))
                        
                session.after(0, update)

            # Do AI init in background thread to not freeze the main UI!
            def start_ai():
                try:
                    client.ai_assist()

                    if client.ai_assistant:
                        client.ai_assistant.set_mode(model_var.get())
                        client.ai_assistant.on_loading_update = on_model_progress
                        # Trigger model load explicitly
                        threading.Thread(target=client.ai_assistant.load_model, daemon=True).start()

                    # stop animation after init
                    session.after(0, stop_ai_thinking)
                    session.after(0, lambda: ai_status_msg.config(text="AI ready!"))
                    session.after(0, lambda: set_ai_checkbox_state("enabled")) # Enable AI checkbox
                    session.after(2000, lambda: ai_status_msg.config(text=""))

                except Exception as e:
                    session.after(0, lambda: ai_status_msg.config(text=f"AI failed: {e}"))
                    session.after(0, lambda: ai_assist_var.set(False))
                    session.after(0, lambda: set_ai_checkbox_state("enabled"))

            threading.Thread(target=start_ai, daemon=True).start()
            refresh_ai()
        else:
            # Disabling AI
            set_ai_checkbox_state("disabled") # Disable checkbox while turning AI off

            ai_enabled.set(False)
            update_ai_status()
            stop_ai_thinking()

            ai_status_msg.config(text="AI disabled")
            session.after(1500, lambda: ai_status_msg.config(text="")) # Clear disabled message

            client.stop_ai()

            set_ai_checkbox_state("enabled") # Enable AI checkbox after turning AI off
            set_multicopy_checkbox_state("enabled") # Re-enable MultiCopy if it was disabled due to AI

    if single:
        model_var.trace_add("write", on_model_change)

    if not single: 
        tk.Label(
            header_frame,
            text=f"Username: {username}",
            bg=BG,
            fg=TEXT,
            font=("Helvetica", 10)
        ).pack(anchor="w")
    
    tk.Label(
        header_frame, 
        text="Connected!",
        bg=BG,
        fg=TEXT,
        font=("Helveticaf", 16, "bold")
    ).pack(anchor="w")
    
    #show server address and port that the user is connected to 
    if not single:
        tk.Label(
            header_frame,
            text=f"{address}:{PORT}  |  Room: {room}",
            bg=BG,
            fg=SUBTLE,
            font=("Helvetica", 11)
        ).pack(anchor="w")
    
    passphrase_label = tk.Label(
        header_frame,
        textvariable=passphrase_var,
        bg=BG,
        fg=TEXT,
        font=("Helvetica", 11)
    )
    passphrase_label.pack(anchor="w")



    last_history_snapshot = []

    def update_passphrase(pw):
        def do_update():
            if session.winfo_exists():
                passphrase_var.set(f"Passphrase: {pw}")
        session.after(0, do_update)
    client.set_passphrase_display_callback(update_passphrase)
    if getattr(client, "room_passphrase", ""):
        update_passphrase(client.room_passphrase)
    
    def update_user_list(users):
        if users_list is None:
            return

        def do_update():
            #if session widnow closed, stop
            if not session.winfo_exists():
                return
            #clear current names in list box 
            users_list.delete(0, tk.END)
            #add each user from new list inot the list box
            for user in users:
                users_list.insert(tk.END, user)
        #run the ui update safely 
        session.after(0, do_update)
    
    #give client this function so it can update user list later
    client.set_user_list_callback(update_user_list)
    #show the current saved user list right away
    update_user_list(client.current_users)
    
    def format_history_item(item):
        if item.startswith("TEXT|"):
            text = item[5:].replace("\n", " ")
            if len(text) > 50:
                text = text[:50] + "..."
            return "TEXT: " + text
        elif item.startswith("IMG|"):
            return "IMAGE"
        return item

    def refresh_history():
        nonlocal last_history_snapshot
        if not session.winfo_exists() or client is None:
            return

        history = client.get_history()
        query = clipboard_search_var.get().lower().strip()

        # preserve selection by value, not index
        try:
            selected_value = history_list.get(history_list.curselection()[0])
        except:
            selected_value = None

        # Build display list
        display_items = []
        for item in reversed(history):
            display_text = format_history_item(item)
            if query == "" or query in display_text.lower():
                display_items.append(display_text)

        # Only update if changed
        if display_items != last_history_snapshot:
            history_list.delete(0, tk.END)

            for item in display_items:
                history_list.insert(tk.END, item)

            last_history_snapshot = display_items

            # Restore selection safely
            if selected_value in display_items:
                idx = display_items.index(selected_value)
                history_list.selection_set(idx)
                history_list.activate(idx)
                history_list.see(idx)

        if history != last_history_snapshot:
            last_history_snapshot = history
        
        session.after(1000, refresh_history)


    refresh_history()
    refresh_multicopy()
    
    ##function to run when disconnect button is clicked 
    def disconnect():
        global client
        client.disconnect()
        client = None

        #stop_global_hotkeys() # Unregister global hotkeys when disconnecting

        for i in range(1, 10):
            session.unbind_all(f"<Control-Key-{i}>")

        session.destroy()
        root.deiconify()

        
        #set_sharing_status("idle")

    session.protocol("WM_DELETE_WINDOW", disconnect) # Handle window close with disconnect function
        
    # add button to let user disconnect 
    
    disc_btn = tk.Label(
        footer_frame,
        text="Disconnect",
        bg="#BABABA",
        fg="black",
        padx=18,
        pady=8,
        font=("Helvetica", 10)
    )
    disc_btn.pack()
    disc_btn.bind("<Button-1>", lambda e: disconnect())
    

    def set_ai_thinking(state: bool):
        """Determine if the AI is processing a prompt (i.e. thinking)"""
        nonlocal ai_thinking
        ai_thinking = state

        if state:
            animate_ai_thinking()
        else:
            if 'ai_status_label' in locals():
                ai_status_label.config(text="")

    # Variables for "AI is thinking" animation
    ai_thinking = False
    ai_dots = 0
    def animate_ai_thinking():
        """AI is thinking animation function"""
        nonlocal ai_dots, ai_thinking
        if not session.winfo_exists():
            return
        if ai_thinking:
            dots = "." * (ai_dots % 4)
            if 'ai_status_label' in locals() and ai_status_label.winfo_exists():
                ai_status_label.config(text=f"AI is thinking{dots}")
            ai_dots = (ai_dots + 1) % 4
        else:
            if 'ai_status_label' in locals() and ai_status_label.winfo_exists():
                ai_status_label.config(text="")
        session.after(400, animate_ai_thinking)
    
    def trigger_ai_thinking():
        """Function to start "AI is thinking..." label"""
        if not single:
            return

        # auto stop after 2.5 seconds (fake AI delay)
        set_ai_thinking(True)
        session.after(2500, stop_ai_thinking)
    
    def stop_ai_thinking():
        """Function to stop "AI is thinking..." label"""
        nonlocal ai_thinking
        ai_thinking = False
        if 'ai_status_label' in locals() and ai_status_label.winfo_exists():
            ai_status_label.config(text="")

    # multicopy feature

    def set_multicopy_checkbox_state(state: str):
        """Function to disable/enable multicopy checkbox based on loading status"""
        if state == "disabled":
            multicopy_cb.config(state="disabled")
        elif state == "enabled":
            multicopy_cb.config(state="normal")

    def multicopy_toggle():
        if not single:
            return  # Block multicopy outside private sessions

        if client is None:
            multicopy_var.set(False)
            return

        if multicopy_cb.cget("state") == "disabled":
            return

        # If turning MultiCopy ON, AI must be OFF
        if multicopy_var.get():
            if ai_assist_var.get():
                ai_assist_var.set(False)
                on_ai_toggle()

            try:
                client.set_multicopy(True)
                ai_assist_cb.config(state="disabled")
                ai_status_msg.config(text="AI disabled while MultiCopy is enabled")
                session.after(1500, lambda: ai_status_msg.config(text="")) 
            except Exception as e:
                multicopy_var.set(False)
                messagebox.showerror("MultiCopy Error", str(e))
        else:
            try:
                client.set_multicopy(False)
                ai_assist_cb.config(state="normal")
            except Exception as e:
                messagebox.showerror("MultiCopy Error", str(e))


    if single:
        # AI is thinking label
        ai_status_label = tk.Label(
            content_frame,
            text="",
            bg=BG,
            fg="black",
            font=("MS Sans Serif", 10, "italic")
        )
        ai_status_label.pack(pady=5)
        if single:
            # Call "AI is thinking..." animation loop
            animate_ai_thinking()

        ai_assist_var = tk.BooleanVar(value=False)
        multicopy_var = tk.BooleanVar(value=False)


        # ---- checkboxes ----
        # "Features" label
        tk.Label(control_frame,
            text="Features",
            bg=BG,
            font=("MS Sans Serif", 10, "bold")
        ).pack(anchor="w")

        # AI toggle checkbox
        ai_assist_cb = tk.Checkbutton(
            control_frame,
            text="AI Assistance",
            variable=ai_assist_var,
            command=lambda: [on_ai_toggle()],
            bg=BG,
            fg="black",
            font=("MS Sans Serif", 10)
        )
        ai_assist_cb.pack(anchor="w")

        multicopy_cb = tk.Checkbutton(
            control_frame,
            text="MultiCopy",
            variable=multicopy_var,
            command=multicopy_toggle,
            bg=BG,
            fg="black",
            font=("MS Sans Serif", 10)
        )
        multicopy_cb.pack(anchor="w")

        # Label to show when AI is being loaded (i.e. user clicks "AI Assistance" checkbox)
        ai_status_msg = tk.Label(
            control_frame,
            text="",
            bg=BG,
            fg="black",
            font=("MS Sans Serif", 10, "italic")
        )
        ai_status_msg.pack(anchor="w")




        if single:
            if ai_assist_var.get():
                client.ai_assist()
            if multicopy_var.get():
                client.set_multicopy(True)

    

# functions

def handle_join_success(single=False):
    def on_success():
        server_address = EC2_IP
        #server_address = "127.0.0.1"
        if not server_address:
            messagebox.showerror("Error", "Server address not found")
            return
        room = room_entry.get().strip()
        username = username_entry.get().strip()

        if username == USERNAME_PLACEHOLDER:
            username = ""

        if room == PLACEHOLDER:
            room = ""
       
        root.withdraw()
        print("handle_join_success called")
        open_session_window(server_address, room, username, single=single)
        #start_global_hotkeys()
        #set_sharing_status("sharing")
    print("handle_join_success created")
    return lambda: root.after(0,on_success)

def create_server():
    messagebox.showinfo("Info", "Create Server is not implemented yet.")


def join_server():
    global client

    if client is not None:
        try:
            client.disconnect()
        except:
            pass
        client = None

    client = ClipboardClient()

    server_address = EC2_IP
    #server_address = "127.0.0.1"
    room = room_entry.get().strip()
    username = username_entry.get().strip()

    if room == PLACEHOLDER:
        room = ""
        
    if username == USERNAME_PLACEHOLDER:
        username = ""
    
    if not server_address:
        messagebox.showerror("Error", "Server address not found.")
        return
    if not room:
        messagebox.showerror("Error", "Please enter a room name.")
        return
    if not username:
        messagebox.showerror("Error", "Please enter a username.")
        return
        
    try:
        client.set_passphrase(ask_passphrase_fromUI)
        client.set_join_success_callback(handle_join_success(single=False))
        client.connect(server_address, PORT)
        # AI features intentionally disabled in multi-room mode
        client.startReceive()
        client.join_room(room,username)
        #client.start()
        #root.withdraw()
        #open_session_window(server_address,room)
    except Exception as e:
        messagebox.showerror("Connection Failed", str(e))

def ask_passphrase_fromUI(prompt):
    def showPrompt():
        response = simpledialog.askstring("Room Passphrase", prompt, parent =root)
        if response is None:
            response = ""
        client.send_passphrase(response)
    root.after(0,showPrompt)

def join_single_server():
    global client

    if client is not None:
        try:
            client.disconnect()
        except Exception:
            pass
        client = None

    client = ClipboardClient()

    server_address = EC2_IP

    if not server_address:
        messagebox.showerror("Error", "Server address not found.")
        return
    username = username_entry.get().strip()

    # if username == USERNAME_PLACEHOLDER:
    #     username = ""

    # if not username:
    #     messagebox.showerror("Error", "Please enter a username.")
    #     return
    username = "Private Server"
    try:
        client.set_join_success_callback(handle_join_success(single=True))
        client.connect_single(server_address, PORT, username)
        client.startReceive()
    except Exception as e:
        messagebox.showerror("Connection Failed", str(e))

# main
root = tk.Tk()
root.title("Shared Clipboard")
root.geometry("720x540")
root.minsize(720, 540)
root.configure(bg=BG)
root.resizable(True, True)


panel = tk.Frame(root, bg=CARD, bd=1, relief="solid", highlightthickness=1, highlightbackground=BORDER)
panel.pack(fill="both", expand=True, padx=40, pady=40)

#title
title = tk.Label(
    panel,
    text="Shared Clipboard",
    bg=BG,
    fg="black",
    font=("MS Sans Serif", 16, "bold")
)
title.pack(pady=20)

section = tk.Frame(panel, bg=BG, bd=1, relief="ridge")
section.pack(padx=30, pady=10, fill="both", expand=True)



# join server row 
join_frame = tk.Frame(section, bg=BG)
join_frame.pack(pady=20)




room_entry = tk.Entry(
    join_frame,
    width=25,
    bd=0,
    relief="flat",
    bg="white",
    fg=TEXT,
    highlightthickness=1,
    highlightbackground=BORDER,
    highlightcolor=BORDER,
    insertbackground=TEXT,
    font=("Helvetica", 11)
)
room_entry.pack(pady=8)

username_entry = tk.Entry(
    join_frame,
    width=25,
    bd=0,
    relief="flat",
    bg="white",
    fg=TEXT,
    highlightthickness=1,
    highlightbackground=BORDER,
    highlightcolor=BORDER,
    insertbackground=TEXT,
    font=("Helvetica", 11)
)
username_entry.pack(pady=8)

USERNAME_PLACEHOLDER = "Enter username"

username_entry.insert(0, USERNAME_PLACEHOLDER)
username_entry.config(fg="gray")


tk.Label(
    section,
    text="OR",
    bg=BG,
    fg="black",
    font=("MS Sans Serif", 10, "bold")
).pack(pady=5)

join_btn = tk.Label(
    join_frame,
    text="Join Server",
    bg="#e9e9ee",
    fg="black",
    padx=18,
    pady=8,
    font=("Helvetica", 10)
)
join_btn.pack(pady=8)
join_btn.bind("<Button-1>", lambda e: join_server())

PLACEHOLDER = "Enter room name"

room_entry.insert(0, PLACEHOLDER)
room_entry.config(fg="gray")

def on_focus_in(event):
    if room_entry.get() == PLACEHOLDER:
        room_entry.delete(0, tk.END)
    room_entry.config(fg="black")


def on_focus_out(event):
    if not room_entry.get():
        room_entry.insert(0, PLACEHOLDER)
        room_entry.config(fg="gray")

room_entry.bind("<FocusIn>", on_focus_in)
room_entry.bind("<FocusOut>", on_focus_out)

def on_username_focus_in(event):
    if username_entry.get() ==  USERNAME_PLACEHOLDER:
        username_entry.delete(0,tk.END)
    username_entry.config(fg="black")
    
def on_username_focus_out(event):
    if not username_entry.get():
        username_entry.insert(0,USERNAME_PLACEHOLDER)
        username_entry.config(fg="gray")
username_entry.bind("<FocusIn>", on_username_focus_in)
username_entry.bind("<FocusOut>", on_username_focus_out)
    
single_frame = tk.Frame(section, bg=BG)
single_frame.pack(pady=10)

single_btn = tk.Label(
    single_frame,
    text="Join Private Session",
    bg="#e9e9ee",
    fg="black",
    padx=18,
    pady=8,
    font=("Helvetica", 10)
)
single_btn.pack(pady=8)
single_btn.bind("<Button-1>", lambda e: join_single_server())





# checkboxes
checkbox_frame = tk.Frame(section, bg=BG)
checkbox_frame.pack(pady=20)



#footer
footer = tk.Label(
    panel,
    text="Shared Clipboard Utility",
    bg=BG,
    fg="black",
    font=("MS Sans Serif", 9)
)
footer.pack(side="bottom", pady=10)

start_status_server()
start_hotkey_server()
start_hotkey_listener()
root.mainloop()