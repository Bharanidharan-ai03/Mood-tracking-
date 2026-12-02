import os
import sys
import time
import json
import base64
import threading
import subprocess
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
import serial
import requests
import winsound
from datetime import datetime, timedelta

import moodmate_db as db

# Configuration
SERIAL_PORT = "COM5"
SERIAL_BAUD = 115200
API_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
API_KEY = os.environ.get("GEMINI_API_KEY", "")

VOICES = ["Kore", "Zephyr", "Puck", "Charon", "Fenrir", "Leda", "Orus", "Aoede", "Callirrhoe", "Autonoe", "Enceladus", "Iapetus", "Umbriel", "Algieba", "Despina", "Erinome", "Algenib", "Rasalgethi", "Laomedeia", "Achernar", "Alnilam", "Schedar", "Gacrux", "Pulcherrima", "Achird", "Zubenelgenubi", "Vindemiatrix", "Sadachbia", "Sadaltager", "Sulafat"]

# Init DB
db.initialize()
db.start_session()

class MoodMateDashboard(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("AI MOOD MATE")
        self.geometry("1120x830")
        self.minsize(920, 700)
        self.configure(bg="#141928")
        
        self.esp32 = None
        self.serial_running = False
        self.face_process = None
        
        self.latest_bpm = "0"
        self.latest_ir = "0"
        self.latest_finger = "NO"
        self.latest_expression = "Not started"
        self.latest_confidence = 0.0
        
        self.last_sensor_save = 0
        self.last_face_save = 0
        self.previous_interaction_id = None
        
        self.setup_ui()
        self.start_serial_listener()
        self.refresh_weekly_stats()
        self.after(10000, self.periodic_session_touch)

    def setup_ui(self):
        # Header
        header = tk.Frame(self, bg="#141928")
        header.pack(fill=tk.X, padx=18, pady=18)
        tk.Label(header, text="AI MOOD MATE", font=("Arial", 29, "bold"), fg="white", bg="#141928").pack(anchor="w")
        tk.Label(header, text="Heart Rate + Facial Expression + Bilingual Voice (Tamil & English) + Weekly AI Insights", font=("Nirmala UI", 11), fg="lightgray", bg="#141928").pack(anchor="w")
        
        # Tabs
        style = ttk.Style()
        style.theme_use('default')
        style.configure("TNotebook", background="#141928", borderwidth=0)
        style.configure("TNotebook.Tab", background="#273046", foreground="white", font=("Nirmala UI", 12, "bold"), padding=[10, 5])
        style.map("TNotebook.Tab", background=[("selected", "#3B82F6")])
        
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=18, pady=10)
        
        self.tab_monitor = tk.Frame(self.notebook, bg="#141928")
        self.tab_weekly = tk.Frame(self.notebook, bg="#141928")
        
        self.notebook.add(self.tab_monitor, text="Live Monitoring & AI Companion")
        self.notebook.add(self.tab_weekly, text="Weekly Usage, Charts & AI Advice")
        
        self.setup_monitor_tab()
        self.setup_weekly_tab()
        
        if API_KEY:
            self.lbl_gemini.config(text="Gemini AI: API key detected", fg="#68D391")
        else:
            self.lbl_gemini.config(text="Gemini AI: API key missing", fg="#FC8181")
            self.append_chat("System: Configure GEMINI_API_KEY environment variable.\n\n")

    def setup_monitor_tab(self):
        # Cards
        cards_frame = tk.Frame(self.tab_monitor, bg="#141928")
        cards_frame.pack(fill=tk.X, padx=10, pady=10)
        cards_frame.columnconfigure((0,1,2,3), weight=1)
        
        self.lbl_bpm = self.create_card(cards_frame, "HEART RATE", "-- BPM", 0)
        self.lbl_finger = self.create_card(cards_frame, "FINGER STATUS", "Waiting", 1)
        self.lbl_ir = self.create_card(cards_frame, "IR SENSOR", "--", 2)
        self.lbl_face = self.create_card(cards_frame, "FACIAL EXPRESSION", "Camera Off", 3)
        
        # Status Bar
        status_frame = tk.Frame(self.tab_monitor, bg="#141928")
        status_frame.pack(fill=tk.X, padx=15, pady=5)
        self.lbl_esp32 = tk.Label(status_frame, text="ESP32: Connecting...", font=("Arial", 11, "bold"), fg="#F6E05E", bg="#141928")
        self.lbl_esp32.pack(side=tk.LEFT, expand=True)
        self.lbl_gemini = tk.Label(status_frame, text="Gemini AI: Checking...", font=("Arial", 11, "bold"), fg="#F6E05E", bg="#141928")
        self.lbl_gemini.pack(side=tk.LEFT, expand=True)
        self.lbl_camera = tk.Label(status_frame, text="Camera: Idle", font=("Arial", 11, "bold"), fg="#F6E05E", bg="#141928")
        self.lbl_camera.pack(side=tk.LEFT, expand=True)
        
        # Chat
        chat_frame = tk.LabelFrame(self.tab_monitor, text="CONVERSATION", bg="#141928", fg="lightgray", font=("Nirmala UI", 10, "bold"))
        chat_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        self.chat_area = scrolledtext.ScrolledText(chat_frame, bg="#0C101C", fg="white", font=("Nirmala UI", 12), wrap=tk.WORD)
        self.chat_area.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.chat_area.insert(tk.END, "Hello! வணக்கம்! I'm your AI MoodMate companion.\nChoose English or Tamil below, start your facial camera or place your finger on the sensor, and tell me how you're feeling!\n\n")
        self.restore_recent_chat()
        
        # Input & Controls
        ctrl_frame = tk.Frame(self.tab_monitor, bg="#141928")
        ctrl_frame.pack(fill=tk.X, padx=10, pady=5)
        
        input_sub = tk.Frame(ctrl_frame, bg="#141928")
        input_sub.pack(fill=tk.X, pady=5)
        self.msg_entry = tk.Entry(input_sub, font=("Nirmala UI", 13), bg="#1E293B", fg="white", insertbackground="white")
        self.msg_entry.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
        self.msg_entry.bind("<Return>", lambda e: self.send_message())
        self.btn_send = tk.Button(input_sub, text="SEND", font=("Arial", 11, "bold"), bg="#3B82F6", fg="white", relief=tk.FLAT, command=self.send_message)
        self.btn_send.pack(side=tk.RIGHT)
        
        opt_sub = tk.Frame(ctrl_frame, bg="#141928")
        opt_sub.pack(fill=tk.X, pady=5)
        tk.Label(opt_sub, text="Language:", fg="lightgray", bg="#141928", font=("Nirmala UI", 11)).pack(side=tk.LEFT)
        self.cbo_lang = ttk.Combobox(opt_sub, values=["English", "Tamil"], state="readonly", width=10, font=("Nirmala UI", 11))
        self.cbo_lang.set("English")
        self.cbo_lang.pack(side=tk.LEFT, padx=(5,15))
        
        tk.Label(opt_sub, text="Voice:", fg="lightgray", bg="#141928", font=("Nirmala UI", 11)).pack(side=tk.LEFT)
        self.cbo_voice = ttk.Combobox(opt_sub, values=VOICES, state="readonly", width=12, font=("Nirmala UI", 11))
        self.cbo_voice.set("Kore")
        self.cbo_voice.pack(side=tk.LEFT, padx=(5,15))
        
        self.var_autoplay = tk.BooleanVar(value=True)
        tk.Checkbutton(opt_sub, text="Auto-play voice", variable=self.var_autoplay, bg="#141928", fg="lightgray", selectcolor="#1E293B", font=("Nirmala UI", 11)).pack(side=tk.LEFT, padx=(0,15))
        
        self.btn_cam = tk.Button(opt_sub, text="START CAMERA", font=("Arial", 10, "bold"), bg="#10B981", fg="white", relief=tk.FLAT, command=self.toggle_camera)
        self.btn_cam.pack(side=tk.LEFT)
        
        audio_sub = tk.Frame(ctrl_frame, bg="#141928")
        audio_sub.pack(fill=tk.X, pady=5)
        self.btn_play = tk.Button(audio_sub, text="PLAY VOICE", font=("Arial", 10, "bold"), bg="#475569", fg="white", relief=tk.FLAT, state=tk.DISABLED, command=self.play_audio)
        self.btn_play.pack(side=tk.LEFT, padx=(0, 10))
        self.btn_stop = tk.Button(audio_sub, text="STOP VOICE", font=("Arial", 10, "bold"), bg="#475569", fg="white", relief=tk.FLAT, state=tk.DISABLED, command=self.stop_audio)
        self.btn_stop.pack(side=tk.LEFT, padx=(0, 15))
        self.lbl_audio = tk.Label(audio_sub, text="Voice Player: No audio generated yet", fg="#94A3B8", bg="#141928", font=("Nirmala UI", 11))
        self.lbl_audio.pack(side=tk.LEFT)

    def setup_weekly_tab(self):
        top_frame = tk.Frame(self.tab_weekly, bg="#141928")
        top_frame.pack(fill=tk.X, padx=15, pady=10)
        self.lbl_summary = tk.Label(top_frame, text="Loading your last 7 days...", font=("Nirmala UI", 12, "bold"), fg="white", bg="#141928")
        self.lbl_summary.pack(anchor="w", pady=(0,10))
        
        btn_row = tk.Frame(top_frame, bg="#141928")
        btn_row.pack(anchor="w", pady=(0,10))
        tk.Button(btn_row, text="REFRESH CHART", font=("Arial", 10, "bold"), bg="#3B82F6", fg="white", relief=tk.FLAT, command=self.refresh_weekly_stats).pack(side=tk.LEFT, padx=(0,10))
        self.btn_advice = tk.Button(btn_row, text="GENERATE AI ADVICE", font=("Arial", 10, "bold"), bg="#10B981", fg="white", relief=tk.FLAT, command=self.generate_advice)
        self.btn_advice.pack(side=tk.LEFT)
        
        # Chart Canvas
        self.canvas = tk.Canvas(self.tab_weekly, height=320, bg="#1E293B", highlightthickness=1, highlightbackground="#475569")
        self.canvas.pack(fill=tk.X, padx=15)
        
        # Advice Area
        adv_frame = tk.LabelFrame(self.tab_weekly, text="AI WEEKLY ADVICE", bg="#141928", fg="lightgray", font=("Nirmala UI", 10, "bold"))
        adv_frame.pack(fill=tk.BOTH, expand=True, padx=15, pady=10)
        self.advice_area = scrolledtext.ScrolledText(adv_frame, bg="#0C101C", fg="white", font=("Nirmala UI", 12), wrap=tk.WORD)
        self.advice_area.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

    def create_card(self, parent, title, val, col):
        frame = tk.Frame(parent, bg="#273046", bd=1, relief=tk.SOLID)
        frame.grid(row=0, column=col, sticky="nsew", padx=8)
        tk.Label(frame, text=title, font=("Arial", 11, "bold"), fg="lightgray", bg="#273046").pack(pady=(15,5))
        lbl = tk.Label(frame, text=val, font=("Arial", 20, "bold"), fg="white", bg="#273046")
        lbl.pack(pady=(0,15))
        return lbl

    def start_serial_listener(self):
        def listen():
            try:
                self.esp32 = serial.Serial(SERIAL_PORT, SERIAL_BAUD, timeout=1)
                self.serial_running = True
                self.after(0, lambda: self.lbl_esp32.config(text=f"ESP32: Connected ({SERIAL_PORT})", fg="#68D391"))
            except Exception as e:
                self.after(0, lambda: self.lbl_esp32.config(text=f"ESP32: Failed ({SERIAL_PORT})", fg="#FC8181"))
                return

            while self.serial_running:
                try:
                    if self.esp32.in_waiting:
                        line = self.esp32.readline().decode('utf-8', errors='ignore').strip()
                        if line.startswith("BPM="):
                            parts = line.split(",")
                            if len(parts) >= 3:
                                bpm = parts[0].split("=")[1]
                                ir = parts[1].split("=")[1]
                                finger = parts[2].split("=")[1]
                                
                                self.latest_bpm = bpm
                                self.latest_ir = ir
                                self.latest_finger = finger
                                
                                bpm_val = float(bpm)
                                ir_val = int(ir)
                                is_finger = (finger.upper() == "YES")
                                
                                self.after(0, lambda b=bpm_val, i=ir, f=finger: self.update_sensors(b, i, f))
                                
                                now = time.time()
                                if is_finger and bpm_val > 0 and (now - self.last_sensor_save) >= 30:
                                    self.last_sensor_save = now
                                    db.save_sensor_reading(bpm_val, ir_val, True)
                except Exception:
                    time.sleep(1)
        threading.Thread(target=listen, daemon=True).start()

    def update_sensors(self, bpm, ir, finger):
        self.lbl_bpm.config(text=f"{bpm:.1f} BPM" if bpm > 0 else "-- BPM")
        self.lbl_ir.config(text=ir)
        self.lbl_finger.config(text="Detected" if finger.upper()=="YES" else "Not detected")

    def toggle_camera(self):
        if self.face_process and self.face_process.poll() is None:
            self.face_process.terminate()
            self.face_process = None
            self.btn_cam.config(text="START CAMERA", bg="#10B981")
            self.lbl_camera.config(text="Camera: Stopped", fg="#F6E05E")
            self.lbl_face.config(text="Camera Off")
            return

        def run_cam():
            try:
                self.face_process = subprocess.Popen([sys.executable, "-u", "moodmate_facerec.py"], 
                                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8')
                self.after(0, lambda: self.btn_cam.config(text="STOP CAMERA", bg="#EF4444"))
                
                while self.face_process and self.face_process.poll() is None:
                    line = self.face_process.stdout.readline().strip()
                    if not line: break
                    
                    if line.startswith("STATUS="):
                        self.after(0, lambda s=line[7:]: self.lbl_camera.config(text=f"Camera: {s}", fg="#68D391"))
                    elif line.startswith("ERROR="):
                        self.after(0, lambda s=line: self.append_chat(f"Camera Log: {s}\n"))
                    elif line.startswith("FACE="):
                        parts = line.split(",")
                        if len(parts) >= 2:
                            expr = parts[0].split("=")[1].strip()
                            conf = float(parts[1].split("=")[1].strip())
                            self.latest_expression = expr
                            self.latest_confidence = conf
                            
                            disp = "No Face" if expr == "No Face" else f"{expr} ({int(conf*100)}%)"
                            self.after(0, lambda d=disp: self.lbl_face.config(text=d))
                            
                            now = time.time()
                            if expr != "No Face" and expr != "Camera Error" and (now - self.last_face_save) >= 15:
                                self.last_face_save = now
                                db.save_mood(expr, conf, expr)
            except Exception as e:
                self.after(0, lambda: self.append_chat(f"System: Failed to start Python camera script. {e}\n"))
            finally:
                self.after(0, lambda: self.btn_cam.config(text="START CAMERA", bg="#10B981"))
                self.after(0, lambda: self.lbl_camera.config(text="Camera: Stopped", fg="#F6E05E"))
                self.after(0, lambda: self.lbl_face.config(text="Camera Off"))

        threading.Thread(target=run_cam, daemon=True).start()

    def send_message(self):
        msg = self.msg_entry.get().strip()
        if not msg: return
        if not API_KEY:
            self.append_chat("System: Gemini API key is missing.\n")
            return
            
        lang = self.cbo_lang.get()
        voice = self.cbo_voice.get()
        
        self.msg_entry.delete(0, tk.END)
        self.append_chat(f"YOU [{lang}]: {msg}\n\n")
        db.save_chat("USER", msg, lang)
        
        self.btn_send.config(state=tk.DISABLED)
        self.lbl_gemini.config(text=f"Gemini AI: Thinking ({lang})...")

        def background_ai():
            try:
                lang_instruction = "Please reply entirely in natural, warm, conversational Tamil (தமிழ்) script. " if lang == "Tamil" else "Please reply entirely in warm, natural, conversational English. "
                prompt = (f"{lang_instruction}Even if the user writes in another language, reply in {lang}.\n\n"
                          f"User message: {msg}\n\n[Current MoodMate Biometric & Facial Context]\n"
                          f"- Heart rate: {self.latest_bpm} BPM (Finger: {self.latest_finger})\n"
                          f"- Webcam expression: {self.latest_expression} (Conf: {self.latest_confidence*100:.0f}%)\n\n"
                          f"Treat biometrics as approximate context. Keep your response concise, caring, and supportive.")
                
                # Chat Request
                chat_payload = {"model": "gemini-3.5-flash-lite", "input": prompt}
                if self.previous_interaction_id: chat_payload["previous_interaction_id"] = self.previous_interaction_id
                
                res = requests.post(API_URL, headers={"Content-Type": "application/json", "x-goog-api-key": API_KEY}, json=chat_payload)
                res.raise_for_status()
                res_data = res.json()
                
                reply_text = res_data.get("text", "")
                self.previous_interaction_id = res_data.get("id", self.previous_interaction_id)
                
                db.save_chat("MOODMATE", reply_text, lang)
                self.after(0, lambda: self.append_chat(f"MOODMATE ({lang}): {reply_text}\n\n"))
                
                # TTS Request
                style_prompt = f"Speak warmly, clearly, and naturally in {lang} like a caring friend."
                tts_payload = {
                    "model": "gemini-3.8-flash-tts",
                    "input": [{"type": "user_input", "content": [{"type": "text", "text": reply_text, "annotations": [{"type": "speech_metadata", "style": style_prompt}]}]}],
                    "response_format": {"type": "audio"},
                    "generation_config": {"speech_config": [{"voice": voice}]}
                }
                self.after(0, lambda: self.lbl_audio.config(text=f"Generating {lang} voice..."))
                
                tts_res = requests.post(API_URL, headers={"Content-Type": "application/json", "x-goog-api-key": API_KEY}, json=tts_payload)
                tts_res.raise_for_status()
                tts_data = tts_res.json()
                
                audio_b64 = tts_data.get("data")
                if audio_b64:
                    with open("MoodMateVoice.wav", "wb") as f:
                        f.write(base64.b64decode(audio_b64))
                    self.after(0, lambda: self.btn_play.config(state=tk.NORMAL))
                    if self.var_autoplay.get():
                        self.after(0, self.play_audio)
                    else:
                        self.after(0, lambda: self.lbl_audio.config(text="Voice Player: Ready"))
                
                self.after(0, lambda: self.lbl_gemini.config(text="Gemini AI: Connected"))
            except Exception as e:
                self.after(0, lambda: self.append_chat(f"System: Gemini Error: {e}\n\n"))
                self.after(0, lambda: self.lbl_gemini.config(text="Gemini AI: Error", fg="#FC8181"))
            finally:
                self.after(0, lambda: self.btn_send.config(state=tk.NORMAL))
                self.after(0, self.refresh_weekly_stats)
                
        threading.Thread(target=background_ai, daemon=True).start()

    def play_audio(self):
        if not os.path.exists("MoodMateVoice.wav"): return
        self.btn_stop.config(state=tk.NORMAL)
        self.lbl_audio.config(text="Voice Player: Playing...")
        # winsound runs asynchronously
        winsound.PlaySound("MoodMateVoice.wav", winsound.SND_FILENAME | winsound.SND_ASYNC)

    def stop_audio(self):
        winsound.PlaySound(None, winsound.SND_PURGE)
        self.btn_stop.config(state=tk.DISABLED)
        self.lbl_audio.config(text="Voice Player: Stopped")

    def append_chat(self, text):
        self.chat_area.insert(tk.END, text)
        self.chat_area.see(tk.END)

    def restore_recent_chat(self):
        with db.connect() as conn:
            rows = conn.execute("SELECT speaker, message, language FROM chat_history ORDER BY id DESC LIMIT 20").fetchall()
            if rows:
                self.append_chat("\n--- RECENT SAVED CONVERSATION ---\n")
                for row in reversed(rows):
                    self.append_chat(f"{row['speaker']} [{row['language']}]: {row['message']}\n\n")
                self.append_chat("--------------------------------\n\n")

    def refresh_weekly_stats(self):
        def task():
            stats = db.get_last_7_days_stats()
            summary = db.get_weekly_stats()
            self.after(0, lambda: self.update_chart_ui(stats, summary))
        threading.Thread(target=task, daemon=True).start()
        
    def update_chart_ui(self, stats, summary):
        text = f"Last 7 Days | Avg BPM: {summary['average_bpm']:.1f} | Peak: {summary['highest_bpm']:.1f} | Usage: {summary['total_usage_minutes']:.1f}m | Top Face: {summary['top_expression']}"
        self.lbl_summary.config(text=text)
        
        c = self.canvas
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < 10: w, h = 750, 320 # Fallback before window draws
        
        left, right, top, bottom = 60, w - 30, 40, h - 70
        chart_h, chart_w = max(80, bottom - top), max(100, right - left)
        
        c.create_line(left, top, left, bottom, fill="#A0B4C8")
        c.create_line(left, bottom, right, bottom, fill="#A0B4C8")
        
        if not stats: return
        
        max_bpm = max(120, max([s["highest_bpm"] for s in stats]))
        max_bpm = ((max_bpm // 20) + 1) * 20
        
        for tick in range(5):
            y = bottom - (tick * chart_h / 4)
            c.create_line(left, y, right, y, fill="#374155")
            c.create_text(left - 10, y, text=f"{max_bpm * tick / 4:.0f}", fill="lightgray", anchor="e", font=("Arial", 10))
            
        slot = chart_w / max(1, len(stats))
        bar_w = max(10, min(26, slot / 4))
        prev_x, prev_y = -1, -1
        
        for i, d in enumerate(stats):
            cx = left + slot * i + slot / 2
            
            # Avg BPM (Blue)
            bh = (d["average_bpm"] / max_bpm) * chart_h
            c.create_rectangle(cx - bar_w - 2, bottom - bh, cx - 2, bottom, fill="#419BE6", outline="")
            
            # Usage (Orange, capped at 120m)
            uh = (min(d["usage_minutes"], 120) / 120) * chart_h
            c.create_rectangle(cx + 2, bottom - uh, cx + bar_w + 2, bottom, fill="#F0AA4B", outline="")
            
            # Peak BPM (Crimson)
            if d["highest_bpm"] > 0:
                py = bottom - (d["highest_bpm"] / max_bpm * chart_h)
                c.create_oval(cx - 4, py - 4, cx + 4, py + 4, fill="#F55F73", outline="")
                if prev_x != -1:
                    c.create_line(prev_x, prev_y, cx, py, fill="#F55F73", width=2)
                prev_x, prev_y = cx, py
                
            # Date & Expr
            date_str = d["date"][-5:] # MM-DD
            c.create_text(cx, bottom + 15, text=date_str, fill="white", font=("Arial", 10))
            
            expr = d["dominant_expression"]
            expr_short = "No Face" if expr in (None, "None") else ("Smile" if "Smiling" in expr else ("Calm" if "Neutral" in expr else "Focused"))
            c.create_text(cx, bottom + 32, text=expr_short, fill="#91E1AA", font=("Arial", 9))
            
        # Legend
        ly = h - 15
        c.create_rectangle(left, ly-10, left+10, ly, fill="#419BE6", outline="")
        c.create_text(left+15, ly-5, text="Avg BPM", fill="white", anchor="w")
        c.create_oval(left+115, ly-10, left+125, ly, fill="#F55F73", outline="")
        c.create_text(left+130, ly-5, text="Peak BPM", fill="white", anchor="w")
        c.create_rectangle(left+215, ly-10, left+225, ly, fill="#F0AA4B", outline="")
        c.create_text(left+230, ly-5, text="Usage (120m scale)", fill="white", anchor="w")

    def generate_advice(self):
        if not API_KEY:
            self.advice_area.delete("1.0", tk.END)
            self.advice_area.insert(tk.END, "Gemini API key is missing.")
            return
            
        lang = self.cbo_lang.get()
        self.btn_advice.config(state=tk.DISABLED)
        self.advice_area.delete("1.0", tk.END)
        self.advice_area.insert(tk.END, f"Analyzing your 7-day heart rate, usage, and facial expression trends in {lang}...")
        
        def task():
            try:
                stats = db.get_last_7_days_stats()
                week = db.get_weekly_stats()
                
                report = f"Weekly Avg BPM: {week['average_bpm']:.1f}\nWeekly Peak BPM: {week['highest_bpm']:.1f}\nApp Usage: {week['total_usage_minutes']:.1f} mins\nTop Expression: {week['top_expression']} ({week['expression_samples']} samples)\n\nDaily:\n"
                for d in stats:
                    report += f"- {d['date']}: Avg {d['average_bpm']:.1f}, Peak {d['highest_bpm']:.1f}, Usage {d['usage_minutes']:.1f}m, Face: {d['dominant_expression']}\n"
                    
                prompt = (f"Reply entirely in {lang}. Review this user's 7-day heart rate, app usage, and facial expressions chart data:\n{report}\n"
                          f"Provide:\n1. A brief summary of their patterns.\n2. Three practical lifestyle/relaxation tips tailored to this data.\n"
                          f"3. A gentle disclaimer that sensor/webcam readings are approximate context, not medical diagnoses.")
                          
                res = requests.post(API_URL, headers={"Content-Type": "application/json", "x-goog-api-key": API_KEY}, 
                                    json={"model": "gemini-3.5-flash-lite", "input": prompt})
                res.raise_for_status()
                advice = res.json().get("text", "Failed to generate text.")
                
                today = datetime.now()
                db.save_weekly_insight((today - timedelta(days=6)).isoformat(), today.isoformat(), week, advice)
                
                self.after(0, lambda: self.advice_area.delete("1.0", tk.END))
                self.after(0, lambda: self.advice_area.insert(tk.END, advice))
            except Exception as e:
                self.after(0, lambda: self.advice_area.insert(tk.END, f"\nError: {e}"))
            finally:
                self.after(0, lambda: self.btn_advice.config(state=tk.NORMAL))
                self.after(0, self.refresh_weekly_stats)
        threading.Thread(target=task, daemon=True).start()

    def periodic_session_touch(self):
        db.touch_current_session()
        self.after(10000, self.periodic_session_touch)

    def on_closing(self):
        db.end_session()
        if self.esp32 and self.esp32.is_open:
            self.esp32.close()
        if self.face_process and self.face_process.poll() is None:
            self.face_process.terminate()
        winsound.PlaySound(None, winsound.SND_PURGE)
        self.destroy()
        sys.exit(0)

if __name__ == "__main__":
    app = MoodMateDashboard()
    app.protocol("WM_DELETE_WINDOW", app.on_closing)
    # Give canvas time to pack before drawing chart
    app.after(500, app.refresh_weekly_stats)
    app.mainloop()
    