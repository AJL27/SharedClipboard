"""
AI assistant module for clipboard. Uses local GPT models via gpt4all.
Provides async inference, model selection, and history-safe responses.
"""

import threading
import time
from collections import deque
import re
from google import genai
import os
from gpt4all import GPT4All

# client = genai.Client(api_key="AIzaSyCdS6qlRll2lzTNXPqzrYGbm0-VLcwruCE")

class AIAssistant:
    def __init__(self, client,
                 model_local="mistral-7b-instruct-v0.1.Q4_0.gguf",
                 model_detailed="gemini"):
        """
        client: ClipboardClient instance
        model_local: small, quick model
        model_detailed: larger, detailed model
        """
        self.client = client
        self.gemini_api_key = None
        self.gemini_model = "gemini-3-flash-preview"
        self.model_local = model_local
        self.model_detailed = model_detailed
        self.mode = "local"
        self._thread = None
        self.running = False
        self.ai_model = None  # GPT4All instance
        self.gemini_client = None
        self.clip_queue = deque(maxlen=50)  # queued clipboard entries
        self.queue_lock = threading.Lock()
        self.model_loading = False
        self.loading_progress = 0
        self.loading_status = "idle"
        self.on_loading_update = None

    def set_gemini_key(self, key: str):
        """Set the gemini api key"""
        self.gemini_api_key = key.strip()

        if not self.gemini_api_key:
            print("[AI] Empty Gemini key")
            self.gemini_client = None
            return
        
        self.gemini_client = genai.Client(api_key=self.gemini_api_key)
        print("[AI] Gemini initialized")

    def process_prompt_gemini(self, prompt: str) -> str:
        """Handles Gemini API requests"""
        if not self.gemini_client:
            raise Exception("[AI] Please set a Gemini API key first")

        try:
            full_prompt = f"""
You are a helpful clipboard assistant.

Rules:
- Explain clearly like a tutor
- 2-5 sentences max
- Keep it simple
- Output ONLY plain text
- Do NOT use markdown, asterisks (*), underscores (_), backticks (`), or LaTeX ($)
- Do NOT use bold, italics, or any special formatting
- Do NOT include symbols like ** or $

Input:
{prompt}
"""
            response = self.gemini_client.models.generate_content(
                model="gemini-3-flash-preview",
                contents=full_prompt
            )
            return response.text.strip()

        except Exception as e:
            return f"AI temporarily unavailable: {e}"

    def load_model(self):
        """Load GPT4All model with realistic simulated download progress"""
        model_name = self.model_local if self.mode == "local" else self.model_detailed
        if self.ai_model and getattr(self, "current_model_name", None) == model_name:
            return
        if self.model_loading:
            return

        self.model_loading = True
        self.loading_progress = 0
        self.loading_status = "starting"

        # Configuration for dowload simulation
        TOTAL_MIB = 4.11 * 1024      # ~4210 MiB
        SPEED_MIB_S = 11             # avg between 10–12
        UPDATE_INTERVAL = 0.2        # seconds per UI update

        start_time = time.time()

        def push(progress, status):
            self.loading_progress = progress
            self.loading_status = status
            if self.on_loading_update:
                self.on_loading_update(progress, status)

        try:
            if self.mode == "local":
                model_dir = os.path.join(os.getcwd(), "models")
                os.makedirs(model_dir, exist_ok=True)
                push(0, "Preparing download...")

                # ---- START MODEL LOAD IN BACKGROUND ----
                model_done = {"ready": False}

                def load_model_thread():
                    try:
                        self.ai_model = GPT4All(
                            model_name,
                            model_path=model_dir,
                            allow_download=True,
                            verbose=False
                        )
                    finally:
                        model_done["ready"] = True

                threading.Thread(target=load_model_thread, daemon=True).start()

                # Simulated progress loop
                downloaded = 0.0
                while not model_done["ready"]:
                    time.sleep(UPDATE_INTERVAL)

                    downloaded += SPEED_MIB_S * UPDATE_INTERVAL
                    percent = min(int((downloaded / TOTAL_MIB) * 100), 95)

                    elapsed = int(time.time() - start_time)
                    push(percent, f"Downloading local AI model... {percent}% ({elapsed}s)")

                # Finalization for download!
                push(97, "Finalizing model...")
                time.sleep(0.5)
                push(100, "Ready")
                self.current_model_name = model_name

        except Exception as e:
            push(0, f"Error: {e}")

        finally:
            self.model_loading = False



    def set_mode(self, backend: str):
        """Switch model: 'local' or 'gemini'"""
        if backend not in ("local", "gemini"):
            backend = "local"
        self.mode = backend

    def start(self):
        """Start async AI clipboard monitoring"""
        if self._thread and self._thread.is_alive():
            return  # already running
        self.running = True
        # Load model in background
        threading.Thread(target=self.load_model, daemon=True).start()
        self._thread = threading.Thread(target=self._ai_loop, daemon=True)
        self._thread.start()
        print("[AI] Assistant started")

    def stop(self):
        """Stop AI assistant"""
        self.running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1)
        print("[AI] Assistant stopped")

    def enqueue_clipboard(self, text: str):
        """Add clipboard entry to AI queue"""
        with self.queue_lock:
            self.clip_queue.append(text)

    def _ai_loop(self):
        """Background thread processing AI prompts"""
        while self.running:
            # create the queue of AI prompts
            queue_copy = []

            # Acquire the lock to prevent race conditions
            with self.queue_lock:
                if self.clip_queue:
                    # If a class queue exists, copy it locally to this function and clear the class one
                    queue_copy = self.clip_queue.copy()
                    self.clip_queue.clear()

            # Process each AI prompt waiting in the queue
            for prompt in queue_copy:
                if prompt.startswith("TEXT|"):
                    prompt = prompt[len("TEXT|"):]
                if prompt.startswith("IMG|"):
                    prompt = prompt[len("IMG|"):]
                try:
                    response = self.process_prompt(prompt)
                except Exception as e:
                    response = None
                    # Notify the UI of the failed gemini call
                    if self.client and hasattr(self.client, "on_ai_error"):
                        self.client.on_ai_error(str(e))

                if response:
                    # Store ONLY in AI results (no clipboard writes)
                    with self.client.ai_lock:
                        self.client.ai_results.append({
                            "input": prompt,
                            "output": response
                        })

                time.sleep(0.05)

            time.sleep(0.3)

    def process_prompt(self, prompt: str) -> str:
        """Route to process function based on AI model selected"""
        if self.mode == "local":
            return self.process_prompt_local(prompt)
        elif self.mode == "gemini":
            return self.process_prompt_gemini(prompt)

    def process_prompt_local(self, prompt: str) -> str:
        """Generate AI response using the selected model"""
        if not self.ai_model:
            return f"[AI loading... please wait]"
        try:
            formatted = f"""You are a strict clipboard assistant.

RULES:
- Output ONLY the final answer
- No explanations
- Do NOT use markdown, asterisks (*), underscores (_), backticks (`), or LaTeX ($)
- Do NOT use bold, italics, or any special formatting
- Do NOT include symbols like ** or $
- No tags (<|assistant|>, <|endoftext|>)
- No extra text
- Max 1 sentence
- If math: return only the result in plain numbers

USER INPUT: {prompt}
ANSWER:"""
            result = self.ai_model.generate(
                formatted,
                temp=0.0,
                top_p=0.7,
                max_tokens=80
            )
            return self.clean_response(result)
        except Exception as e:
            return f"[AI error]: {e}"
        

    def clean_response(self, text: str) -> str:
        """Clean AI response for better output"""
        # remove known tokens
        text = text.replace("<|assistant|>", "")
        text = text.replace("<|user|>", "")
        text = text.replace("<|endoftext|>", "")
        # remove HTML/comments
        text = re.sub(r"<!--.*?-->", "", text)
        # remove "support=" style leakage
        text = text.split("support=")[0]
        return text.strip()