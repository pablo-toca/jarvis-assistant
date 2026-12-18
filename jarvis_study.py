"""
JARVIS STUDY - asistente de estudio (se apoya en jarvis_plus.py y en tu Jarvis original)
-----------------------------------------------------------------------------------------
Pon este archivo en la MISMA carpeta que jarvis_plus.py y tu Jarvis, y ejecuta:

    py -m pip install pypdf python-pptx python-docx
    py jarvis_study.py

Qué añade
  * Pomodoro 50/10 (3ª serie: descanso de 25) con barra en la ventana y recuadro flotante
    arriba a la derecha cuando estás en otra aplicación.
  * Registro de sesiones: "cuánto he estudiado hoy / esta semana / de señales".
  * "Modo estudio": cierra distracciones, abre las apps de la asignatura y arranca el pomodoro.
  * Tus apuntes (PDF, PowerPoint, Word, txt, md, ipynb): resúmenes, preguntas, abrir archivos.
  * Tests de 8 preguntas generados desde tus apuntes (si sacas 8, te resta tiempo del bloque),
    las falladas pasan a un repaso espaciado (1, 2, 4, 8, 16 días).

Novedades de esta versión
  * Exámenes: "el examen de señales es el 20 de diciembre", "mis exámenes", "cuántos días faltan para...".
  * "Plan de estudio" (hoy o la semana) repartiendo bloques según exámenes y entregas de Moodle.
  * Modo Feynman: "modo Feynman de [tema]", explicas con tus palabras y Jarvis te corrige.
  * Aviso si estás en YouTube/Instagram... durante un bloque, y pausa 20-20-20 para los ojos.
  * Repaso espaciado SM-2, "exporta mis tarjetas" (Anki) y "mis puntos débiles".
  * Tests con JSON garantizado (salida estructurada de Ollama) y sin tarjetas duplicadas.
  * Tus apuntes solo se usan con el modelo local (notes_local_only). Búsqueda semántica opcional
    ("semantic": true y  ollama pull nomic-embed-text).
  * Si cierras Jarvis a mitad de un bloque, el tiempo estudiado se guarda igualmente.

Todo se puede ajustar en study_config.json (se crea solo la primera vez).
Necesita study_logic.py en la misma carpeta. Pruebas:  py -m pytest -q
"""
import ctypes
import json
import math
import os
import random
import re
import threading
import time
import unicodedata
import urllib.request
import datetime as dt
import tkinter as tk
from collections import Counter, defaultdict
from pathlib import Path

import customtkinter as ctk

from jarvis_plus import JarvisPlus, J, _PASS
from study_logic import (DIAS, MESES, QUIZ_SCHEMA, VectorStore, cards_to_tsv, days_phrase, new_card, norm,  # noqa: F401
                         parse_date_es, parse_exam_add, parse_quiz, parse_stats_query, plan_days, rrf,
                         sm2_update, summarize_tests)

BASE = Path(__file__).parent
CFG_FILE = BASE / "study_config.json"
INDEX_FILE = BASE / "study_index.json"
EXTS = {".pdf", ".pptx", ".docx", ".txt", ".md", ".ipynb"}
PIP = {"pypdf": "pypdf", "pptx": "python-pptx", "docx": "python-docx"}
STUDY_SYS = ("Eres un tutor universitario de Ingeniería Biomédica. Responde en español de España, con claridad "
             "y rigor, basándote SOLO en el material que te doy; si no basta, dilo. Sin markdown, listas ni "
             "símbolos raros, porque se leerá en voz alta. Máximo 8 frases.")
FEYNMAN_SYS = ("Eres un tutor universitario exigente pero amable. El estudiante te explica un tema con sus palabras. "
               "Responde en español de España, sin markdown ni listas porque se leerá en voz alta, en un máximo de "
               "8 frases: primero lo que ha explicado bien, después lo que falta o está mal (corrígelo con rigor) y "
               "acaba con una nota de 0 a 10 y una sola pregunta para profundizar.")
STOP = set("""el la los las de del que y en un una por para con sobre segun mis mi tu su al se lo le me tema unidad
unit apuntes archivo archivos documento documentos dice dicen explicame resume resumeme busca hazme test pregunta
preguntame cual cuales como es son the and of to is in for what about""".split())


def default_folders():
    home, out = Path.home(), []
    for root in (home, home / "OneDrive"):
        for sub in ("Documents", "Desktop"):
            p = root / sub
            if p.exists() and str(p) not in out:
                out.append(str(p))
    return out


DEFAULT_CFG = {
    "study_min": 50, "rest_min": 10, "long_rest_min": 25, "long_rest_every": 3,
    "reward_score": 8, "reward_minutes": 5, "test_questions": 8, "max_files": 800,
    "folders": default_folders(),
    "distractions": ["discord", "steam", "roblox", "riotclient", "leagueclient", "epicgameslauncher",
                     "battle.net", "hearthstone"],
    "subject_apps": {"señales": ["matlab", "labchart"]},
    "notes_local_only": True,        # los apuntes solo se envían al modelo local, nunca a la nube
    "semantic": False,               # búsqueda semántica (requiere: ollama pull nomic-embed-text)
    "embed_model": "nomic-embed-text",
    "blocks_per_day": 4, "exam_warn_days": 14, "eye_break_min": 20,
    "distraction_titles": ["youtube", "instagram", "tiktok", "netflix", "twitch", "reddit", "twitter",
                           "facebook", "primevideo", "disney"],
    "distraction_alert_s": 90,
}


def load_cfg():
    cfg = dict(DEFAULT_CFG)
    if CFG_FILE.exists():
        try:
            cfg.update(json.loads(CFG_FILE.read_text(encoding="utf-8")))
        except Exception:
            pass
    else:
        try:
            CFG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
    return cfg


# ----------------------------------------------------------------------------
# Texto y búsqueda
# ----------------------------------------------------------------------------
def toks(s, digits=True, min_len=3):
    out = []
    for t in re.findall(r"[a-z0-9]+", norm(s)):
        if t.isdigit():
            if digits:
                out.append(str(int(t)))
        elif len(t) >= min_len and t not in STOP:
            out.append(t)
    return out


def fmt_min(m):
    m = int(round(m))
    h, mm = divmod(m, 60)
    if h and mm:
        return f"{h} hora{'s' if h != 1 else ''} y {mm} minutos"
    if h:
        return f"{h} hora{'s' if h != 1 else ''}"
    return f"{mm} minuto{'s' if mm != 1 else ''}"


def fmt_secs(sec):
    m, s = divmod(int(sec), 60)
    return f"{m} minutos" + (f" y {s} segundos" if s and m < 5 else "") if m else f"{s} segundos"


def chunk_text(text, size=1000):
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{2,}", "\n", text).strip()
    out, cur = [], ""
    for para in text.split("\n"):
        while len(para) > 2 * size:
            if cur:
                out.append(cur)
                cur = ""
            out.append(para[:size])
            para = para[size:]
        if cur and len(cur) + len(para) > size:
            out.append(cur)
            cur = ""
        cur += para + "\n"
    if cur.strip():
        out.append(cur)
    return [c.strip() for c in out if len(c.strip()) > 30]


def extract_chunks(p, missing):
    ext, out = p.suffix.lower(), []
    try:
        if ext == ".pdf":
            from pypdf import PdfReader
            for i, page in enumerate(PdfReader(str(p)).pages[:400], 1):
                for c in chunk_text(page.extract_text() or ""):
                    out.append((f"pág. {i}", c))
        elif ext == ".pptx":
            from pptx import Presentation
            for i, sl in enumerate(Presentation(str(p)).slides, 1):
                parts = [sh.text_frame.text for sh in sl.shapes if getattr(sh, "has_text_frame", False)]
                if sl.has_notes_slide:
                    parts.append(sl.notes_slide.notes_text_frame.text)
                for c in chunk_text("\n".join(parts)):
                    out.append((f"diap. {i}", c))
        elif ext == ".docx":
            from docx import Document
            for c in chunk_text("\n".join(par.text for par in Document(str(p)).paragraphs)):
                out.append(("", c))
        elif ext == ".ipynb":
            nb = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
            text = "\n".join("".join(cell.get("source", [])) for cell in nb.get("cells", []))
            for c in chunk_text(text):
                out.append(("", c))
        else:
            for c in chunk_text(p.read_text(encoding="utf-8", errors="ignore")):
                out.append(("", c))
    except ImportError as e:
        missing.add(PIP.get(e.name, e.name))
    except Exception:
        pass
    return out


# ----------------------------------------------------------------------------
# Ventana de test
# ----------------------------------------------------------------------------
class QuizWindow(tk.Toplevel):
    def __init__(self, master, title, questions, on_done):
        super().__init__(master)
        s = master.winfo_fpixels("1i") / 96
        px = lambda v: int(v * s)  # noqa: E731
        self.qs, self.on_done = questions, on_done
        self.i, self.results, self.answered = 0, [], False
        self.title(title)
        self.configure(bg="#05080f")
        self.geometry(f"{px(880)}x{px(660)}")
        wrap = px(800)
        self.head = tk.Label(self, bg="#05080f", fg="#6b8aa8", anchor="w", font=("Segoe UI", -px(15)))
        self.head.pack(fill="x", padx=px(28), pady=(px(20), px(4)))
        self.qlbl = tk.Label(self, bg="#05080f", fg="#e8f4ff", anchor="w", justify="left", wraplength=wrap,
                             font=("Segoe UI", -px(21), "bold"))
        self.qlbl.pack(fill="x", padx=px(28), pady=(px(4), px(14)))
        self.btns = []
        for i in range(4):
            b = tk.Button(self, anchor="w", justify="left", wraplength=wrap - px(40), relief="flat", bd=0,
                          bg="#12223d", fg="#e8f4ff", activebackground="#1b3560", activeforeground="#ffffff",
                          font=("Segoe UI", -px(17)), padx=px(14), pady=px(10), command=lambda i=i: self.pick(i))
            b.pack(fill="x", padx=px(28), pady=px(5))
            self.btns.append(b)
        self.fb = tk.Label(self, bg="#05080f", fg="#e8f4ff", anchor="w", justify="left", wraplength=wrap,
                           font=("Segoe UI", -px(16)))
        self.fb.pack(fill="x", padx=px(28), pady=px(10))
        self.nxt = tk.Button(self, text="Siguiente", relief="flat", bg="#1f6feb", fg="white", state="disabled",
                             font=("Segoe UI", -px(16), "bold"), padx=px(24), pady=px(8), command=self.advance)
        self.nxt.pack(pady=(0, px(18)))
        self.show()
        self.lift()
        self.focus_force()

    def show(self):
        q = self.qs[self.i]
        self.answered = False
        ok = sum(self.results)
        self.head.config(text=f"Pregunta {self.i + 1} de {len(self.qs)}   ·   Aciertos: {ok}")
        self.qlbl.config(text=q["q"])
        for b, o in zip(self.btns, q["options"]):
            b.config(text=o, bg="#12223d", state="normal")
        self.fb.config(text="")
        self.nxt.config(state="disabled", text="Siguiente" if self.i < len(self.qs) - 1 else "Ver resultado")

    def pick(self, i):
        if self.answered:
            return
        self.answered = True
        q = self.qs[self.i]
        good = i == q["answer"]
        self.results.append(good)
        self.btns[q["answer"]].config(bg="#1f7a45")
        if not good:
            self.btns[i].config(bg="#8a2b2b")
        self.fb.config(text=("✅ Correcto. " if good else "❌ Incorrecto. ") + q["explanation"],
                       fg="#9be7a1" if good else "#ff9b9b")
        self.nxt.config(state="normal")

    def advance(self):
        self.i += 1
        if self.i < len(self.qs):
            self.show()
            return
        ok, n = sum(self.results), len(self.results)
        for b in self.btns:
            b.pack_forget()
        self.head.config(text="Test terminado")
        self.qlbl.config(text=f"Resultado: {ok} de {n}")
        self.fb.config(text="Las preguntas falladas se guardan para el repaso espaciado.", fg="#7fd8ff")
        self.nxt.config(text="Cerrar", command=self.destroy)
        self.on_done(list(self.results))


# ----------------------------------------------------------------------------
# Asistente de estudio
# ----------------------------------------------------------------------------
class JarvisStudy(JarvisPlus):
    def __init__(self):
        self.cfg = load_cfg()
        self.sess = None
        self.bonus_min = 0.0
        self.llm_tokens = 600
        self.llm_format = None
        self.rewarded = set()
        self.dist_on, self.dist_since, self.dist_alert, self.dist_check = True, None, 0.0, 0.0
        self.eye_mark = None
        self.ck_t = time.time()
        self.chunk_keys, self.vs, self.sem_ready = [], None, False
        self.study_lock = threading.RLock()
        self.index_lock = threading.Lock()
        self.chunks, self.inv, self.dl, self.avgdl, self.by_file = [], {}, [], 1.0, {}
        self.files = []
        self.index_ready = False
        self.kw_cache = {}
        self.pill = None
        self.pill_visible = False
        self.last_subject = ""
        self.quiz_win = None
        super().__init__()

    def start_background(self):
        super().start_background()
        for k in ("sessions", "cards", "tests", "exams"):
            self.data.setdefault(k, [])
        rec = self.data.pop("active", None)  # sesión interrumpida (cierre brusco): se recupera lo estudiado
        if rec and float(rec.get("min", 0)) >= 1:
            self.data["sessions"].append({"subject": rec["subject"], "date": rec["date"], "min": rec["min"]})
            J.save_data(self.data)
            self.write("Sistema", f"Recuperados {fmt_min(rec['min'])} de {rec['subject']} de la sesión anterior.")
        self.build_study_bar()
        self.after(1000, self.study_tick)
        threading.Thread(target=self.index_study, daemon=True).start()

    # ------------------------------------------------------------------ barra
    def build_study_bar(self):
        bar = ctk.CTkFrame(self, fg_color="#0a1020", corner_radius=14)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 14))
        bar.grid_columnconfigure(1, weight=1)
        self.study_lbl = ctk.CTkLabel(bar, text="", font=("Segoe UI", 15, "bold"), text_color="#6b8aa8")
        self.study_lbl.grid(row=0, column=0, padx=16, pady=12, sticky="w")
        self.study_prog = ctk.CTkProgressBar(bar, height=10)
        self.study_prog.set(0)
        self.study_prog.grid(row=0, column=1, sticky="ew", padx=10)
        self.btn_main = ctk.CTkButton(bar, text="▶ Empezar", width=110, command=self.on_main_btn)
        self.btn_main.grid(row=0, column=2, padx=4)
        items = [("⏭ Saltar", self.study_skip), ("⏹ Terminar", self.study_end),
                 ("🧪 Test", lambda: self.test_async("")), ("🔁 Repaso", self.review_async),
                 ("🔇 Callar", self.stop_speaking)]
        for i, (txt, fn) in enumerate(items):
            ctk.CTkButton(bar, text=txt, width=96, fg_color="#12223d", hover_color="#1b3560",
                          command=lambda f=fn: self.btn_run(f)).grid(row=0, column=3 + i,
                                                                     padx=(4, 12 if i == len(items) - 1 else 4))

    def btn_run(self, fn):
        def go():
            try:
                r = fn()
            except Exception as e:
                r = f"Error: {e}"
            if r:
                self.say(r)
        threading.Thread(target=go, daemon=True).start()

    def on_main_btn(self):
        if not self.sess:
            self.btn_run(lambda: self.study_start(""))
        elif self.sess["paused"]:
            self.btn_run(self.study_resume)
        else:
            self.btn_run(self.study_pause)

    # ------------------------------------------------------------ cronómetro
    def remaining(self):
        s = self.sess
        return s["remaining"] if s["paused"] else max(0.0, s["phase_end"] - time.time())

    def begin_phase(self, phase):
        s, c = self.sess, self.cfg
        if phase == "study":
            mins = float(c["study_min"])
            if self.bonus_min:
                mins = max(10.0, mins - self.bonus_min)
                self.bonus_min = 0.0
        else:
            long_rest = s["series"] % int(c["long_rest_every"]) == 0
            mins = float(c["long_rest_min"] if long_rest else c["rest_min"])
        s.update(phase=phase, phase_len=mins * 60, phase_end=time.time() + mins * 60, paused=False, remaining=0.0)

    def log_study(self, seconds):
        s = self.sess
        self.data.pop("active", None)
        if not s or seconds < 60:
            return
        s["studied"] += seconds
        self.data["sessions"].append({"subject": s["subject"], "date": dt.date.today().isoformat(),
                                      "min": round(seconds / 60, 1)})
        J.save_data(self.data)

    def phase_finished(self):
        s = self.sess
        with self.study_lock:
            if s["phase"] == "study":
                self.log_study(s["phase_len"])
                self.begin_phase("rest")
                long_rest = s["series"] % int(self.cfg["long_rest_every"]) == 0
                msg = (f"Bloque {s['series']} completado. Descansa {int(s['phase_len'] // 60)} minutos"
                       f"{', es el descanso largo' if long_rest else ''}. Cuando quieras, pídeme un test de "
                       f"{s['subject']}.")
            else:
                s["series"] += 1
                self.begin_phase("study")
                msg = (f"Descanso terminado. Empieza la serie {s['series']} de {s['subject']}: "
                       f"{int(s['phase_len'] // 60)} minutos.")
        self.set_mood("surprised", 3)
        self.say(msg)

    def study_start(self, subject="", focus=False):
        with self.study_lock:
            subject = (subject or "").strip()
            if self.sess:
                if subject and subject != self.sess["subject"]:
                    self.sess["subject"] = self.last_subject = subject
                    return f"Cambio la asignatura a {subject}."
                return f"Ya estás en una sesión de {self.sess['subject']}."
            subject = subject or self.last_subject or "general"
            self.last_subject = subject
            self.sess = {"subject": subject, "series": 1, "studied": 0.0, "started": time.time()}
            self.begin_phase("study")
            mins = int(self.sess["phase_len"] // 60)
        extra = self.focus_mode(subject) if focus else ""
        self.set_mood("happy", 4)
        return f"Empezamos con {subject}: serie 1, {mins} minutos de concentración.{extra}"

    def focus_mode(self, subject):
        closed = []
        for name in self.cfg.get("distractions", []):
            try:
                if self.close_app(name).startswith("Cerrando"):
                    closed.append(name)
            except Exception:
                pass
        opened = []
        for key, apps in self.cfg.get("subject_apps", {}).items():
            if norm(key) in norm(subject) or norm(subject) in norm(key):
                for a in apps:
                    if not self.open_app(a).startswith("No encuentro"):
                        opened.append(a)
        out = ""
        if closed:
            out += f" He cerrado: {', '.join(closed)}."
        if opened:
            out += f" He abierto: {', '.join(opened)}."
        return out or " No había distracciones abiertas."

    def study_pause(self):
        with self.study_lock:
            s = self.sess
            if not s:
                return "No hay ninguna sesión de estudio en marcha."
            if s["paused"]:
                return "Ya está en pausa."
            s["remaining"], s["paused"] = max(0.0, s["phase_end"] - time.time()), True
        return "Sesión en pausa."

    def study_resume(self):
        with self.study_lock:
            s = self.sess
            if not s:
                return "No hay ninguna sesión de estudio en marcha."
            if not s["paused"]:
                return "La sesión ya está en marcha."
            s["phase_end"], s["paused"] = time.time() + s["remaining"], False
        return "Seguimos."

    def study_skip(self):
        with self.study_lock:
            s = self.sess
            if not s:
                return "No hay ninguna sesión de estudio en marcha."
            if s["phase"] == "study":
                self.log_study(s["phase_len"] - self.remaining())
                self.begin_phase("rest")
                return f"Pasamos al descanso de {int(s['phase_len'] // 60)} minutos."
            s["series"] += 1
            self.begin_phase("study")
            return f"Serie {s['series']} de {s['subject']}: {int(s['phase_len'] // 60)} minutos."

    def study_end(self):
        with self.study_lock:
            s = self.sess
            if not s:
                return "No hay ninguna sesión de estudio en marcha."
            if s["phase"] == "study":
                self.log_study(s["phase_len"] - self.remaining())
            total = s["studied"] / 60
            self.sess = None
        if total < 1:
            return "Sesión terminada. No llegaste a un minuto de estudio efectivo."
        return f"Sesión terminada. Has estudiado {fmt_min(total)} de {s['subject']}."

    def quit_app(self):
        try:  # no perder el bloque en curso al cerrar
            s = self.sess
            if s and s["phase"] == "study":
                self.log_study(s["phase_len"] - self.remaining())
                self.sess = None
        except Exception:
            pass
        super().quit_app()

    def checkpoint(self):
        """Cada minuto guarda el bloque en curso por si Jarvis se cierra de golpe."""
        now = time.time()
        if now - self.ck_t < 60:
            return
        self.ck_t = now
        s = self.sess
        try:
            if s and s["phase"] == "study" and not s["paused"]:
                el = (s["phase_len"] - self.remaining()) / 60
                if el >= 1:
                    self.data["active"] = {"subject": s["subject"], "date": dt.date.today().isoformat(),
                                           "min": round(el, 1)}
                    J.save_data(self.data)
            elif "active" in self.data:
                self.data.pop("active", None)
                J.save_data(self.data)
        except Exception:
            pass

    def study_status(self):
        s = self.sess
        if not s:
            return "No hay ninguna sesión de estudio en marcha."
        what = "bloque de estudio" if s["phase"] == "study" else "descanso"
        return (f"Estás en el {what} de la serie {s['series']} de {s['subject']}. "
                f"Quedan {fmt_secs(self.remaining())}{', en pausa' if s['paused'] else ''}.")

    def apply_bonus(self, minutes):
        with self.study_lock:
            s = self.sess
            if s and s["phase"] == "study":
                s["phase_len"] = max(60.0, s["phase_len"] - minutes * 60)
                if not s["paused"]:
                    s["phase_end"] -= minutes * 60
                else:
                    s["remaining"] = max(0.0, s["remaining"] - minutes * 60)
            else:
                self.bonus_min += minutes

    # ----------------------------------------------------------- refresco UI
    def study_tick(self):
        try:
            self.study_refresh()
            self.checkpoint()
        except Exception:
            pass
        if self.running:
            self.after(1000, self.study_tick)

    def study_refresh(self):
        s = self.sess
        try:
            away = self.state() == "iconic" or self.focus_displayof() is None
        except Exception:
            away = False
        if not s:
            self.study_lbl.configure(text="📚 Sin sesión · di «empieza a estudiar [asignatura]»", text_color="#6b8aa8")
            self.study_prog.set(0)
            self.btn_main.configure(text="▶ Empezar")
            self.pill_show(False, "", 0, "#7fd8ff")
            return
        with self.study_lock:
            if not s["paused"] and self.remaining() <= 0:
                self.phase_finished()
            rem, ln = self.remaining(), s["phase_len"]
        try:
            self.study_watch(s)
        except Exception:
            pass
        study = s["phase"] == "study"
        col = "#6b8aa8" if s["paused"] else "#7fd8ff" if study else "#ffb020"
        mm, ss = divmod(int(rem), 60)
        name = s["subject"].title()
        txt = (f"{'📖' if study else '☕'} {name} · {'Estudio' if study else 'Descanso'} · Serie {s['series']} · "
               f"{mm:02d}:{ss:02d}{'  (en pausa)' if s['paused'] else ''}")
        frac = max(0.0, min(1.0, 1 - rem / ln)) if ln else 0.0
        self.study_lbl.configure(text=txt, text_color=col)
        self.study_prog.configure(progress_color=col)
        self.study_prog.set(frac)
        self.btn_main.configure(text="▶ Reanudar" if s["paused"] else "⏸ Pausa")
        self.pill_show(away, f"●  {name}   {mm:02d}:{ss:02d}   S{s['series']}", frac, col)

    def active_title(self):
        try:
            u = ctypes.windll.user32
            h = u.GetForegroundWindow()
            buf = ctypes.create_unicode_buffer(u.GetWindowTextLengthW(h) + 1)
            u.GetWindowTextW(h, buf, len(buf))
            return norm(buf.value)
        except Exception:
            return ""

    def study_watch(self, s):
        now = time.time()
        if s["phase"] != "study" or s["paused"]:
            self.eye_mark = self.dist_since = None
            return
        period = float(self.cfg.get("eye_break_min", 20)) * 60  # regla 20-20-20
        if self.eye_mark is None:
            self.eye_mark = now
        elif period > 0 and now - self.eye_mark >= period:
            self.eye_mark = now
            self.say("Pausa para los ojos: mira algo lejano durante veinte segundos.")
        if not self.dist_on or now - self.dist_check < 3:
            return
        self.dist_check = now
        title = self.active_title()
        hit = next((k for k in self.cfg.get("distraction_titles", []) if k in title), None)
        on_topic = any(w in title for w in toks(s["subject"]))  # un vídeo de la asignatura no cuenta
        if hit and not on_topic:
            if self.dist_since is None:
                self.dist_since = now
            elif (now - self.dist_since >= float(self.cfg.get("distraction_alert_s", 90))
                  and now - self.dist_alert >= 600):
                self.dist_alert = self.dist_since = now
                self.set_mood("angry", 4)
                self.say(f"Llevas un rato en {hit}. Si es para estudiar, dime permite distracciones; "
                         "si no, vuelve al bloque.")
        else:
            self.dist_since = None

    def pill_show(self, show, text, frac, col):
        if not show:
            if self.pill_visible:
                self.pill.withdraw()
                self.pill_visible = False
            return
        if self.pill is None:
            sc = self.winfo_fpixels("1i") / 96
            W, H = int(340 * sc), int(64 * sc)
            top = tk.Toplevel(self)
            top.withdraw()
            top.overrideredirect(True)
            top.attributes("-topmost", True)
            top.attributes("-alpha", 0.93)
            top.configure(bg="#0a1020")
            top.geometry(f"{W}x{H}+{top.winfo_screenwidth() - W - int(24 * sc)}+{int(24 * sc)}")
            self.pill_lbl = tk.Label(top, bg="#0a1020", fg="#7fd8ff", anchor="w",
                                     font=("Segoe UI", -int(19 * sc), "bold"))
            self.pill_lbl.pack(fill="x", padx=int(14 * sc), pady=(int(9 * sc), int(3 * sc)))
            self.pill_cv = tk.Canvas(top, height=int(6 * sc), bg="#12223d", highlightthickness=0)
            self.pill_cv.pack(fill="x", padx=int(14 * sc), pady=(0, int(9 * sc)))
            self.pill_bar = self.pill_cv.create_rectangle(0, 0, 0, 0, fill="#7fd8ff", width=0)
            for w in (top, self.pill_lbl, self.pill_cv):
                w.bind("<Button-1>", lambda e: self.hud_restore())
            self.pill = top
        if not self.pill_visible:
            self.pill.deiconify()
            self.pill.lift()
            self.pill_visible = True
        self.pill_lbl.config(text=text, fg=col)
        self.pill_cv.coords(self.pill_bar, 0, 0, int(self.pill_cv.winfo_width() * frac), self.pill_cv.winfo_height())
        self.pill_cv.itemconfig(self.pill_bar, fill=col)

    # --------------------------------------------------------- estadísticas
    def streak(self):
        days = {s["date"] for s in self.data["sessions"]}
        d, n = dt.date.today(), 0
        if d.isoformat() not in days:
            d -= dt.timedelta(days=1)
        while d.isoformat() in days:
            n += 1
            d -= dt.timedelta(days=1)
        return n

    def minutes_between(self, start, subject=""):
        tot, by = 0.0, Counter()
        for s in self.data["sessions"]:
            if s["date"] >= start.isoformat() and (not subject or norm(subject) in norm(s["subject"])):
                tot += s["min"]
                by[s["subject"]] += s["min"]
        sess = self.sess
        if sess and sess["phase"] == "study" and (not subject or norm(subject) in norm(sess["subject"])):
            cur = (sess["phase_len"] - self.remaining()) / 60
            tot += cur
            by[sess["subject"]] += cur
        return tot, by

    def study_stats(self, c):
        today = dt.date.today()
        week, subject = parse_stats_query(c)
        start = today - dt.timedelta(days=today.weekday()) if week else today
        tot, by = self.minutes_between(start, subject)
        label = "esta semana" if week else "hoy"
        if tot < 1:
            return f"No has registrado estudio {label}{' de ' + subject if subject else ''}."
        msg = f"{label.capitalize()} has estudiado {fmt_min(tot)}{' de ' + subject if subject else ''}."
        if not subject and len(by) > 1:
            top = ", ".join(f"{k} {fmt_min(v)}" for k, v in by.most_common(4))
            msg += f" Por asignatura: {top}."
        n = self.streak()
        if n >= 2:
            msg += f" Llevas {n} días seguidos estudiando."
        return msg

    def morning_brief(self):
        text = super().morning_brief()
        extra = []
        y = dt.date.today() - dt.timedelta(days=1)
        mins = sum(s["min"] for s in self.data["sessions"] if s["date"] == y.isoformat())
        if mins >= 1:
            extra.append(f"Ayer estudiaste {fmt_min(mins)}.")
        due = self.due_cards()
        if due:
            extra.append(f"Tienes {len(due)} tarjetas de repaso para hoy.")
        for e in self.upcoming_exams(int(self.cfg.get("exam_warn_days", 14)))[:3]:
            extra.append(f"Examen de {e['subject']} {days_phrase(dt.date.fromisoformat(e['date']))}.")
        return text + (" " + " ".join(extra) if extra else "")

    # --------------------------------------------------------------- índice
    def scan_files(self):
        skip = {"node_modules", "site-packages", "__pycache__", "appdata", "venv", "env", "$recycle.bin"}
        found = []
        for folder in self.cfg["folders"]:
            for root, dirs, files in os.walk(folder):
                dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in skip]
                for f in files:
                    p = Path(root) / f
                    if p.suffix.lower() in EXTS and not f.startswith("~$"):
                        try:
                            st = p.stat()
                        except OSError:
                            continue
                        if st.st_size <= 120 * 1024 * 1024:
                            found.append((st.st_mtime, p))
        found.sort(key=lambda x: x[0], reverse=True)
        return [p for _, p in found[: int(self.cfg["max_files"])]]

    def index_study(self, force=False):
        with self.index_lock:
            try:
                files = self.scan_files()
                cache = {}
                if INDEX_FILE.exists() and not force:
                    try:
                        cache = json.loads(INDEX_FILE.read_text(encoding="utf-8"))
                    except Exception:
                        cache = {}
                missing, new, todo = set(), {}, 0
                self.write("Sistema", f"Apuntes: {len(files)} archivos en {', '.join(self.cfg['folders']) or 'ninguna carpeta'}.")
                for i, p in enumerate(files, 1):
                    st = p.stat()
                    ent = cache.get(str(p))
                    if ent and ent.get("mtime") == st.st_mtime and ent.get("size") == st.st_size:
                        new[str(p)] = ent
                        continue
                    todo += 1
                    new[str(p)] = {"mtime": st.st_mtime, "size": st.st_size, "chunks": extract_chunks(p, missing)}
                    if todo % 25 == 0:
                        self.write("Sistema", f"Indexando apuntes… {i}/{len(files)}")
                INDEX_FILE.write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
                self.build_bm25(new)
                self.files = files
                n = len(self.chunks)
                note = f" Para leer más formatos instala: py -m pip install {' '.join(sorted(missing))}" if missing else ""
                self.write("Sistema", f"Apuntes listos: {len(files)} archivos, {n} fragmentos.{note}")
            except Exception as e:
                self.write("Sistema", f"No pude indexar los apuntes: {e}")
            finally:
                self.index_ready = True

    def build_bm25(self, cache):
        chunks, keys, inv, dl, by_file = [], [], defaultdict(list), [], {}
        for path, ent in cache.items():
            for j, (loc, text) in enumerate(ent["chunks"]):
                idx = len(chunks)
                chunks.append((path, loc, text))
                keys.append(f"{path}|{ent.get('mtime')}|{j}")
                by_file.setdefault(path, []).append(idx)
                tk_ = toks(text, digits=False)
                dl.append(len(tk_))
                for t, tf in Counter(tk_).items():
                    inv[t].append((idx, tf))
        self.sem_ready = False  # los índices cambian: los vectores se realinean en segundo plano
        self.chunks, self.inv, self.dl, self.by_file, self.chunk_keys = chunks, inv, dl, by_file, keys
        self.avgdl = (sum(dl) / len(dl)) if dl else 1.0
        if self.cfg.get("semantic") and chunks:
            threading.Thread(target=self.semantic_worker, args=(keys, ["search_document: " + c[2] for c in chunks]),
                             daemon=True).start()

    def embed_texts(self, texts):
        body = json.dumps({"model": self.cfg["embed_model"], "input": [t[:1500] for t in texts]}).encode("utf-8")
        req = urllib.request.Request(J.OLLAMA_URL + "/api/embed", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)["embeddings"]

    def semantic_worker(self, keys, texts):
        try:
            tags = J.http_json(J.OLLAMA_URL + "/api/tags", timeout=2)
            model = self.cfg["embed_model"]
            if not any(m.get("name", "").split(":")[0] == model.split(":")[0] for m in tags.get("models", [])):
                self.write("Sistema", f"Búsqueda semántica desactivada: ejecuta  ollama pull {model}")
                return
            vs = VectorStore(BASE / "study_embed.bin", BASE / "study_embed_meta.json")
            vs.load()
            new = sum(1 for k in keys if k not in vs.index)
            if new:
                self.write("Sistema", f"Calculando vectores de {new} fragmentos en segundo plano (solo la primera vez).")
            ok = vs.sync(keys, texts, self.embed_texts,
                         progress=lambda d, t: self.write("Sistema", f"Vectores {d}/{t}") if d % 400 < 16 else None,
                         stop=lambda: (not self.running) or keys is not self.chunk_keys)
            if ok and keys is self.chunk_keys:
                self.vs, self.sem_ready = vs, True
                self.write("Sistema", "Búsqueda semántica lista.")
        except Exception as e:
            self.write("Sistema", f"Búsqueda semántica no disponible: {e}")

    def _bm25(self, query, k=10):
        q, n = set(toks(query, digits=False)), len(self.chunks)
        if not n or not q:
            return []
        k1, b, scores = 1.5, 0.75, defaultdict(float)
        for t in q:
            post = self.inv.get(t)
            if not post:
                continue
            idf = math.log(1 + (n - len(post) + 0.5) / (len(post) + 0.5))
            for idx, tf in post:
                scores[idx] += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * self.dl[idx] / self.avgdl))
        return sorted(scores, key=scores.get, reverse=True)[:k]

    def search(self, query, k=10, sem=None):
        """BM25 y, si está activa, búsqueda semántica fusionadas con RRF."""
        bm = self._bm25(query, k * 3 if (sem and self.sem_ready) else k)
        if sem and self.sem_ready and self.vs:
            try:
                sv = self.vs.search(self.embed_texts(["search_query: " + sem])[0], k * 3)
                if sv:
                    return rrf([bm, sv], top=k)
            except Exception:
                pass
        return bm[:k]

    def find_file(self, query, kw=""):
        qt, kt = set(toks(query)), set(toks(kw)) - set(toks(query))
        best, best_score = None, 0
        for p in self.files:
            name = set(toks(f"{p.stem} {p.parent.name}", min_len=2))
            score = 2 * len(qt & name) + len(kt & name)
            if score > best_score:
                best, best_score = p, score
        return best if best_score >= 2 else None

    def format_hits(self, idxs, limit):
        parts, used, total = [], [], 0
        for i in idxs:
            path, loc, text = self.chunks[i]
            block = f"[{Path(path).name}{', ' + loc if loc else ''}]\n{text}"
            if parts and total + len(block) > limit:
                break
            parts.append(block)
            used.append(Path(path).name)
            total += len(block)
        return "\n\n".join(parts), sorted(set(used))

    def file_material(self, path, limit):
        ids = self.by_file.get(str(path), [])
        if not ids:
            return "", []
        avg = sum(len(self.chunks[i][2]) for i in ids) / len(ids)
        k = max(1, int(limit // (avg + 40)))
        if len(ids) > k:
            ids = [ids[int(i * len(ids) / k)] for i in range(k)]
        return self.format_hits(ids, limit)

    def material_limit(self):
        return 5500 if self.resolve_backend() == "ollama" else 30000

    # ----------------------------------------------------------------- IA
    def _pieces(self, backend, messages, system):
        n, fmt = self.llm_tokens, self.llm_format
        system = self.with_memory(system)
        if backend == "ollama":
            payload = {
                "model": J.OLLAMA_MODEL,
                "messages": [{"role": "system", "content": system}] + messages,
                "stream": True, "keep_alive": "30m",
                "options": {"temperature": 0.7, "num_predict": n, "num_ctx": 8192},
            }
            if fmt:
                payload["format"] = fmt  # salida estructurada: JSON válido garantizado
            req = urllib.request.Request(J.OLLAMA_URL + "/api/chat", data=json.dumps(payload).encode("utf-8"),
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=300) as r:
                for line in r:
                    if self.cancel_gen.is_set():
                        return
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
            config = {"system_instruction": system, "max_output_tokens": n, "temperature": 0.7}
            if fmt:
                config["response_mime_type"] = "application/json"
            for chunk in self.gemini_client.models.generate_content_stream(
                    model=J.GEMINI_CHAT_MODEL, contents=contents, config=config):
                if self.cancel_gen.is_set():
                    return
                piece = getattr(chunk, "text", None)
                if piece:
                    yield piece

    def llm(self, prompt, system, tokens=700, fmt=None):
        backend = self.resolve_backend()
        if not backend:
            raise RuntimeError("No hay motor de IA (Ollama o Gemini).")
        with self.gemini_lock:
            self.llm_tokens, self.llm_format = tokens, fmt
            try:
                return "".join(self._pieces(backend, [{"role": "user", "content": prompt}], system)).strip()
            finally:
                self.llm_tokens, self.llm_format = 600, None

    def expand_query(self, q):
        key = norm(q)
        if key not in self.kw_cache:
            try:
                out = self.llm(f"Tema: {q}\nDevuelve 8 palabras clave para buscar este tema en apuntes universitarios "
                               "de Ingeniería Biomédica, mezclando español e inglés (términos técnicos en ambos "
                               "idiomas). Solo las palabras separadas por espacios, sin explicación.",
                               "Responde solo con palabras clave separadas por espacios.", tokens=250)
            except Exception:
                out = ""
            self.kw_cache[key] = re.sub(r"[^\w\s-]", " ", out)[:200]
        return self.kw_cache[key]

    def need_index(self):
        if not self.index_ready:
            return "Todavía estoy indexando tus apuntes. Prueba en un minuto."
        if not self.chunks:
            return ("No tengo apuntes indexados. Revisa las carpetas en study_config.json y que estén instaladas "
                    "pypdf, python-pptx y python-docx.")
        return None

    def ai_guard(self):
        """Privacidad: con notes_local_only los apuntes nunca salen hacia Gemini."""
        if self.cfg.get("notes_local_only", True) and self.resolve_backend() != "ollama":
            return ("Para proteger tus apuntes solo los uso con el modelo local. Arranca Ollama con tu modelo, o "
                    "pon notes_local_only a false en study_config.json si prefieres usar la nube.")
        return None

    def topic_material(self, topic, limit, k=14):
        kw = self.expand_query(topic)
        path = self.find_file(topic, kw)
        if path:
            return self.file_material(path, limit), path
        return self.format_hits(self.search(f"{topic} {kw}", k=k, sem=topic), limit), None

    def summarize(self, topic):
        err = self.need_index() or self.ai_guard()
        if err:
            return err
        (material, sources), path = self.topic_material(topic, self.material_limit(), k=16)
        if not material:
            return f"No encuentro nada sobre {topic} en tus apuntes."
        out = self.llm(f"Material de mis apuntes:\n{material}\n\nResume de forma clara y ordenada lo esencial de "
                       f"«{topic}».", STUDY_SYS, tokens=700)
        self.write("Fuentes", ", ".join(sources))
        return out or "No he podido generar el resumen."

    def ask_notes(self, question):
        err = self.need_index() or self.ai_guard()
        if err:
            return err
        kw = self.expand_query(question)
        material, sources = self.format_hits(self.search(f"{question} {kw}", k=10, sem=question),
                                             self.material_limit())
        if not material:
            return "No encuentro nada sobre eso en tus apuntes."
        out = self.llm(f"Fragmentos de mis apuntes:\n{material}\n\nPregunta: {question}\nResponde con lo que dicen "
                       "los apuntes e indica de qué archivo sale.", STUDY_SYS, tokens=600)
        self.write("Fuentes", ", ".join(sources))
        return out or "No he podido responder con tus apuntes."

    def open_file(self, query):
        err = self.need_index()
        if err:
            return err
        path = self.find_file(query) or self.find_file(query, self.expand_query(query))
        if not path:
            return f"No encuentro ningún archivo que encaje con {query}."
        os.startfile(str(path))
        return f"Abriendo {path.name}."

    # ---------------------------------------------------- tests y repaso
    def gen_questions(self, material, subject, n):
        prompt = (f"Material:\n{material}\n\nCrea EXACTAMENTE {n} preguntas tipo test de opción múltiple (4 opciones, "
                  f"una sola correcta) sobre «{subject}», usando SOLO el material y en el mismo idioma que el "
                  "material. Las opciones incorrectas deben ser plausibles. Devuelve ÚNICAMENTE un objeto JSON "
                  '{"questions": [{"q": "...", "options": ["...", "...", "...", "..."], "answer": 0, '
                  '"explanation": "..."}]} donde answer es el índice (0 a 3) de la opción correcta.')
        for _ in range(2):
            qs = parse_quiz(self.llm(prompt, "Eres un profesor que crea exámenes tipo test. Respondes solo JSON válido.",
                                     tokens=2600, fmt=QUIZ_SCHEMA))
            if len(qs) >= 4:
                return qs[:n]
        return []

    def test_async(self, topic):
        def go():
            self.say(self.make_test(topic))
        threading.Thread(target=go, daemon=True).start()
        return None

    def make_test(self, topic):
        err = self.need_index() or self.ai_guard()
        if err:
            return err
        subject = (topic or (self.sess or {}).get("subject") or self.last_subject).strip()
        if not subject:
            return "¿De qué quieres el test? Dime la asignatura o el tema."
        self.say(f"Preparo un test de {subject}. Dame un momento.")
        (material, _), _ = self.topic_material(subject, self.material_limit(), k=16)
        if not material:
            return f"No encuentro apuntes sobre {subject}."
        qs = self.gen_questions(material, subject, int(self.cfg["test_questions"]))
        if len(qs) < 4:
            return "No he conseguido generar un test fiable con ese material. Prueba con otro tema."
        self.ui(lambda: self.open_quiz(f"Test: {subject}", qs, lambda res: self.test_done(subject, qs, res, False)))
        return f"Test listo con {len(qs)} preguntas."

    def open_quiz(self, title, qs, cb):
        try:
            if self.quiz_win is not None and self.quiz_win.winfo_exists():
                self.quiz_win.destroy()
        except Exception:
            pass
        self.quiz_win = QuizWindow(self, title, qs, cb)

    def due_cards(self):
        today = dt.date.today().isoformat()
        return [c for c in self.data["cards"] if c["due"] <= today]

    def review_async(self):
        def go():
            self.say(self.start_review())
        threading.Thread(target=go, daemon=True).start()
        return None

    def start_review(self):
        due = self.due_cards()
        if not due:
            return "No tienes tarjetas pendientes de repaso. Haz un test y guardaré las que falles."
        random.shuffle(due)
        qs = due[: int(self.cfg["test_questions"])]
        self.ui(lambda: self.open_quiz("Repaso espaciado", qs, lambda res: self.test_done("repaso", qs, res, True)))
        return f"Repaso listo: {len(qs)} tarjetas."

    def give_reward(self, subject):
        """Un solo premio por bloque, y solo si el test es de la asignatura que estás estudiando."""
        s = self.sess
        if s:
            a, b = norm(s["subject"]), norm(subject)
            if a not in b and b not in a:
                return f" Ese test no es de {s['subject']}, así que no resta tiempo."
            key = (s["started"], s["series"])
        else:
            key = ("fuera", dt.date.today().isoformat())
        if key in self.rewarded:
            return " Ya recibiste el premio de este bloque."
        self.rewarded.add(key)
        mins = float(self.cfg["reward_minutes"])
        self.apply_bonus(mins)
        return f" Te resto {int(mins)} minutos del tiempo de estudio."

    def test_done(self, subject, qs, results, review):
        today = dt.date.today()
        score, total = sum(results), len(results)
        self.data["tests"].append({"subject": subject, "date": today.isoformat(), "score": score, "total": total,
                                   "review": review})
        saved = 0
        if review:
            retire = {q.get("id") for q, ok in zip(qs, results) if sm2_update(q, ok, today)}
            if retire:
                self.data["cards"] = [c for c in self.data["cards"] if c.get("id") not in retire]
        else:
            known = {norm(c["q"]) for c in self.data["cards"]}
            for q, ok in zip(qs, results):
                if not ok and norm(q["q"]) not in known:  # sin duplicados
                    self.data["cards"].append(new_card(q, subject, today))
                    known.add(norm(q["q"]))
                    saved += 1
        J.save_data(self.data)
        msg = f"Has sacado {score} de {total}."
        if score == total and total:
            self.set_mood("happy", 6)
        if not review and score >= int(self.cfg["reward_score"]):
            msg += self.give_reward(subject)
        if saved:
            msg += f" He guardado {saved} preguntas falladas para el repaso."
        self.say(msg)

    def export_cards(self):
        cards = self.data["cards"]
        if not cards:
            return "No tienes tarjetas guardadas todavía."
        folder = Path.home() / "Documents"
        try:
            folder.mkdir(exist_ok=True)
        except OSError:
            folder = BASE
        f = folder / f"Jarvis_tarjetas_anki_{dt.date.today():%Y%m%d}.txt"
        f.write_text(cards_to_tsv(cards), encoding="utf-8")
        return (f"He exportado {len(cards)} tarjetas a {f.parent.name}, archivo {f.name}. En Anki elige Importar, "
                "separador tabulador y activa HTML.")

    def weak_topics(self):
        res = summarize_tests(self.data["tests"])
        if not res:
            return "Aún no tengo tests registrados. Pídeme uno y empiezo a seguirte."
        ranked = sorted(res.items(), key=lambda kv: kv[1][0])
        txt = ", ".join(f"{k} {avg:.0f} por ciento en {n} test{'s' if n != 1 else ''}"
                        for k, (avg, n, _last) in ranked[:4])
        cards = Counter(c.get("subject", "") for c in self.data["cards"])
        msg = f"Resultados de los últimos dos meses, de peor a mejor: {txt}. Lo que más te conviene reforzar es {ranked[0][0]}."
        if cards:
            top, n = cards.most_common(1)[0]
            msg += f" Tienes {sum(cards.values())} tarjetas guardadas, sobre todo de {top}."
        return msg

    # ------------------------------------------------------------- exámenes
    def upcoming_exams(self, days=3650):
        today = dt.date.today()
        keep = [e for e in self.data["exams"] if dt.date.fromisoformat(e["date"]) >= today]
        if len(keep) != len(self.data["exams"]):  # los exámenes pasados se descartan solos
            self.data["exams"] = keep
            J.save_data(self.data)
        lim = today + dt.timedelta(days=days)
        return sorted((e for e in keep if dt.date.fromisoformat(e["date"]) <= lim), key=lambda e: e["date"])

    def exam_add(self, subject, d):
        for e in self.data["exams"]:
            if norm(e["subject"]) == norm(subject):
                e["date"] = d.isoformat()
                break
        else:
            self.data["exams"].append({"subject": subject, "date": d.isoformat()})
        J.save_data(self.data)
        self.set_mood("surprised", 2)
        return (f"Anotado: examen de {subject} el {DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]}, "
                f"{days_phrase(d)}.")

    def exam_subject(self, c):
        m = re.search(r"ex[aá]men(?:es)?\s+(?:de|del|sobre)\s+(.+?)\s*$", c)
        return m.group(1).strip() if m else ""

    def exam_remove(self, c):
        subj = self.exam_subject(c)
        before = len(self.data["exams"])
        if subj:
            self.data["exams"] = [e for e in self.data["exams"] if norm(subj) not in norm(e["subject"])]
        if len(self.data["exams"]) == before:
            return "No encuentro ese examen. Dime de qué asignatura es."
        J.save_data(self.data)
        return "Examen eliminado."

    def exam_status(self, c):
        ex = self.upcoming_exams()
        subj = self.exam_subject(c)
        if subj:
            ex = [e for e in ex if norm(subj) in norm(e["subject"])]
        if not ex:
            return "No tengo exámenes anotados" + (f" de {subj}." if subj else ". Dime, por ejemplo: el examen de señales es el 20 de diciembre.")
        today = dt.date.today()
        return " ".join(f"Examen de {e['subject']} {days_phrase(dt.date.fromisoformat(e['date']), today)}, "
                        f"el {dt.date.fromisoformat(e['date']).day} de {MESES[dt.date.fromisoformat(e['date']).month - 1]}."
                        for e in ex[:4])

    # ----------------------------------------------------------------- plan
    def plan_items(self):
        items = [{"label": e["subject"], "date": dt.date.fromisoformat(e["date"]), "kind": "exam"}
                 for e in self.upcoming_exams(60)]
        fm = getattr(J, "fetch_moodle", None)
        if fm:  # entregas de Moodle de las próximas dos semanas
            try:
                for ev in fm(days=14) or []:
                    items.append({"label": str(ev[1])[:60], "date": ev[0].date(), "kind": "task"})
            except Exception:
                pass
        return items

    def study_plan(self, week=False):
        today = dt.date.today()
        items = self.plan_items()
        plan = plan_days(items, today, int(self.cfg.get("blocks_per_day", 4)), 7 if week else 1)
        if not plan:
            return ("No veo exámenes ni entregas próximas para planificar. Dime, por ejemplo: el examen de "
                    "señales es el 20 de diciembre.")

        def txt(alloc):
            return ", ".join(f"{n} de {lab}" for lab, n in sorted(alloc.items(), key=lambda kv: -kv[1]))
        if not week:
            day, alloc = plan[0]
            head = "Para hoy" if day == today else f"Hoy no hay nada urgente. Para {days_phrase(day, today)}"
            out = f"{head} te propongo {sum(alloc.values())} bloques: {txt(alloc)}."
        else:
            parts = []
            for day, alloc in plan:
                name = "hoy" if day == today else "mañana" if day == today + dt.timedelta(days=1) else DIAS[day.weekday()]
                parts.append(f"{name.capitalize()}: {txt(alloc)}")
            out = "Plan de la semana. " + ". ".join(parts) + "."
        nxt = min((i for i in items if i["date"] >= today), key=lambda i: i["date"], default=None)
        if nxt:
            out += f" Lo más cercano: {nxt['label']}, {days_phrase(nxt['date'], today)}."
        return out + " Dime empieza a estudiar y la asignatura cuando quieras arrancar."

    # -------------------------------------------------------------- Feynman
    def feynman_start(self, topic):
        topic = (topic or "").strip() or (self.sess or {}).get("subject") or self.last_subject
        if not topic or topic == "general":
            return "¿De qué tema quieres que te escuche? Por ejemplo: modo Feynman de la transformada de Fourier."
        self.await_input = lambda text: self.feynman_eval(topic, text)
        self.await_expire = time.time() + 300
        self.set_mood("listening", 5)
        return (f"Te escucho. Explícame {topic} con tus palabras, como si yo no supiera nada. "
                "Puedes dictarlo o escribirlo; di cancela para dejarlo.")

    def feynman_eval(self, topic, explanation):
        material = ""
        if self.index_ready and self.chunks and not self.ai_guard():
            try:
                (material, _), _ = self.topic_material(topic, min(self.material_limit(), 4000), k=8)
            except Exception:
                material = ""
        prompt = (f"Tema: {topic}\nMaterial de referencia de sus apuntes (puede estar vacío):\n{material or '(ninguno)'}"
                  f"\n\nExplicación del estudiante:\n{explanation}\n\nEvalúa su explicación.")
        self.set_state("thinking", "Evaluando tu explicación…")
        out = self.llm(prompt, FEYNMAN_SYS, tokens=600)
        return out or "No he podido evaluar tu explicación. Inténtalo de nuevo."

    # ------------------------------------------------------------ comandos
    def process(self, text):
        c = text.lower().strip(" .,¿?¡!")
        r = self.pending_reply(c)  # respuesta a "¿Cierro X? Di sí o no."
        if r is not _PASS:
            return r
        if self.await_input:  # modo Feynman: la siguiente frase es la explicación
            cb, self.await_input = self.await_input, None
            if time.time() <= self.await_expire:
                if re.fullmatch(r"(cancela|d[eé]jalo|olv[ií]dalo|ya no|no importa)", c):
                    return "Vale, lo dejamos."
                return cb(text)
        r = self.study_commands(c)
        if r is not _PASS:
            return r
        return super().process(text)

    def study_commands(self, c):
        if not c or re.search(r"\b(adiós|adios|apágate|apagate|hasta luego|cierra jarvis)\b", c):
            return _PASS
        s = self.sess
        no_sess = "No hay ninguna sesión de estudio en marcha."
        neg = r"cancela|termina|acaba|finaliza|pausa|pausar|reanuda|salta|cu[aá]nto|queda|falta|det[eé]n|para el"

        # --- distracciones
        if re.search(r"(permite|permitir|desactiva|quita).*distracciones|no me avises de distracciones", c):
            self.dist_on = False
            return "De acuerdo, no te avisaré de distracciones."
        if re.search(r"(av[ií]same|activa|vuelve a activar).*distracciones", c):
            self.dist_on = True
            return "Te avisaré si te distraes durante un bloque."

        # --- Feynman
        m = (re.search(r"feynman(?:\s+(?:de|sobre))?\s*(.*)$", c)
             or re.match(r"(?:d[eé]jame|vamos|quiero|voy)\s+(?:a\s+|que\s+)?explic(?:ar)?te\s+(.+)", c)
             or re.match(r"te explico\s+(.+)", c))
        if m:
            return self.feynman_start(m.group(1))

        # --- exámenes, plan, tarjetas
        if not re.match(r"(cu[aá]ndo|cu[aá]nto|cu[aá]ntos|qu[eé])\b", c):
            ex = parse_exam_add(c)
            if ex:
                return self.exam_add(*ex)
        if re.search(r"(borra|elimina|quita|cancela).*ex[aá]men", c):
            return self.exam_remove(c)
        if re.search(r"mis ex[aá]menes|qu[eé] ex[aá]menes|pr[oó]ximo(?:s)? ex[aá]men|cu[aá]nd[oa] (?:es|son|tengo).*ex[aá]men|"
                     r"cu[aá]ntos d[ií]as (?:faltan|quedan|para).*ex[aá]men|cu[aá]nto (?:falta|queda) para.*ex[aá]men", c):
            return self.exam_status(c)
        if re.search(r"plan(?:ifica|[ií]came)?\b.*(estudio|semana)|qu[eé] (?:debo|tengo que|toca) estudiar|"
                     r"qu[eé] estudio (?:hoy|ahora)|organiza.*estudio", c):
            return self.study_plan(week="semana" in c)
        if re.search(r"exporta.*(tarjetas|preguntas)|tarjetas.*anki|\banki\b", c):
            return self.export_cards()
        if re.search(r"puntos d[eé]biles|d[oó]nde fallo|en qu[eé] fallo|c[oó]mo voy en los tests|mis resultados de (?:los )?tests", c):
            return self.weak_topics()

        # --- sesión
        m = re.match(r"(?:empieza|empezar|inicia|iniciar|comienza|comenzar|arranca|vamos a|me pongo a|ponme a|"
                     r"ponte a)\s+(?:a\s+)?estudiar(?:\s+(.+))?$", c)
        focus = "modo estudio" in c
        if m or focus or ("pomodoro" in c and not re.search(neg, c)):
            subj = m.group(1) if m else None
            if not subj:
                sm = re.search(r"\b(?:de|con|para|sobre)\s+(.+)$", c)
                subj = sm.group(1) if sm else ""
            subj = re.sub(r"^(?:de|con|para|la asignatura de|la materia de|la|el|las|los)\s+", "", subj or "").strip()
            return self.study_start(subj, focus=focus)

        mentions = re.search(r"\b(pomodoro|sesi[oó]n|bloque|descanso|serie|estudio)\b", c)
        if s or mentions:
            if re.search(r"(salta|saltar|termina|acaba|finaliza|pasa)\b.*\b(descanso|bloque|serie)|"
                         r"ya he descansado|siguiente (?:bloque|serie)", c):
                return self.study_skip()
            if re.search(r"(descansar|descanso)", c) and re.search(r"(quiero|necesito|voy a|me toca|ponme|hago)", c):
                if not s:
                    return no_sess
                return self.study_skip() if s["phase"] == "study" else "Ya estás en el descanso."
            if re.search(r"(pausa|pausar|det[eé]n|para)\b.*\b(pomodoro|sesi[oó]n|estudio|cron[oó]metro)", c):
                return self.study_pause()
            if re.search(r"(reanuda|reanudar|contin[uú]a|sigue|retoma)\b.*\b(pomodoro|sesi[oó]n|estudio)", c):
                return self.study_resume()
            if re.search(r"(termina|terminar|acaba|finaliza|cancela|cancelar)\b.*\b(pomodoro|sesi[oó]n|estudio)|"
                         r"terminado de estudiar|ya no estudio m[aá]s", c):
                return self.study_end()
        if s and s["paused"] and re.fullmatch(r"(reanuda|reanudar|contin[uú]a|sigue|retoma|vuelve)", c):
            return self.study_resume()
        if s and re.search(r"cu[aá]nto (?:me )?(?:queda|falta)|qu[eé] tiempo (?:me )?queda|c[oó]mo voy|"
                           r"en qu[eé] (?:serie|bloque) estoy", c):
            return self.study_status()

        # --- estadísticas
        if re.search(r"cu[aá]nto (?:he )?estudiado|resumen de estudio|horas de estudio|mis estad[ií]sticas", c):
            return self.study_stats(c)

        # --- archivos, tests, repaso
        m = re.match(r"(?:abre|abrir|[aá]breme)\s+(?:el\s+|la\s+|mi\s+|los\s+|las\s+)?(?:archivo|pdf|documento|"
                     r"presentaci[oó]n|apuntes|ppt)\s+(?:de\s+|del\s+|sobre\s+)?(.+)", c)
        if m:
            return self.open_file(m.group(1))
        if re.search(r"(reindexa|vuelve a indexar|actualiza).*(apuntes|archivos|[ií]ndice)|cu[aá]ntos archivos", c):
            if "cu" in c and "ntos" in c:
                return f"Tengo {len(self.files)} archivos y {len(self.chunks)} fragmentos indexados."
            threading.Thread(target=self.index_study, args=(True,), daemon=True).start()
            return "Reindexando tus apuntes en segundo plano."
        if re.search(r"portapapeles|copiado", c):
            return _PASS
        m = (re.search(r"(?:haz(?:me)?|ponme|crea(?:me)?|genera(?:me)?|dame)\s+(?:un\s+)?(?:test|examen|cuestionario|"
                       r"quiz)(?:\s+(?:de|sobre|del|con)\s+(.+))?", c)
             or re.search(r"preg[uú]ntame\s+(?:cosas\s+)?(?:de|sobre)\s+(.+)", c)
             or re.search(r"ponme a prueba(?:\s+(?:de|sobre|en)\s+(.+))?", c))
        if m:
            return self.make_test((m.group(1) or "").strip())
        if re.search(r"\b(repaso|repasar|repasa)\b|qu[eé] toca repasar|mis tarjetas", c):
            return self.start_review()
        m = re.match(r"(?:res[uú]me(?:me)?|haz(?:me)? un resumen de|resumen de)\s+(?!(?:el\s+|la\s+|del\s+)?"
                     r"(?:estudio|d[ií]a|ma[ñn]ana|matinal))(?:el\s+|la\s+|mi\s+|los\s+|las\s+)?(?:archivo|documento|pdf|"
                     r"presentaci[oó]n|apuntes|tema|unidad|unit)?\s*(?:de\s+|del\s+|sobre\s+)?(.+)", c)
        if m:
            return self.summarize(m.group(1).strip())
        if re.search(r"\b(apuntes|mis archivos|mis documentos|mis notas|mis pdfs?|mis presentaciones)\b", c):
            return self.ask_notes(c)
        return _PASS


if __name__ == "__main__":
    JarvisStudy().mainloop()