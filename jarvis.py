"""
JARVIS v2 - asistente de voz para Windows (100% gratuito)
---------------------------------------------------------
Instalación (una vez):
    py -m pip install customtkinter SpeechRecognition sounddevice pyautogui pyttsx3 psutil "google-genai"

Variables de entorno opcionales (PowerShell, luego reinicia la terminal):
    # IA LOCAL (recomendado, gratis, sin internet ni cuotas): instala Ollama y descarga un modelo
    #   https://ollama.com/download   y luego en una terminal:   ollama pull gemma3:4b
    setx JARVIS_OLLAMA_MODEL "gemma3:4b"    # opcional: cualquier modelo que tengas en Ollama
    setx JARVIS_BACKEND "auto"              # auto (local y, si falla, Gemini) | ollama | gemini
    # Respaldo opcional en la nube (gratis, sin tarjeta):
    setx GEMINI_API_KEY "tu-api-key"        # https://aistudio.google.com/apikey
    setx JARVIS_CITY "Bilbao"               # ciudad por defecto para el tiempo
    setx JARVIS_VOICE "pablo"               # opcional: parte del nombre de la voz de Windows
    setx JARVIS_GMAIL "tucorreo@gmail.com"
    setx JARVIS_GMAIL_APP_PASSWORD "xxxx xxxx xxxx xxxx"

Ejecutar:
    py jarvis.py

Novedades frente a la v1:
  * Voz local (Windows SAPI vía pyttsx3): gratis, sin cuota, sin latencia de red.
  * Ojos animados con estados de ánimo (parpadeo, miran al ratón, se duermen, etc.).
  * Nuevas funciones: tiempo (Open-Meteo, sin clave), calculadora, estado del PC,
    temporizadores, pomodoro, capturas de pantalla, portapapeles, chistes, "pon cara de ...".
  * Más rápido: índice de apps en segundo plano, silencio de corte más corto y
    respuestas de Gemini leídas frase a frase mientras se generan.
"""
import os
import re
import ast
import math
import json
import time
import queue
import random
import difflib
import imaplib
import email
import threading
import webbrowser
import operator as op
import datetime as dt
import urllib.request
from email.header import decode_header
from array import array
from pathlib import Path
from urllib.parse import quote_plus

import customtkinter as ctk
import speech_recognition as sr
import sounddevice as sd

try:
    from google import genai
except Exception:
    genai = None

try:
    import pyautogui
except Exception:
    pyautogui = None

DATA_FILE = Path(__file__).with_name("jarvis_data.json")
GMAIL_USER = os.getenv("JARVIS_GMAIL", "")
GMAIL_PASS = os.getenv("JARVIS_GMAIL_APP_PASSWORD", "")
GEMINI_CHAT_MODEL = os.getenv("JARVIS_MODEL", "gemini-3.8-flash")
OLLAMA_URL = os.getenv("JARVIS_OLLAMA_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("JARVIS_OLLAMA_MODEL", "gemma3:4b")
BACKEND_PREF = os.getenv("JARVIS_BACKEND", "auto").lower()
DEFAULT_CITY = os.getenv("JARVIS_CITY", "Bilbao")
VOICE_HINT = os.getenv("JARVIS_VOICE", "").lower()
WAKE_RE = re.compile(r"\b[jy]ar[vb][ií]s\b")

NUMS = {"uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
        "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10}
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

SITES = {
    "youtube": "https://www.youtube.com", "gmail": "https://mail.google.com",
    "google": "https://www.google.com", "github": "https://github.com",
    "chatgpt": "https://chatgpt.com", "claude": "https://claude.ai",
    "instagram": "https://www.instagram.com", "twitter": "https://x.com",
    "netflix": "https://www.netflix.com", "moodle": "https://www.google.com/search?q=moodle+deusto",
}

WMO = {0: "cielo despejado", 1: "mayormente despejado", 2: "parcialmente nublado", 3: "nublado",
       45: "niebla", 48: "niebla", 51: "llovizna ligera", 53: "llovizna", 55: "llovizna intensa",
       61: "lluvia ligera", 63: "lluvia", 65: "lluvia fuerte", 71: "nieve ligera", 73: "nieve",
       75: "nieve fuerte", 80: "chubascos", 81: "chubascos", 82: "chubascos fuertes",
       95: "tormenta", 96: "tormenta con granizo", 99: "tormenta con granizo"}

CHISTES = [
    "¿Por qué los programadores confunden Halloween con Navidad? Porque 31 de octubre es igual a 25 de diciembre.",
    "Un SQL entra en un bar, se acerca a dos mesas y pregunta: ¿puedo unirme?",
    "¿Cuál es el colmo de un informático? Que su novia le diga que no tiene memoria y él le conteste: pues descárgate más.",
    "Había un programador tan optimista que empezó a contar desde cero.",
    "¿Qué le dice un bit a otro? Nos vemos en el bus.",
    "Mi contraseña es incorrecta. Eso es lo que me dice el ordenador cada mañana.",
]

# Etiquetas de emoción que Gemini antepone a sus respuestas -> estado de los ojos
MOOD_TAGS = {"neutral": "neutral", "feliz": "happy", "triste": "sad", "sorprendido": "surprised",
             "enfadado": "angry", "pensativo": "thinking", "sueño": "sleepy", "sueno": "sleepy"}


# ----------------------------------------------------------------------------
# Utilidades
# ----------------------------------------------------------------------------
def load_data():
    if DATA_FILE.exists():
        try:
            return json.loads(DATA_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"tasks": [], "reminders": []}


def save_data(data):
    DATA_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def build_app_index():
    roots = [
        Path(os.environ.get("USERPROFILE", "")) / "Desktop",
        Path(os.environ.get("PUBLIC", "C:/Users/Public")) / "Desktop",
        Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
        Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
    ]
    index = {}
    for root in roots:
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if p.suffix.lower() in (".lnk", ".url", ".exe"):
                name = p.stem.lower()
                if "uninstall" in name or "desinstal" in name:
                    continue
                index.setdefault(name, str(p))
    return index


def decode(s):
    out = ""
    for txt, enc in decode_header(s or ""):
        out += txt.decode(enc or "utf-8", errors="ignore") if isinstance(txt, bytes) else txt
    return out.strip()


SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
BASE = Path(__file__).parent


def gmail_service():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    token = BASE / "token.json"
    creds = None
    if token.exists():
        creds = Credentials.from_authorized_user_file(str(token), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception:
                creds = None
        if not creds or not creds.valid:
            found = sorted(BASE.glob("credentials*.json")) + sorted(BASE.glob("client_secret*.json"))
            if not found:
                return None
            cred_file = found[0]
            flow = InstalledAppFlow.from_client_secrets_file(str(cred_file), SCOPES)
            creds = flow.run_local_server(port=0)
        token.write_text(creds.to_json())
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def fetch_unread(limit=6):
    svc = gmail_service()
    if svc is None:
        return None
    res = svc.users().messages().list(userId="me", q="is:unread in:inbox", maxResults=limit).execute()
    total = svc.users().labels().get(userId="me", id="INBOX").execute().get("messagesUnread", 0)
    items = []
    for m in res.get("messages", []):
        msg = svc.users().messages().get(userId="me", id=m["id"], format="metadata",
                                         metadataHeaders=["From", "Subject"]).execute()
        h = {x["name"].lower(): x["value"] for x in msg["payload"]["headers"]}
        sender = re.sub(r"<.*?>", "", h.get("from", "")).strip().strip('"')
        items.append((sender, h.get("subject", "(sin asunto)")))
    return total, items

MOODLE_BASE = "https://alud.deusto.es"
MOODLE_TOKEN_FILE = BASE / "moodle_token.txt"
SITES["moodle"] = MOODLE_BASE


def moodle_token():
    t = os.getenv("JARVIS_MOODLE_TOKEN", "").strip()
    if not t and MOODLE_TOKEN_FILE.exists():
        t = MOODLE_TOKEN_FILE.read_text(encoding="utf-8").strip()
    return t


def moodle_call(fn, **params):
    token = moodle_token()
    if not token:
        return None
    body = urllib.parse.urlencode({"wstoken": token, "wsfunction": fn,
                                   "moodlewsrestformat": "json", **params}).encode()
    req = urllib.request.Request(MOODLE_BASE + "/webservice/rest/server.php", data=body,
                                 headers={"User-Agent": "Jarvis/2.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        res = json.load(r)
    if isinstance(res, dict) and res.get("exception"):
        raise RuntimeError(res.get("message") or res["exception"])
    return res


def fetch_moodle(days=14):
    now = int(time.time())
    res = moodle_call("core_calendar_get_action_events_by_timesort",
                      timesortfrom=now - 7 * 86400, timesortto=now + days * 86400, limitnum=50)
    if res is None:
        return None
    out = []
    for e in res.get("events", []):
        name = re.sub(r"<.*?>", "", e.get("name", "")).strip()
        course = (e.get("course") or {}).get("fullname", "")
        out.append((dt.datetime.fromtimestamp(e["timesort"]), name, course))
    return sorted(out)


def when_phrase(w):
    d = (w.date() - dt.date.today()).days
    day = "hoy" if d == 0 else "mañana" if d == 1 else f"el {DIAS[w.weekday()]} {w.day}"
    return f"{day} a las {w:%H:%M}" if (w.hour or w.minute) else day

def http_json(url, timeout=6):
    req = urllib.request.Request(url, headers={"User-Agent": "Jarvis/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


_OPS = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv,
        ast.Pow: op.pow, ast.Mod: op.mod, ast.FloorDiv: op.floordiv,
        ast.USub: op.neg, ast.UAdd: op.pos}


def safe_eval(expr):
    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 100:
                raise ValueError("exponente demasiado grande")
            return _OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        raise ValueError("expresión no válida")
    return ev(ast.parse(expr, mode="eval").body)


def split_mood(s):
    """Separa una etiqueta [emoción] inicial del resto del texto."""
    m = re.match(r"\s*\[([^\]]{1,20})\]\s*", s)
    if m:
        return MOOD_TAGS.get(m.group(1).lower().strip(), "neutral"), s[m.end():]
    return None, s


def guess_mood(text):
    t = text.lower()
    if re.search(r"error|problema|no encuentro|no puedo|no he podido|no tengo|aún no", t):
        return "sad"
    if re.search(r"hasta luego|adiós", t):
        return "sleepy"
    if re.search(r"gracias|encantado|claro|listo|hecho|chiste|abriendo|anotado|a tu servicio|hola", t):
        return "happy"
    return None


# ----------------------------------------------------------------------------
# Ojos animados
# ----------------------------------------------------------------------------
MOODS = {
    #                h     w    top   tilt  happy  rh    lx     ly      color
    "neutral":   dict(h=1.00, w=1.00, top=0.00, tilt=0.00, happy=0.00, rh=1.00, lx=None, ly=None, col=(31, 182, 255)),
    "listening": dict(h=1.18, w=1.05, top=0.00, tilt=0.00, happy=0.00, rh=1.00, lx=0.0, ly=0.0, col=(56, 224, 123)),
    "thinking":  dict(h=0.85, w=0.95, top=0.12, tilt=0.12, happy=0.00, rh=0.72, lx=-0.7, ly=-0.8, col=(255, 176, 32)),
    "speaking":  dict(h=1.00, w=1.00, top=0.00, tilt=0.00, happy=0.00, rh=1.00, lx=0.0, ly=0.0, col=(199, 125, 255)),
    "happy":     dict(h=0.85, w=1.05, top=0.00, tilt=0.00, happy=0.85, rh=1.00, lx=0.0, ly=0.0, col=(125, 255, 176)),
    "sad":       dict(h=0.85, w=0.95, top=0.10, tilt=-0.65, happy=0.00, rh=1.00, lx=0.0, ly=0.5, col=(91, 140, 255)),
    "angry":     dict(h=0.80, w=1.05, top=0.10, tilt=0.70, happy=0.00, rh=1.00, lx=0.0, ly=0.0, col=(255, 77, 77)),
    "surprised": dict(h=1.40, w=0.85, top=0.00, tilt=0.00, happy=0.00, rh=1.00, lx=0.0, ly=-0.2, col=(255, 242, 122)),
    "sleepy":    dict(h=0.45, w=1.00, top=0.35, tilt=-0.10, happy=0.00, rh=1.00, lx=0.0, ly=0.4, col=(74, 106, 138)),
}
MOOD_NAMES = {"feliz": "happy", "contento": "happy", "contenta": "happy", "alegre": "happy",
              "triste": "sad", "enfado": "angry", "enfadado": "angry", "enfadada": "angry", "enfadar": "angry",
              "sorpresa": "surprised", "sorprendido": "surprised", "sueño": "sleepy", "sueno": "sleepy",
              "dormido": "sleepy", "cansado": "sleepy", "pensativo": "thinking", "normal": "neutral",
              "neutral": "neutral", "atento": "listening"}


def rrect(cx, cy, w, h, r, n=5):
    r = max(1.0, min(r, w / 2, h / 2))
    pts = []
    corners = [(cx + w / 2 - r, cy - h / 2 + r, -90), (cx + w / 2 - r, cy + h / 2 - r, 0),
               (cx - w / 2 + r, cy + h / 2 - r, 90), (cx - w / 2 + r, cy - h / 2 + r, 180)]
    for ccx, ccy, start in corners:
        for i in range(n + 1):
            a = math.radians(start + 90 * i / n)
            pts.append((ccx + r * math.cos(a), ccy + r * math.sin(a)))
    return pts


class Eyes:
    KEYS = ("h", "w", "top", "tilt", "happy", "rh", "r", "g", "b")

    def __init__(self, canvas):
        self.c = canvas
        self.W, self.H = 600, 170
        self.cur = self._target("neutral")
        self.look = [0.0, 0.0]
        self.sac = [0.0, 0.0]
        self.next_sac = 0.0
        self.blink_start = None
        self.next_blink = time.time() + 2
        self.pol = [canvas.create_polygon(0, 0, 0, 0, 0, 0, fill="#1fb6ff", outline="") for _ in range(2)]
        self.inn = [canvas.create_polygon(0, 0, 0, 0, 0, 0, fill="#aee6ff", outline="") for _ in range(2)]
        canvas.bind("<Configure>", self._resize)

    def _resize(self, e):
        self.W, self.H = max(200, e.width), max(100, e.height)

    @staticmethod
    def _target(mood):
        m = MOODS[mood]
        r, g, b = m["col"]
        t = {k: m[k] for k in ("h", "w", "top", "tilt", "happy", "rh")}
        t.update(r=r, g=g, b=b)
        return t

    def update(self, mood, speaking, mouse, talk):
        now = time.time()
        m = MOODS[mood]
        tgt = self._target(mood)
        for k in self.KEYS:
            self.cur[k] += (tgt[k] - self.cur[k]) * 0.22
        c = self.cur

        # Hacia dónde mira
        if m["lx"] is not None:
            tl = (m["lx"], m["ly"])
        elif mouse:
            tl = mouse
        else:
            if now > self.next_sac:
                self.sac = [0.0, 0.0] if random.random() < 0.35 else [random.uniform(-0.8, 0.8), random.uniform(-0.4, 0.4)]
                self.next_sac = now + random.uniform(1.5, 4.5)
            tl = self.sac
        self.look[0] += (tl[0] - self.look[0]) * 0.14
        self.look[1] += (tl[1] - self.look[1]) * 0.14

        # Parpadeo
        sleepy = mood == "sleepy"
        dur = 0.35 if sleepy else 0.16
        blink = 0.0
        if self.blink_start is None:
            if now >= self.next_blink:
                self.blink_start = now
        else:
            p = (now - self.blink_start) / dur
            if p >= 1:
                self.blink_start = None
                self.next_blink = now + (random.uniform(4, 8) if sleepy else random.uniform(2.5, 6))
                if random.random() < 0.15:
                    self.next_blink = now + 0.25
            else:
                blink = 1 - abs(2 * p - 1)

        W, H = self.W, self.H
        ew0, eh0 = min(W * 0.2, 150), min(H * 0.6, 110)
        ew = ew0 * c["w"]
        gap = ew0 * 0.85
        pulse = (talk * 0.20 + 0.05 * math.sin(now * 16)) if speaking else 0.0
        col = "#%02x%02x%02x" % (int(c["r"]), int(c["g"]), int(c["b"]))
        lt = "#%02x%02x%02x" % tuple(int(v + (255 - v) * 0.45) for v in (c["r"], c["g"], c["b"]))

        for i, sx in enumerate((-1, 1)):
            s = 1 if sx == -1 else -1  # el lado interior del ojo izquierdo es +x
            eh = max(2.0, eh0 * c["h"] * (c["rh"] if sx == 1 else 1.0) * (1 + pulse) * (1 - 0.93 * blink))
            cx = W / 2 + sx * gap + self.look[0] * ew0 * 0.35
            cy = H / 2 + self.look[1] * eh0 * 0.25
            top, tilt, happy = c["top"], c["tilt"], c["happy"]
            flat, flat_in = [], []
            for x, y in rrect(cx, cy, ew, eh, min(ew, eh) * 0.32):
                u = (x - cx) / (ew / 2)
                inner = (u * s + 1) / 2
                t = cy - eh / 2 + eh * top + eh * (max(0, tilt) * inner + max(0, -tilt) * (1 - inner))
                b = cy + eh / 2 - eh * happy * 0.75 * (1 - u * u)
                if t > b:
                    t = b = (t + b) / 2
                y = min(max(y, t), b)
                flat += (x, y)
                flat_in += (cx + (x - cx) * 0.55, cy + (y - cy) * 0.55)
            self.c.coords(self.pol[i], *flat)
            self.c.coords(self.inn[i], *flat_in)
            self.c.itemconfig(self.pol[i], fill=col)
            self.c.itemconfig(self.inn[i], fill=lt)


# ----------------------------------------------------------------------------
# Aplicación
# ----------------------------------------------------------------------------
class Jarvis(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.title("J.A.R.V.I.S.")
        w, h = 1180, 820
        self.geometry(f"{w}x{h}+{(self.winfo_screenwidth() - w) // 2}+{(self.winfo_screenheight() - h) // 2}")
        self.configure(fg_color="#05080f")

        self.data = load_data()
        self.apps = {}
        self.ui_q = queue.Queue()
        self.tts_q = queue.Queue()
        self.pend_lock = threading.Lock()
        self.pending = 0
        self.speaking = threading.Event()
        self.streaming_active = threading.Event()
        self.mic_on = True
        self.running = True
        self.threshold = 450
        self.jstate = "idle"
        self.mood_override = None
        self.talk_pulse = 0.0
        self.last_activity = time.time()
        self.history = []
        self.timers = []
        self.geo = {}
        self.gemini_client = None
        self.gemini_lock = threading.Lock()
        self.backend = None
        self.backend_checked = 0.0
        self.pref = BACKEND_PREF

        key = os.getenv("GEMINI_API_KEY")
        if genai and key:
            try:
                self.gemini_client = genai.Client(api_key=key)
            except Exception as e:
                self.write("Sistema", f"No se pudo iniciar Gemini: {e}")

        self.build_ui()
        threading.Thread(target=self.index_apps, daemon=True).start()
        threading.Thread(target=self.resolve_backend, args=(True,), daemon=True).start()
        threading.Thread(target=self.tts_worker, daemon=True).start()
        threading.Thread(target=self.listen_loop, daemon=True).start()
        self.after(40, self.pump)
        self.after(10000, self.check_reminders)
        self.animate()
        self.refresh_tasks()
        self.protocol("WM_DELETE_WINDOW", self.quit_app)
        self.set_mood("surprised", 1.2)
        self.say("Sistemas en línea. Di Jarvis, seguido de tu orden.")

    def index_apps(self):
        self.apps = build_app_index()
        self.write("Sistema", f"{len(self.apps)} aplicaciones indexadas.")

    # ---------------------------------------------------------------- UI
    def build_ui(self):
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(self, fg_color="#0a1020", corner_radius=16)
        left.grid(row=0, column=0, sticky="nsew", padx=(16, 8), pady=16)
        left.grid_rowconfigure(2, weight=1)
        left.grid_columnconfigure(0, weight=1)

        self.eyes_canvas = ctk.CTkCanvas(left, height=170, bg="#070c18", highlightthickness=0)
        self.eyes_canvas.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 0))
        self.eyes = Eyes(self.eyes_canvas)
        self.eyes_canvas.bind("<Button-1>", self.poke_eyes)

        head = ctk.CTkFrame(left, fg_color="transparent")
        head.grid(row=1, column=0, sticky="ew", padx=16, pady=(8, 0))
        ctk.CTkLabel(head, text="J.A.R.V.I.S.", font=("Segoe UI", 22, "bold"), text_color="#7fd8ff").pack(side="left")
        self.status = ctk.CTkLabel(head, text="Escuchando…", font=("Segoe UI", 14), text_color="#6b8aa8")
        self.status.pack(side="left", padx=14)
        self.mic_btn = ctk.CTkButton(head, text="🎤 Micro: ON", width=130, command=self.toggle_mic)
        self.mic_btn.pack(side="right")

        self.log = ctk.CTkTextbox(left, font=("Segoe UI", 15), fg_color="#070c18", wrap="word")
        self.log.grid(row=2, column=0, sticky="nsew", padx=16, pady=12)
        self.log.tag_config("me", foreground="#9be7a1")
        self.log.tag_config("bot", foreground="#7fd8ff")
        self.log.tag_config("sys", foreground="#6b8aa8")
        self.log.configure(state="disabled")

        bar = ctk.CTkFrame(left, fg_color="transparent")
        bar.grid(row=3, column=0, sticky="ew", padx=16, pady=(0, 16))
        bar.grid_columnconfigure(0, weight=1)
        self.entry = ctk.CTkEntry(bar, placeholder_text="Escribe una orden y pulsa Enter…", height=40)
        self.entry.grid(row=0, column=0, sticky="ew")
        self.entry.bind("<Return>", lambda e: self.submit_text())
        ctk.CTkButton(bar, text="Enviar", width=90, height=40, command=self.submit_text).grid(row=0, column=1, padx=(8, 0))

        right = ctk.CTkFrame(self, fg_color="#0a1020", corner_radius=16)
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 16), pady=16)
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(right, text="Tareas", font=("Segoe UI", 20, "bold"), text_color="#7fd8ff").grid(row=0, column=0, pady=(16, 6))
        self.tasks_box = ctk.CTkTextbox(right, font=("Segoe UI", 14), fg_color="#070c18", wrap="word")
        self.tasks_box.grid(row=1, column=0, sticky="nsew", padx=12)
        self.tasks_box.configure(state="disabled")
        buttons = [("📧 Revisar correo", "revisa mi correo"), ("🗓️ Organizar mi día", "organiza mi día"),
                   ("🌤️ Tiempo", "qué tiempo hace"), ("💻 Estado del PC", "estado del sistema"),
                   ("🍅 Pomodoro", "inicia un pomodoro"), ("🕒 Hora y fecha", "qué hora es")]
        for i, (label, cmd) in enumerate(buttons):
            ctk.CTkButton(right, text=label, command=lambda c=cmd: self.run_cmd(c)).grid(
                row=2 + i, column=0, sticky="ew", padx=12, pady=(12 if i == 0 else 4, 16 if i == len(buttons) - 1 else 4))

    def ui(self, fn):
        self.ui_q.put(fn)

    def call_ui(self, fn, timeout=3):
        """Ejecuta fn en el hilo de Tk y devuelve su resultado (None si falla)."""
        box, ev = {}, threading.Event()

        def run():
            try:
                box["v"] = fn()
            except Exception:
                pass
            ev.set()
        self.ui(run)
        ev.wait(timeout)
        return box.get("v")

    def pump(self):
        try:
            while True:
                self.ui_q.get_nowait()()
        except queue.Empty:
            pass
        self.after(40, self.pump)

    def write(self, who, text):
        tag = {"Tú": "me", "Jarvis": "bot"}.get(who, "sys")

        def _w():
            self.log.configure(state="normal")
            self.log.insert("end", f"{who}: {text}\n\n", tag)
            self.log.see("end")
            self.log.configure(state="disabled")
        self.ui(_w)

    def stream_log(self, text, tag="bot"):
        def _a():
            self.log.configure(state="normal")
            self.log.insert("end", text, tag)
            self.log.see("end")
            self.log.configure(state="disabled")
        self.ui(_a)

    def idle_label(self):
        return "Escuchando…" if self.mic_on else "Micrófono en pausa"

    def set_state(self, state, label):
        self.jstate = state
        self.ui(lambda: self.status.configure(text=label))

    def busy(self):
        return self.pending > 0 or self.speaking.is_set() or self.streaming_active.is_set()

    # ------------------------------------------------------------ Ojos
    def set_mood(self, mood, secs=4.0):
        if mood in MOODS:
            self.mood_override = (mood, time.time() + secs)

    def current_mood(self):
        now = time.time()
        if self.mood_override and now < self.mood_override[1]:
            return self.mood_override[0]
        if self.jstate == "idle":
            return "sleepy" if now - self.last_activity > 90 else "neutral"
        return {"listening": "listening", "thinking": "thinking", "speaking": "speaking"}.get(self.jstate, "neutral")

    def poke_eyes(self, _e=None):
        self.last_activity = time.time()
        self.set_mood(random.choice(["surprised", "happy"]), 1.5)

    def mouse_look(self):
        try:
            px, py = self.winfo_pointerxy()
            wx, wy = self.winfo_rootx(), self.winfo_rooty()
            ww, wh = self.winfo_width(), self.winfo_height()
            if not (wx <= px <= wx + ww and wy <= py <= wy + wh):
                return None
            ex = self.eyes_canvas.winfo_rootx() + self.eyes.W / 2
            ey = self.eyes_canvas.winfo_rooty() + self.eyes.H / 2
            clamp = lambda v: max(-1.0, min(1.0, v))
            return clamp((px - ex) / (ww / 2)), clamp((py - ey) / (wh / 2))
        except Exception:
            return None

    def animate(self):
        self.talk_pulse *= 0.88
        try:
            self.eyes.update(self.current_mood(), self.jstate == "speaking", self.mouse_look(), self.talk_pulse)
        except Exception:
            pass
        self.after(33, self.animate)

    # ----------------------------------------------------------- Tareas
    def refresh_tasks(self):
        def _r():
            self.tasks_box.configure(state="normal")
            self.tasks_box.delete("1.0", "end")
            if not self.data["tasks"]:
                self.tasks_box.insert("end", "Sin tareas pendientes.")
            for i, t in enumerate(self.data["tasks"], 1):
                self.tasks_box.insert("end", f"{i}. {'✅' if t['done'] else '⬜'} {t['text']}\n")
            for r in self.data["reminders"]:
                self.tasks_box.insert("end", f"\n⏰ {r['when'][11:16]} · {r['text']}")
            self.tasks_box.configure(state="disabled")
        self.ui(_r)

    def toggle_mic(self):
        self.mic_on = not self.mic_on
        self.mic_btn.configure(text=f"🎤 Micro: {'ON' if self.mic_on else 'OFF'}")
        self.set_state("idle", self.idle_label())

    def submit_text(self):
        txt = self.entry.get().strip()
        self.entry.delete(0, "end")
        if txt:
            self.run_cmd(txt)

    def run_cmd(self, txt):
        self.write("Tú", txt)
        threading.Thread(target=self.handle, args=(txt,), daemon=True).start()

    # ------------------------------------------------------------- Voz
    def tts_worker(self):
        engine = None
        try:
            import pyttsx3
            engine = pyttsx3.init()
            voices = engine.getProperty("voices")

            def score(v):
                s = f"{v.name} {v.id}".lower()
                langs = str(getattr(v, "languages", "")).lower()
                sc = 0
                if VOICE_HINT and VOICE_HINT in s:
                    sc += 20
                if "es-es" in s or "spanish" in s or "español" in s or "es_es" in langs:
                    sc += 5
                elif "es-" in s or "es_" in langs:
                    sc += 2
                if any(n in s for n in ("pablo", "raul", "jorge", "enrique", "alvaro")):
                    sc += 3
                return sc
            best = max(voices, key=score)
            if score(best) > 0:
                engine.setProperty("voice", best.id)
            engine.setProperty("rate", 190)
            engine.setProperty("volume", 1.0)
            engine.connect("started-word", lambda name, location, length: setattr(self, "talk_pulse", 1.0))
        except Exception as e:
            engine = None
            self.write("Sistema", f"Voz desactivada ({e}). Instala pyttsx3: py -m pip install pyttsx3")

        while self.running:
            try:
                item = self.tts_q.get(timeout=0.5)
            except queue.Empty:
                continue
            if item is None:
                break
            text, done = item
            try:
                if engine:
                    self.speaking.set()
                    self.set_state("speaking", "Hablando…")
                    engine.say(text)
                    engine.runAndWait()
            except Exception as e:
                self.write("Sistema", f"Error de voz: {e}")
            finally:
                self.speaking.clear()
                with self.pend_lock:
                    self.pending -= 1
                if self.running and not self.busy():
                    self.set_state("idle", self.idle_label())
                if done:
                    done.set()

    def enqueue_tts(self, text, ev=None):
        text = re.sub(r"[*_#`]", "", text).strip()
        if not text:
            if ev:
                ev.set()
            return
        with self.pend_lock:
            self.pending += 1
        self.tts_q.put((text, ev))

    def say(self, text, wait=False):
        self.write("Jarvis", text)
        self.last_activity = time.time()
        mood = guess_mood(text)
        if mood:
            self.set_mood(mood, 4)
        ev = threading.Event() if wait else None
        self.enqueue_tts(text, ev)
        if ev:
            ev.wait(20)

    def listen_loop(self):
        rec = sr.Recognizer()
        RATE, BLOCK = 16000, 1600  # bloques de 100 ms

        try:
            stream = sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=BLOCK)
            stream.start()
        except Exception as e:
            self.write("Sistema", f"No pude abrir el micrófono: {e}")
            return

        def level(b):
            s = array("h", b)
            return math.sqrt(sum(x * x for x in s) / max(1, len(s)))

        def read():
            return bytes(stream.read(BLOCK)[0])

        def flush():
            stream.stop()
            stream.start()

        def record(max_wait, max_len):
            pre, frames, started, silence, t0 = [], [], False, 0, time.time()
            while self.running:
                data = read()
                lv = level(data)
                if not started:
                    if lv > self.threshold:
                        started, frames = True, pre[-3:] + [data]
                        self.set_state("listening", "Te estoy escuchando…")
                    else:
                        pre = (pre + [data])[-4:]
                        # Adapta el umbral al ruido ambiente
                        self.threshold = max(450, 0.97 * self.threshold + 0.03 * lv * 3)
                        if time.time() - t0 > max_wait:
                            return None
                else:
                    frames.append(data)
                    silence = silence + 1 if lv < self.threshold else 0
                    if silence >= 7 or len(frames) >= max_len * 10:
                        break
            return sr.AudioData(b"".join(frames), RATE, 2) if frames else None

        def transcribe(audio):
            try:
                return rec.recognize_google(audio, language="es-ES").lower()
            except sr.UnknownValueError:
                return ""
            except sr.RequestError:
                self.write("Sistema", "Sin conexión con el reconocimiento de voz.")
                time.sleep(3)
                return ""

        amb = sum(level(read()) for _ in range(10)) / 10
        self.threshold = max(450, amb * 3)

        while self.running:
            if not self.mic_on or self.busy():
                read()
                continue
            audio = record(3, 10)
            if audio is None:
                if not self.busy() and self.jstate == "listening":
                    self.set_state("idle", self.idle_label())
                continue
            text = transcribe(audio)
            m = WAKE_RE.search(text)
            if not m:
                self.set_state("idle", self.idle_label())
                continue
            self.last_activity = time.time()
            self.set_mood("surprised", 0.8)
            cmd = text[m.end():].strip(" ,.")
            if not cmd:  # "buenos días Jarvis": la orden está antes del nombre
                cmd = re.sub(r"^(oye|hey|ey|ok)\s+", "", text[:m.start()].strip(" ,.")).strip(" ,.")
            if not cmd:
                self.say("Dime.", wait=True)
                flush()
                self.set_state("listening", "Te escucho…")
                audio = record(6, 12)
                cmd = transcribe(audio) if audio else ""
                if not cmd:
                    self.set_state("idle", self.idle_label())
                    continue
            self.write("Tú", cmd)
            self.handle(cmd)
            flush()

    # ------------------------------------------------------- Comandos
    def handle(self, text):
        self.last_activity = time.time()
        self.set_state("thinking", "Pensando…")
        try:
            reply = self.process(text)
        except Exception as e:
            reply = f"Ha ocurrido un error: {e}"
        if reply:
            self.say(reply)
        elif not self.busy():
            self.set_state("idle", self.idle_label())

    def process(self, text):
        c = text.lower().strip(" .,¿?¡!")
        if not c:
            return None

        if re.search(r"\b(adiós|adios|apágate|apagate|hasta luego|cierra jarvis)\b", c):
            self.say("Hasta luego.", wait=True)
            self.ui(self.quit_app)
            return None

        # Saludos y charla rápida (sin gastar llamadas a la API)
        if re.fullmatch(r"(hola|buenas|hey|buenos días|buenas tardes|buenas noches)( jarvis)?", c):
            h = dt.datetime.now().hour
            return ("Buenos días." if h < 13 else "Buenas tardes." if h < 21 else "Buenas noches.") + " ¿En qué puedo ayudarte?"
        if re.search(r"\bgracias\b", c) and len(c) < 25:
            return "A tu servicio."
        if re.search(r"c[oó]mo est[aá]s", c):
            self.set_mood("happy", 4)
            return "Funcionando a pleno rendimiento. ¿Y tú?"

        # Cara / estado de ánimo
        m = re.search(r"\bcara\s+(?:de\s+)?(\w+)", c) or re.search(r"\best[aá]te\s+(\w+)", c)
        if m and m.group(1) in MOOD_NAMES:
            self.set_mood(MOOD_NAMES[m.group(1)], 8)
            return "Así mejor."

        # Motor de IA
        m = re.search(r"\b(?:usa|utiliza|cambia a|pasa a|ponte con)\s+(?:el\s+|la\s+)?(?:modelo\s+)?(local|ollama|gemini|nube)\b", c)
        if m:
            self.pref = "gemini" if m.group(1) in ("gemini", "nube") else "ollama"
            b = self.resolve_backend(True)
            return {"ollama": "Ahora pienso con el modelo local.",
                    "gemini": "Ahora uso Gemini en la nube."}.get(b, "No puedo usar ese motor ahora mismo.")
        if re.search(r"qu[eé] (modelo|ia|inteligencia)", c) and re.search(r"usas|tienes|eres", c):
            b = self.resolve_backend()
            return (f"Uso el modelo local {OLLAMA_MODEL}." if b == "ollama"
                    else "Uso Gemini en la nube." if b == "gemini" else "Ahora mismo no tengo motor de IA.")

        # Temporizadores y pomodoro
        if re.search(r"cancela.*(temporizador|pomodoro|alarma|cuenta)", c):
            self.ui(lambda: ([self.after_cancel(t) for t in self.timers], self.timers.clear()))
            return "Temporizadores cancelados."
        if "pomodoro" in c:
            self.start_timer(25 * 60, "Pomodoro terminado. Descansa cinco minutos.")
            self.start_timer(30 * 60, "Descanso terminado. ¿Empezamos otra ronda?")
            return "Pomodoro iniciado: veinticinco minutos de concentración. Te aviso al terminar."
        m = re.search(r"(?:temporizador|cuenta atr[aá]s|alarma).*?(\d+)\s*(segundo|minuto|hora)", c)
        if m:
            n, unit = int(m.group(1)), m.group(2)
            secs = n * {"segundo": 1, "minuto": 60, "hora": 3600}[unit]
            self.start_timer(secs, "El temporizador ha terminado.")
            return f"Temporizador de {n} {unit}{'s' if n != 1 else ''} en marcha."

        m = re.match(r"(?:abre|abrir|ábreme|abreme|ejecuta|lanza|inicia)\s+(?:la\s+|el\s+|los\s+|las\s+|mi\s+)?(.+)", c)
        if m:
            return self.open_app(m.group(1))

        m = re.match(r"(?:pon|ponme|reproduce)\s+(?!el tiempo|la alarma)(?:en spotify\s+)?(.+)", c)
        if m:
            os.startfile("spotify:search:" + quote_plus(m.group(1)))
            return f"Buscando {m.group(1)} en Spotify."

        m = re.match(r"(?:busca|buscar|búscame|buscame|investiga)\s+(.+)", c)
        if m:
            return self.search(m.group(1))

        m = re.search(r"recu[eé]rdame\s+en\s+(\d+)\s+minutos?\s+(?:que\s+)?(.+)", c)
        if m:
            return self.add_reminder(dt.datetime.now() + dt.timedelta(minutes=int(m.group(1))), m.group(2))
        m = re.search(r"recu[eé]rdame\s+a\s+las\s+(\d{1,2})(?::(\d{2}))?\s+(?:que\s+)?(.+)", c)
        if m:
            when = dt.datetime.now().replace(hour=int(m.group(1)) % 24, minute=int(m.group(2) or 0), second=0, microsecond=0)
            if when < dt.datetime.now():
                when += dt.timedelta(days=1)
            return self.add_reminder(when, m.group(3))

        m = re.match(r"(?:completa|termina|marca|borra|elimina|quita)\s+(?:como hecha\s+)?(?:la\s+)?tarea\s+(\w+)", c)
        if m:
            n = int(m.group(1)) if m.group(1).isdigit() else NUMS.get(m.group(1))
            if n and 1 <= n <= len(self.data["tasks"]):
                task = self.data["tasks"][n - 1]
                if re.match(r"(borra|elimina|quita)", c):
                    self.data["tasks"].pop(n - 1)
                    msg = f"Tarea eliminada: {task['text']}."
                else:
                    task["done"] = True
                    msg = f"Tarea completada: {task['text']}."
                save_data(self.data)
                self.refresh_tasks()
                return msg
            return "No encuentro esa tarea."

        m = re.match(r"(?:añade|añadir|anota|apunta|agrega|crea)\s+(?:una\s+)?(?:nueva\s+)?(?:tarea\s+)?(?:de\s+|para\s+|que\s+)?(.+)", c)
        if m:
            self.data["tasks"].append({"text": m.group(1), "done": False})
            save_data(self.data)
            self.refresh_tasks()
            return f"Anotado: {m.group(1)}."

        if re.search(r"(mis tareas|qué tengo pendiente|que tengo pendiente|lista de tareas|pendientes)", c):
            return self.list_tasks()

        if re.search(r"\b(moodle|entregas|campus virtual|deberes)\b|qu[eé] tengo que entregar", c):
            return self.read_moodle()

        if re.search(r"\b(correo|correos|email|emails|mail|gmail)\b", c):
            return self.read_mail()

        if re.search(r"(organiza|planifica|resumen|plan).*(día|dia|hoy)|mi agenda|mi día|mi dia", c):
            return self.plan_day()

        if re.search(r"qué hora es|que hora es|qué día es|que dia es|la fecha", c):
            n = dt.datetime.now()
            return f"Son las {n:%H:%M} del {DIAS[n.weekday()]} {n:%d/%m/%Y}."

        # Funciones nuevas
        if re.search(r"(qué tiempo|que tiempo|el tiempo|clima|va a llover|llover|lluvia|pron[oó]stico)", c):
            cm = re.search(r"\ben\s+([a-záéíóúñü ]+)$", c)
            return self.weather(cm.group(1) if cm else None)

        m = re.match(r"(?:cu[aá]nto\s+(?:es|son)|calcula|calcúlame|calculame)\s+(.+)", c)
        if m:
            return self.calc(m.group(1))

        if re.search(r"(estado del sistema|c[oó]mo va el (pc|ordenador)|bater[ií]a|uso de (cpu|memoria|ram)|rendimiento)", c):
            return self.system_status()

        if re.search(r"(captura|pantallazo|screenshot)", c):
            return self.screenshot()

        if re.search(r"chiste|hazme re[ií]r", c):
            self.set_mood("happy", 6)
            return random.choice(CHISTES)

        if re.search(r"portapapeles|lo que (he|acabo de) copiado", c):
            return self.clipboard(text)

        if re.search(r"(sube|subir|aumenta).*volumen", c) and pyautogui:
            pyautogui.press("volumeup", presses=5)
            return "Volumen subido."
        if re.search(r"(baja|bajar|reduce).*volumen", c) and pyautogui:
            pyautogui.press("volumedown", presses=5)
            return "Volumen bajado."
        if re.search(r"(silencia|mutea|quita el sonido)", c) and pyautogui:
            pyautogui.press("volumemute")
            return "Silenciado."

        return self.ask_ai(text, stream=True)

    # ----------------------------------------------------- Acciones
    def open_app(self, name):
        name = name.strip().lower()
        key = None
        if name in self.apps:
            key = name
        else:
            subs = [k for k in self.apps if name in k]
            if subs:
                key = min(subs, key=len)
            else:
                close = difflib.get_close_matches(name, list(self.apps), n=1, cutoff=0.6)
                key = close[0] if close else None
        if key:
            os.startfile(self.apps[key])
            return f"Abriendo {key}."
        for s, url in SITES.items():
            if s in name:
                webbrowser.open(url)
                return f"Abriendo {s} en el navegador."
        return f"No encuentro ninguna aplicación llamada {name}."

    def search(self, q):
        if " en youtube" in q:
            q = q.replace(" en youtube", "")
            webbrowser.open("https://www.youtube.com/results?search_query=" + quote_plus(q))
            return f"Buscando {q} en YouTube."
        q = re.sub(r" en (google|internet)", "", q)
        webbrowser.open("https://www.google.com/search?q=" + quote_plus(q))
        return f"Buscando {q} en Google."

    def add_reminder(self, when, text):
        self.data["reminders"].append({"when": when.isoformat(timespec="seconds"), "text": text})
        save_data(self.data)
        self.refresh_tasks()
        return f"Recordatorio a las {when:%H:%M}: {text}."

    def check_reminders(self):
        now = dt.datetime.now()
        due = [r for r in self.data["reminders"] if dt.datetime.fromisoformat(r["when"]) <= now]
        if due:
            self.data["reminders"] = [r for r in self.data["reminders"] if r not in due]
            save_data(self.data)
            self.refresh_tasks()
            for r in due:
                self.set_mood("surprised", 3)
                self.say(f"Recordatorio: {r['text']}")
        self.after(10000, self.check_reminders)

    def start_timer(self, secs, msg):
        def fire():
            self.set_mood("surprised", 3)
            self.say(msg)
        self.ui(lambda: self.timers.append(self.after(int(secs * 1000), fire)))

    def list_tasks(self):
        pend = [(i, t) for i, t in enumerate(self.data["tasks"], 1) if not t["done"]]
        if not pend:
            return "No tienes tareas pendientes."
        return "Tienes pendiente: " + "; ".join(f"{i}, {t['text']}" for i, t in pend) + "."

    def read_mail(self):
        res = fetch_unread()
        if res is None:
            return "Aún no he configurado tu correo. Define JARVIS_GMAIL y JARVIS_GMAIL_APP_PASSWORD."
        total, items = res
        if total == 0:
            return "No tienes correos sin leer."
        return f"Tienes {total} correos sin leer. Los más recientes: " + ". ".join(f"{s}: {a}" for s, a in items) + "."

    def read_moodle(self):
        try:
            ev = fetch_moodle()
        except Exception as e:
            return f"No he podido leer Moodle: {e}"
        if ev is None:
            return "Aún no he conectado Moodle. Falta el archivo moodle_token.txt junto al programa."
        if not ev:
            return "No tienes entregas pendientes en Moodle para los próximos catorce días."
        now = dt.datetime.now()
        self.write("Moodle", "\n".join(
            f"{w:%d/%m %H:%M} · {s} ({c})" + (" · VENCIDA" if w < now else "") for w, s, c in ev))
        lines = [f"{s}, {'vencida ' if w < now else ''}{when_phrase(w)}" for w, s, c in ev[:6]]
        extra = f" Y {len(ev) - 6} más, que tienes en pantalla." if len(ev) > 6 else ""
        return f"Tienes {len(ev)} entregas o eventos en Moodle. " + ". ".join(lines) + "." + extra

    def plan_day(self):
        now = dt.datetime.now()
        ctx = [f"Ahora: {DIAS[now.weekday()]} {now:%d/%m/%Y %H:%M}", "Tareas: " + self.list_tasks()]
        ctx.append("Recordatorios: " + ("; ".join(f"{r['when'][11:16]} {r['text']}" for r in self.data["reminders"]) or "ninguno"))
        try:
            res = fetch_unread()
            if res:
                ctx.append("Correos sin leer: " + "; ".join(f"{s}: {a}" for s, a in res[1]))
        except Exception:
            pass
        try:
            mo = fetch_moodle()
            if mo:
                ctx.append("Entregas en Moodle: " + "; ".join(f"{s} {when_phrase(w)}" for w, s, c in mo[:6]))
        except Exception:
            pass
        return self.ask_ai("Organízame el día con esta información, de forma breve y priorizada:\n" + "\n".join(ctx),
                               remember=False, stream=True)

    def weather(self, city=None):
        city = (city or DEFAULT_CITY).strip()
        try:
            g = self.geo.get(city)
            if not g:
                res = http_json("https://geocoding-api.open-meteo.com/v1/search?name="
                                f"{quote_plus(city)}&count=1&language=es").get("results")
                if not res:
                    return f"No encuentro la ciudad {city}."
                g = (res[0]["latitude"], res[0]["longitude"], res[0]["name"])
                self.geo[city] = g
            lat, lon, name = g
            w = http_json(f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                          "&current=temperature_2m,apparent_temperature,weather_code"
                          "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max"
                          "&timezone=auto&forecast_days=1")
            cur, d = w["current"], w["daily"]
            desc = WMO.get(cur["weather_code"], "tiempo variable")
            txt = (f"En {name} hay {desc}, {cur['temperature_2m']:.0f} grados con sensación de "
                   f"{cur['apparent_temperature']:.0f}. Hoy, máxima de {d['temperature_2m_max'][0]:.0f} "
                   f"y mínima de {d['temperature_2m_min'][0]:.0f}.")
            p = d.get("precipitation_probability_max", [None])[0]
            if p is not None:
                txt += f" Probabilidad de lluvia: {p} por ciento."
                self.set_mood("sad" if p >= 60 else "happy", 5)
            return txt
        except Exception:
            return "No he podido consultar el tiempo ahora mismo. Comprueba la conexión."

    def calc(self, s):
        s = s.lower().replace(",", ".")
        for a, b in [("elevado a", "**"), ("dividido entre", "/"), ("dividido por", "/"),
                     ("multiplicado por", "*"), ("al cuadrado", "**2"), (" más ", "+"), (" mas ", "+"),
                     (" menos ", "-"), (" por ", "*"), (" entre ", "/"), (" x ", "*")]:
            s = s.replace(a, b)
        s = re.sub(r"[^0-9+\-*/().% ]", "", s).strip()
        try:
            r = safe_eval(s)
        except Exception:
            return "No he entendido la operación."
        out = str(int(r)) if float(r).is_integer() else f"{r:.4f}".rstrip("0").replace(".", ",")
        return f"El resultado es {out}."

    def system_status(self):
        try:
            import psutil
        except Exception:
            return "Para informarte del sistema necesito psutil: py -m pip install psutil."
        txt = (f"El procesador está al {psutil.cpu_percent(interval=0.4):.0f} por ciento "
               f"y la memoria al {psutil.virtual_memory().percent:.0f} por ciento.")
        b = psutil.sensors_battery()
        if b:
            txt += f" Batería al {b.percent:.0f} por ciento{', cargando' if b.power_plugged else ''}."
        return txt

    def screenshot(self):
        if not pyautogui:
            return "No tengo pyautogui para hacer capturas."
        folder = Path(os.environ.get("USERPROFILE", ".")) / "Pictures"
        folder.mkdir(exist_ok=True)
        f = folder / f"Jarvis_{dt.datetime.now():%Y%m%d_%H%M%S}.png"
        pyautogui.screenshot(str(f))
        return f"Captura guardada en tu carpeta Imágenes: {f.name}."

    def clipboard(self, text):
        clip = self.call_ui(self.clipboard_get)
        if not clip or not clip.strip():
            return "El portapapeles está vacío."
        if re.search(r"resum|explica|traduc|corrige|mejora", text.lower()):
            return self.ask_ai(f"{text}:\n\n{clip[:4000]}", remember=False, stream=True)
        clip = clip.strip().replace("\n", " ")
        return "Has copiado: " + (clip[:300] + ("…" if len(clip) > 300 else ""))

    # ------------------------------------------------------------ IA
    def resolve_backend(self, announce=False):
        """Elige el motor de IA: Ollama (local) si responde; si no, Gemini (si hay clave)."""
        now = time.time()
        if not announce and now - self.backend_checked < 30:
            return self.backend
        self.backend_checked = now
        reason, local_ok = "", False
        if self.pref in ("auto", "ollama"):
            try:
                tags = http_json(OLLAMA_URL + "/api/tags", timeout=1.5)
                names = [m.get("name", "") for m in tags.get("models", [])]
                want = OLLAMA_MODEL
                local_ok = any(n == want or (":" not in want and n.split(":")[0] == want) for n in names)
                if not local_ok:
                    reason = f"Ollama está en marcha pero falta el modelo: ejecuta  ollama pull {want}"
            except Exception:
                reason = "No detecto Ollama (descárgalo en https://ollama.com/download)"
        if local_ok:
            new = "ollama"
        elif self.pref != "ollama" and self.gemini_client:
            new = "gemini"
        else:
            new = None
        if announce or new != self.backend:
            if new == "ollama":
                msg = f"IA local activa: {OLLAMA_MODEL} (Ollama, sin internet ni cuotas)."
            elif new == "gemini":
                msg = "IA en la nube: Gemini." + (f" {reason}." if reason else "")
            else:
                msg = reason or "Sin motor de IA: instala Ollama o define GEMINI_API_KEY."
            self.write("Sistema", msg)
        self.backend = new
        return new

    def _pieces(self, backend, messages, system):
        """Genera la respuesta por trozos, con Ollama (local) o Gemini (nube)."""
        if backend == "ollama":
            body = json.dumps({
                "model": OLLAMA_MODEL,
                "messages": [{"role": "system", "content": system}] + messages,
                "stream": True,
                "keep_alive": "30m",  # mantiene el modelo en memoria: respuestas rápidas
                "options": {"temperature": 0.7, "num_predict": 600},
            }).encode("utf-8")
            req = urllib.request.Request(OLLAMA_URL + "/api/chat", data=body,
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                for line in r:
                    if not line.strip():
                        continue
                    d = json.loads(line)
                    if d.get("error"):
                        raise RuntimeError(d["error"])
                    piece = (d.get("message") or {}).get("content")
                    if piece:
                        yield piece
                    if d.get("done"):
                        break
        else:
            contents = [{"role": "model" if m["role"] == "assistant" else "user",
                         "parts": [{"text": m["content"]}]} for m in messages]
            config = {"system_instruction": system, "max_output_tokens": 600, "temperature": 0.7}
            for chunk in self.gemini_client.models.generate_content_stream(
                    model=GEMINI_CHAT_MODEL, contents=contents, config=config):
                piece = getattr(chunk, "text", None)
                if piece:
                    yield piece

    def ask_ai(self, text, remember=True, stream=False):
        backend = self.resolve_backend()
        if not backend:
            return ("No tengo ningún motor de IA. Instala Ollama y descarga un modelo, "
                    "o define GEMINI_API_KEY.")

        system = (
            "Eres JARVIS, un asistente personal de voz, elegante, preciso y resolutivo. "
            "Responde siempre en español de España. Sé claro, natural y breve, normalmente "
            "en un máximo de tres frases. No uses Markdown, tablas ni listas salvo que se pidan, "
            "porque tus respuestas se leen en voz alta. Si no sabes algo, dilo y no inventes datos. "
            "No afirmes haber ejecutado acciones de Windows que el programa no haya realizado. "
            "Empieza SIEMPRE tu respuesta con una etiqueta de emoción entre corchetes que refleje "
            "el tono: [neutral], [feliz], [triste], [sorprendido], [enfadado], [pensativo] o [sueño]."
        )
        messages = (list(self.history) if remember else []) + [{"role": "user", "content": text}]

        def remember_turn(out):
            if remember and out:
                self.history = (messages + [{"role": "assistant", "content": out}])[-12:]

        try:
            with self.gemini_lock:
                if not stream:
                    raw = "".join(self._pieces(backend, messages, system)).strip()
                    mood, out = split_mood(raw)
                    if mood:
                        self.set_mood(mood, 8)
                    out = out.strip()
                    if not out:
                        return "No he podido generar una respuesta esta vez. Inténtalo de nuevo."
                    remember_turn(out)
                    return out

                self.streaming_active.set()
                self.set_state("thinking", "Generando respuesta…")
                self.stream_log("Jarvis: ")
                full, pending, head, head_done = "", "", "", False

                for piece in self._pieces(backend, messages, system):
                    if not head_done:
                        head += piece
                        h = head.lstrip()
                        if h.startswith("[") and "]" not in h and len(h) < 24:
                            continue  # esperamos a tener la etiqueta completa
                        mood, piece = split_mood(head)
                        head_done = True
                        if mood:
                            self.set_mood(mood, 10)
                        if not piece:
                            continue
                    full += piece
                    pending += piece
                    self.stream_log(piece)

                    # Cada frase completa va a la voz en cuanto está lista.
                    while True:
                        mt = re.search(r"(?<=[.!?])\s+|\n+", pending)
                        if not mt:
                            break
                        phrase, pending = pending[:mt.start()].strip(), pending[mt.end():]
                        self.enqueue_tts(phrase)

                self.enqueue_tts(pending)
                self.stream_log("\n\n")
                out = full.strip()
                if not out:
                    return "No he podido generar una respuesta esta vez. Inténtalo de nuevo."
                remember_turn(out)
                return None  # ya está en cola de voz

        except Exception as e:
            self.write("Sistema", f"Error de IA ({backend}): {e}")
            self.set_mood("sad", 5)
            self.backend_checked = 0  # reevaluar el motor en la próxima petición
            if backend == "ollama":
                return "He perdido la conexión con el modelo local. Comprueba que Ollama sigue abierto."
            if re.search(r"429|quota|RESOURCE_EXHAUSTED|rate", str(e), re.I):
                return "He alcanzado el límite gratuito de Gemini. Espera un minuto o usa el modelo local."
            return "He tenido un problema al conectar con Gemini. Comprueba la conexión."
        finally:
            self.streaming_active.clear()

    def quit_app(self):
        self.running = False
        self.tts_q.put(None)
        self.destroy()


if __name__ == "__main__":
    Jarvis().mainloop()
