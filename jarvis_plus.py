"""
JARVIS PLUS - extensión de tu jarvis.py (no hace falta tocar casi nada de tu archivo)
------------------------------------------------------------------------------------
Pon este archivo en la MISMA carpeta que tu "jarvis.py" o "prueba de jarvis.py" y ejecuta:

    py -m pip install edge-tts psutil
    py jarvis_plus.py

Qué añade:
  * Voz neuronal (edge-tts, es-ES-AlvaroNeural). Si no hay internet usa la voz de Windows.
  * "Buenos días Jarvis": resumen con tiempo, Moodle, correo, tareas y recordatorios.
  * Avisos automáticos de entregas de Moodle (al arrancar y cada 3 horas, una vez al día por entrega).
  * Control del PC: cerrar apps, bloquear, pausar/siguiente/anterior, brillo, minimizar.
  * Recuadro flotante con los ojos y el texto cuando Jarvis está en segundo plano.
  * Callar al instante: tecla Esc (con la ventana activa) o atajo global (pip install keyboard).
  * Modo conversación: tras una respuesta, la siguiente frase no necesita decir "Jarvis".
  * Confirmación antes de cerrar aplicaciones; cierre más seguro (coincidencia exacta primero).
  * "Qué hay en mi pantalla": visión con el modelo local (gemma3 admite imágenes).
  * Memoria: "recuerda que ...", "qué recuerdas", "olvida ...".
  * Caché de frases cortas y bucle asyncio único para la voz neuronal (menos latencia).
  * Los avisos de Moodle ya no se repiten tras reiniciar.

Variables opcionales (setx ...):
  JARVIS_TTS=edge|windows      JARVIS_EDGE_VOICE=es-ES-AlvaroNeural (o es-ES-ElviraNeural)
  JARVIS_EDGE_RATE=+8%         JARVIS_NAME=Pablo
  JARVIS_CONFIRM=1             (0 = no pedir confirmación al cerrar apps)
  JARVIS_FOLLOW_SECS=6         (0 = sin modo conversación)
  JARVIS_STOP_KEY=ctrl+alt+s   JARVIS_VISION_MODEL=gemma3:4b
  JARVIS_SCREEN_LOCAL_ONLY=1   (1 = nunca mandar capturas a la nube)
"""
import asyncio
import base64
import ctypes
import datetime as dt
import hashlib
import io
import json
import importlib.util
import os
import queue
import random
import re
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from study_logic import FollowWake
from persona import Persona, JOKES, directive, speech_clean, humanize_rate

# ----------------------------------------------------------------------------
# Carga tu archivo base (jarvis.py o "prueba de jarvis.py")
# ----------------------------------------------------------------------------
HERE = Path(__file__).parent
SELF = Path(__file__).resolve()
J = None
for _name in ("jarvis.py", "prueba de jarvis.py"):
    _f = HERE / _name
    if not _f.exists() or _f.resolve() == SELF:
        continue
    if "class JarvisPlus" in _f.read_text(encoding="utf-8", errors="ignore"):
        continue  # es una copia de este mismo archivo, no tu Jarvis original
    _spec = importlib.util.spec_from_file_location("jarvis_base", _f)
    J = importlib.util.module_from_spec(_spec)
    sys.modules["jarvis_base"] = J
    _spec.loader.exec_module(J)
    break
if J is None:
    raise SystemExit("No encuentro tu Jarvis original ('jarvis.py' o 'prueba de jarvis.py' SIN el código de "
                     "jarvis_plus) en esta carpeta.")

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]
USER_NAME = os.getenv("JARVIS_NAME", "Pablo")
TTS_MODE = os.getenv("JARVIS_TTS", "edge").lower()
EDGE_VOICE = os.getenv("JARVIS_EDGE_VOICE", "es-ES-AlvaroNeural")
EDGE_RATE = os.getenv("JARVIS_EDGE_RATE", "+4%")
EDGE_PITCH = os.getenv("JARVIS_EDGE_PITCH", "-2Hz")   # algo más grave = más natural y "mayordomo"
PERSONA_ON = os.getenv("JARVIS_PERSONA", "1") != "0"
TITLE = os.getenv("JARVIS_TITLE", "jefe")              # cómo te llama Jarvis: jefe, señor, Pablo...
QUIPS = float(os.getenv("JARVIS_QUIPS", "0.35"))      # 0 = sin bromas, 1 = muchas
ALERT_EVERY_MS = 3 * 3600 * 1000
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW
CONFIRM_ON = os.getenv("JARVIS_CONFIRM", "1") != "0"
FOLLOW_SECS = float(os.getenv("JARVIS_FOLLOW_SECS", "6"))
STOP_KEY = os.getenv("JARVIS_STOP_KEY", "ctrl+alt+s")
SCREEN_LOCAL_ONLY = os.getenv("JARVIS_SCREEN_LOCAL_ONLY", "1") != "0"
CACHE_DIR = Path(tempfile.gettempdir()) / "jarvis_tts_cache"
YES_RE = re.compile(r"(s[ií]|vale|ok|dale|adelante|hazlo|confirmo|claro|por supuesto)( jarvis)?")
NO_RE = re.compile(r"(no|cancela|d[eé]jalo|para|olv[ií]dalo)( jarvis)?")
_PASS = object()


class JarvisPlus(J.Jarvis):
    def __init__(self):
        # Estado extra (antes de iniciar la ventana base, que ya empieza a hablar)
        self.play_q = queue.Queue()
        self.hud = None
        self.hud_visible = False
        self.hud_enabled = True
        self.hud_you = ""
        self.hud_bot = ""
        self._hud_last = ("", "")
        self.alerts_on = True
        self.notified = set()
        self.edge_warned = False
        self.cancel_gen = threading.Event()   # "cállate": corta voz y generación en curso
        self.win_engine = None
        self._edge_loop = None
        self.confirm = None                   # (función, caducidad) pendiente de "sí/no"
        self.follow_on = FOLLOW_SECS > 0
        self.follow_until = 0.0
        self.expect_follow = 0.0
        self.await_input = None               # callback que recibe la próxima frase (p. ej. Feynman)
        self.await_expire = 0.0
        self.persona = Persona(TITLE, USER_NAME, QUIPS, enabled=PERSONA_ON)
        self.voices = []                      # voces es-* de edge-tts (se cargan en segundo plano)
        self.voice_idx = 0
        super().__init__()
        self.start_background()

    def start_background(self):
        for k in ("memory", "notified"):
            self.data.setdefault(k, [])
        today = str(dt.date.today())
        self.notified = {k for k in self.data["notified"] if k.endswith(today)}
        if PERSONA_ON and hasattr(J, "CHISTES"):
            J.CHISTES[:] = JOKES                       # chistes con sabor Stark
        v = self.data.get("voice") or {}
        global EDGE_VOICE, EDGE_RATE, EDGE_PITCH
        EDGE_VOICE = v.get("voice") or EDGE_VOICE
        EDGE_RATE = v.get("rate") or EDGE_RATE
        EDGE_PITCH = v.get("pitch") or EDGE_PITCH
        threading.Thread(target=self.load_voices, daemon=True).start()
        threading.Thread(target=self.play_worker, daemon=True).start()
        self.after(30000, self.deadline_tick)
        # Modo conversación: la palabra de activación deja de ser obligatoria justo después de responder
        if hasattr(J, "WAKE_RE") and not isinstance(J.WAKE_RE, FollowWake):
            J.WAKE_RE = FollowWake(J.WAKE_RE, self)
        # Callar: Esc con la ventana activa y, si está instalado "keyboard", atajo global
        self.bind("<Escape>", lambda e: self.stop_speaking())
        try:
            import keyboard
            keyboard.add_hotkey(STOP_KEY, self.stop_speaking)
        except Exception:
            pass

    def follow_active(self):
        now = time.time()
        return self.follow_on and (now < self.follow_until or (self.await_input is not None and now < self.await_expire))

    def handle(self, text):
        self.cancel_gen.clear()
        self.expect_follow = time.time()
        super().handle(text)

    def stop_speaking(self):
        """Corta la voz, vacía las colas y detiene la generación en curso."""
        self.cancel_gen.set()
        for q in (self.tts_q, self.play_q):
            while True:
                try:
                    item = q.get_nowait()
                except queue.Empty:
                    break
                if item is None:
                    q.put(None)
                    break
                path, done = (item[0], item[2]) if q is self.play_q else (None, item[1])
                if path and not str(path).startswith(str(CACHE_DIR)):
                    try:
                        os.remove(path)
                    except OSError:
                        pass
                with self.pend_lock:
                    self.pending = max(0, self.pending - 1)
                if done:
                    done.set()
        try:
            if self.win_engine:
                self.win_engine.stop()
        except Exception:
            pass
        self.follow_until = 0.0
        threading.Timer(2.5, self.cancel_gen.clear).start()
        self.set_state("idle", self.idle_label())

    def enqueue_tts(self, text, ev=None):
        if self.cancel_gen.is_set():
            if ev:
                ev.set()
            return
        super().enqueue_tts(text, ev)

    # ------------------------------------------------------------------
    # VOZ: síntesis neuronal (hilo 1) + reproducción (hilo 2)
    # ------------------------------------------------------------------
    def tts_worker(self):
        while self.running:
            try:
                item = self.tts_q.get(timeout=0.5)
            except queue.Empty:
                continue
            if item is None:
                self.play_q.put(None)
                break
            text, done = item
            path = self.synth_edge(text) if TTS_MODE == "edge" else None
            if self.cancel_gen.is_set():  # lo cortaron mientras se sintetizaba
                if path and not str(path).startswith(str(CACHE_DIR)):
                    try:
                        os.remove(path)
                    except OSError:
                        pass
                with self.pend_lock:
                    self.pending = max(0, self.pending - 1)
                if done:
                    done.set()
                continue
            self.play_q.put((path, text, done))

    def synth_edge(self, text):
        text = speech_clean(text) or text
        try:
            import edge_tts
        except Exception:
            if not self.edge_warned:
                self.edge_warned = True
                self.write("Sistema", "Para la voz natural instala: py -m pip install edge-tts. Uso la voz de Windows.")
            return None
        cache = None
        if len(text) <= 48:  # frases cortas y repetidas ("Dime.", "Hecho."): sin red la segunda vez
            try:
                CACHE_DIR.mkdir(exist_ok=True)
                h = hashlib.md5(f"{EDGE_VOICE}|{EDGE_RATE}|{EDGE_PITCH}|{text}".encode("utf-8")).hexdigest()
                cache = CACHE_DIR / f"{h}.mp3"
                if cache.exists() and cache.stat().st_size > 0:
                    return str(cache)
            except OSError:
                cache = None
        path = str(cache) if cache else os.path.join(tempfile.gettempdir(), f"jarvis_tts_{time.time_ns()}.mp3")
        try:
            if self._edge_loop is None:  # un único bucle asyncio (solo se usa desde este hilo)
                self._edge_loop = asyncio.new_event_loop()
            rate = humanize_rate(EDGE_RATE) if cache is None else EDGE_RATE  # las cacheadas se repiten: velocidad fija
            try:
                com = edge_tts.Communicate(text, EDGE_VOICE, rate=rate, pitch=EDGE_PITCH)
            except TypeError:  # edge-tts antiguo sin pitch: pip install -U edge-tts
                com = edge_tts.Communicate(text, EDGE_VOICE, rate=rate)
            self._edge_loop.run_until_complete(com.save(path))
            if os.path.exists(path) and os.path.getsize(path) > 0:
                return path
        except Exception as e:
            if type(e).__name__ != "NoAudioReceived" and not self.edge_warned:
                self.edge_warned = True
                self.write("Sistema", "No he podido usar la voz neuronal (¿sin internet?). Uso la voz de Windows.")
        try:
            os.remove(path)
        except OSError:
            pass
        return None

    def windows_voice(self):
        try:
            import pyttsx3
            engine = pyttsx3.init()
            voices = engine.getProperty("voices")

            def score(v):
                s = f"{v.name} {v.id}".lower()
                langs = str(getattr(v, "languages", "")).lower()
                sc = 0
                if J.VOICE_HINT and J.VOICE_HINT in s:
                    sc += 20
                if "es-es" in s or "spanish" in s or "español" in s or "es_es" in langs:
                    sc += 5
                elif "es-" in s or "es_" in langs:
                    sc += 2
                return sc
            best = max(voices, key=score)
            if score(best) > 0:
                engine.setProperty("voice", best.id)
            engine.setProperty("rate", 190)
            engine.connect("started-word", lambda name, location, length: setattr(self, "talk_pulse", 1.0))
            self.win_engine = engine
            return engine
        except Exception as e:
            self.write("Sistema", f"Voz de Windows no disponible ({e}).")
            return None

    def play_mp3(self, path):
        mci = ctypes.windll.winmm.mciSendStringW
        alias = f"jv{threading.get_ident()}"
        mci(f'open "{path}" type mpegvideo alias {alias}', None, 0, 0)
        buf = ctypes.create_unicode_buffer(32)
        mci(f"play {alias}", None, 0, 0)
        try:
            time.sleep(0.05)
            while self.running:
                if self.cancel_gen.is_set():
                    mci(f"stop {alias}", None, 0, 0)
                    break
                mci(f"status {alias} mode", buf, 32, 0)
                if buf.value != "playing":
                    break
                self.talk_pulse = random.uniform(0.35, 1.0)  # los ojos "hablan"
                time.sleep(0.08)
        finally:
            mci(f"close {alias}", None, 0, 0)

    def play_worker(self):
        engine = self.windows_voice()
        while self.running:
            try:
                item = self.play_q.get(timeout=0.5)
            except queue.Empty:
                continue
            if item is None:
                break
            path, text, done = item
            try:
                if self.cancel_gen.is_set():
                    continue
                self.speaking.set()
                self.set_state("speaking", "Hablando…")
                self.hud_bot = text
                if path:
                    self.play_mp3(path)
                elif engine:
                    engine.say(text)
                    engine.runAndWait()
            except Exception as e:
                self.write("Sistema", f"Error de voz: {e}")
            finally:
                if path and not str(path).startswith(str(CACHE_DIR)):
                    try:
                        os.remove(path)
                    except OSError:
                        pass
                self.speaking.clear()
                with self.pend_lock:
                    self.pending = max(0, self.pending - 1)
                self.last_activity = time.time()
                if self.running and not self.busy():
                    self.set_state("idle", self.idle_label())
                    # Modo conversación: solo si esta respuesta era a una orden reciente (no un aviso)
                    if self.follow_on and 0 < time.time() - self.expect_follow < 120 and not self.cancel_gen.is_set():
                        self.follow_until = time.time() + FOLLOW_SECS
                        self.expect_follow = 0.0
                if done:
                    done.set()

    def say(self, text, wait=False):
        text = self.persona.rewrite(text, getattr(self, "turn_lang", "es") or "es")
        self.write("Jarvis", text)
        self.last_activity = time.time()
        mood = J.guess_mood(text)
        if mood:
            self.set_mood(mood, 4)
        ev = threading.Event() if wait else None
        # Las respuestas largas se dividen por frases: empiezan a sonar antes
        parts = [p for p in re.split(r"(?<=[.!?])\s+", text) if p.strip()] if len(text) > 160 else [text]
        if not parts:
            parts = [text]
        for p in parts[:-1]:
            self.enqueue_tts(p)
        self.enqueue_tts(parts[-1], ev)
        if ev:
            ev.wait(20)

    def write(self, who, text):
        if who == "Tú":
            self.hud_you, self.hud_bot = text, ""
        super().write(who, text)

    # ------------------------------------------------------------------
    # RECUADRO FLOTANTE (ojos + texto) cuando Jarvis está en segundo plano
    # ------------------------------------------------------------------
    def animate(self):
        super().animate()  # dibuja un fotograma y se reprograma solo
        try:
            self.hud_tick()
        except Exception:
            pass

    def hud_build(self):
        s = self.winfo_fpixels("1i") / 96
        W, H = int(440 * s), int(250 * s)
        top = tk.Toplevel(self)
        top.withdraw()
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        top.attributes("-alpha", 0.96)
        top.configure(bg="#0a1020")
        sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
        top.geometry(f"{W}x{H}+{sw - W - int(24 * s)}+{sh - H - int(80 * s)}")
        cv = tk.Canvas(top, bg="#070c18", highlightthickness=0, height=int(110 * s))
        cv.pack(fill="x", padx=int(10 * s), pady=(int(10 * s), int(4 * s)))
        self.hud_eyes = J.Eyes(cv)
        wrap = int(410 * s)
        self.hud_you_lbl = tk.Label(top, bg="#0a1020", fg="#9be7a1", wraplength=wrap, justify="left",
                                    anchor="w", font=("Segoe UI", -int(13 * s)))
        self.hud_bot_lbl = tk.Label(top, bg="#0a1020", fg="#7fd8ff", wraplength=wrap, justify="left",
                                    anchor="nw", font=("Segoe UI", -int(17 * s)))
        self.hud_you_lbl.pack(fill="x", padx=int(14 * s))
        self.hud_bot_lbl.pack(fill="both", expand=True, padx=int(14 * s), pady=(0, int(8 * s)))
        for w in (top, cv, self.hud_you_lbl, self.hud_bot_lbl):
            w.bind("<Button-1>", lambda e: self.hud_restore())
        self.hud = top

    def hud_restore(self):
        self.deiconify()
        self.lift()
        self.focus_force()

    def hud_tick(self):
        if not self.hud_enabled:
            if self.hud_visible:
                self.hud.withdraw()
                self.hud_visible = False
            return
        try:
            away = self.state() == "iconic" or self.focus_displayof() is None
        except Exception:
            away = False
        active = self.busy() or self.jstate == "thinking" or time.time() - self.last_activity < 6
        want = away and active
        if want and not self.hud_visible:
            if self.hud is None:
                self.hud_build()
            self.hud.deiconify()
            self.hud.lift()
            self.hud_visible = True
        elif not want and self.hud_visible:
            self.hud.withdraw()
            self.hud_visible = False
        if not self.hud_visible:
            return
        you = ("Tú: " + self.hud_you[-120:]) if self.hud_you else ""
        bot = self.hud_bot if len(self.hud_bot) <= 220 else "…" + self.hud_bot[-220:]
        if (you, bot) != self._hud_last:
            self.hud_you_lbl.config(text=you)
            self.hud_bot_lbl.config(text=bot)
            self._hud_last = (you, bot)
        self.hud_eyes.update(self.current_mood(), self.jstate == "speaking", None, self.talk_pulse)

    # ------------------------------------------------------------------
    # COMANDOS NUEVOS
    # ------------------------------------------------------------------
    def process(self, text):
        c = text.lower().strip(" .,¿?¡!")
        r = self.pending_reply(c)
        if r is not _PASS:
            return r
        r = self.extra_commands(c)
        if r is not _PASS:
            return r
        return super().process(text)

    # --- confirmaciones ("¿Cierro chrome? Di sí o no.")
    def ask_confirm(self, prompt, fn):
        self.confirm = (fn, time.time() + 25)
        return prompt + " Di sí o no."

    def pending_reply(self, c):
        if not self.confirm:
            return _PASS
        fn, expire = self.confirm
        self.confirm = None
        if time.time() > expire:
            return _PASS
        if YES_RE.fullmatch(c):
            return fn()
        if NO_RE.fullmatch(c):
            return "Cancelado."
        return _PASS  # era otra orden: la confirmación pendiente se descarta

    # --- memoria
    def with_memory(self, system):
        mem = self.data.get("memory") or []
        if not system.startswith("Eres JARVIS"):
            return system
        if PERSONA_ON:
            system += directive(TITLE, USER_NAME)
        if mem:
            system += " Datos que el usuario te ha pedido recordar: " + "; ".join(mem[-30:]) + "."
        return system

    # --- voz
    def load_voices(self):
        try:
            import edge_tts
            loop = asyncio.new_event_loop()
            vs = loop.run_until_complete(edge_tts.list_voices())
            loop.close()
        except Exception:
            return
        es = [v["ShortName"] for v in vs if v.get("Locale", "").lower().startswith("es-") and v.get("Gender") == "Male"]
        es.sort(key=lambda n: (not n.startswith("es-ES"), n))
        self.voices = es

    def _save_voice(self):
        self.data["voice"] = {"voice": EDGE_VOICE, "rate": EDGE_RATE, "pitch": EDGE_PITCH}
        J.save_data(self.data)

    def voice_commands(self, c):
        global EDGE_VOICE, EDGE_RATE, EDGE_PITCH
        if re.search(r"qu[eé] voces (hay|tienes)|lista de voces", c):
            if not self.voices:
                return "Aún no he cargado la lista de voces. Comprueba internet y vuelve a preguntarme."
            return "Voces disponibles: " + ", ".join(n.split("-", 2)[-1].replace("Neural", "") for n in self.voices[:8]) + "."
        if re.search(r"(cambia|prueba|pon)( de| otra| la)? voz|otra voz", c):
            if not self.voices:
                return "No tengo la lista de voces todavía. Comprueba la conexión."
            self.voice_idx = (self.voice_idx + 1) % len(self.voices)
            EDGE_VOICE = self.voices[self.voice_idx]
            self._save_voice()
            return f"Probando la voz {EDGE_VOICE.split('-', 2)[-1].replace('Neural', '')}. ¿Qué tal suena?"
        m = re.search(r"usa la voz (?:de )?([a-záéíóúñ]+)", c)
        if m:
            name = m.group(1).lower()
            hit = [v for v in self.voices if name in v.lower()]
            if not hit:
                return f"No encuentro ninguna voz llamada {name}."
            EDGE_VOICE = hit[0]
            self._save_voice()
            return f"Voz cambiada a {name}."
        if re.search(r"habla m[aá]s (r[aá]pido|deprisa)", c) or re.search(r"habla m[aá]s (lento|despacio)", c):
            cur = int(re.sub(r"[^\d+-]", "", EDGE_RATE) or 0)
            cur += 6 if re.search(r"r[aá]pido|deprisa", c) else -6
            EDGE_RATE = f"{max(-30, min(40, cur)):+d}%"
            self._save_voice()
            return f"Velocidad ajustada a {EDGE_RATE.replace('%', ' por ciento')}."
        if re.search(r"voz m[aá]s (grave|profunda)|voz m[aá]s (aguda|alta)", c):
            cur = int(re.sub(r"[^\d+-]", "", EDGE_PITCH) or 0)
            cur += -2 if re.search(r"grave|profunda", c) else 2
            EDGE_PITCH = f"{max(-12, min(12, cur)):+d}Hz"
            self._save_voice()
            return "Tono ajustado."
        if re.search(r"restablece (la )?voz|voz por defecto", c):
            EDGE_VOICE = os.getenv("JARVIS_EDGE_VOICE", "es-ES-AlvaroNeural")
            EDGE_RATE, EDGE_PITCH = "+4%", "-2Hz"
            self._save_voice()
            return "Voz restablecida."
        return _PASS

    def extra_commands(self, c):
        if not c or re.search(r"\b(adiós|adios|apágate|apagate|hasta luego|cierra jarvis)\b", c):
            return _PASS

        r = self.voice_commands(c)
        if r is not _PASS:
            return r

        # Resumen
        if (re.fullmatch(r"(buenos d[ií]as|buen d[ií]a)( jarvis)?", c)
                or re.search(r"resumen (matinal|de la ma[ñn]ana|del d[ií]a)|ponme al d[ií]a|qu[eé] tengo hoy", c)):
            return self.morning_brief()

        # Callar / modo conversación
        if re.fullmatch(r"(c[aá]llate|silencio|basta|para ya|det[eé]n(te)?)", c):
            self.stop_speaking()
            return None
        if re.search(r"(desactiva|quita|apaga).*modo conversaci[oó]n", c):
            self.follow_on = False
            return "Modo conversación desactivado. Volveré a necesitar que digas mi nombre."
        if re.search(r"(activa|enciende|pon).*modo conversaci[oó]n", c):
            self.follow_on = True
            return "Modo conversación activado."

        # Memoria
        m = re.match(r"(?:recuerda(?!me)|ten en cuenta|ac[uú]erdate de)\s*(?:que\s+)?(.{4,200})$", c)
        if m:
            mem = self.data.setdefault("memory", [])
            mem.append(m.group(1).strip())
            del mem[:-30]
            J.save_data(self.data)
            return "Anotado. Lo recordaré."
        if re.search(r"qu[eé] (recuerdas|sabes de m[ií])|qu[eé] te he dicho que recuerdes", c):
            mem = self.data.get("memory") or []
            return ("Recuerdo: " + "; ".join(mem) + ".") if mem else "Todavía no me has pedido recordar nada."
        if re.fullmatch(r"(olvida todo|borra tu memoria|olvida lo que te he dicho)", c):
            self.data["memory"] = []
            J.save_data(self.data)
            return "He borrado mi memoria."
        m = re.match(r"olvida\s+(?:que\s+)?(.{3,100})$", c)
        if m:
            key = m.group(1).strip()
            mem = self.data.get("memory") or []
            keep = [x for x in mem if key not in x.lower()]
            if len(keep) == len(mem):
                return "No tengo nada guardado sobre eso."
            self.data["memory"] = keep
            J.save_data(self.data)
            return "Olvidado."

        # Visión de pantalla
        if re.search(r"qu[eé] (?:hay|veo|ves|sale) en (?:mi |la |el )?(?:pantalla|monitor)|mira (?:mi |la )?pantalla|"
                     r"expl[ií]came (?:esto|lo que (?:veo|hay)|la pantalla)|ay[uú]dame con (?:esto|este|esta)\b", c):
            return self.screen_ask(c)

        # Ajustes
        if re.search(r"(no me avises|desactiva|apaga|silencia).*(avisos|alertas)", c):
            self.alerts_on = False
            return "De acuerdo, no te avisaré de las entregas."
        if re.search(r"(activa|enciende|vuelve a activar).*(avisos|alertas)", c):
            self.alerts_on = True
            threading.Thread(target=self.deadline_check, daemon=True).start()
            return "Avisos de entregas activados."
        if re.search(r"(oculta|quita|desactiva|no muestres).*(recuadro|ventanita|mini ?ventana)", c):
            self.hud_enabled = False
            return "Recuadro desactivado."
        if re.search(r"(activa|muestra|vuelve a mostrar).*(recuadro|ventanita|mini ?ventana)", c):
            self.hud_enabled = True
            return "Recuadro activado."

        # Sistema
        if re.search(r"\b(bloquea|bloquear)\b", c) and re.search(r"\b(pc|ordenador|equipo|pantalla|sesi[oó]n|windows)\b", c):
            self.say("Bloqueando el equipo.", wait=True)
            ctypes.windll.user32.LockWorkStation()
            return None
        if "brillo" in c:
            return self.brightness(c)
        pg = J.pyautogui
        if pg:
            if re.search(r"\b(pausa|pausar|reanuda|reanudar)\b", c) and not re.search(r"temporizador|pomodoro|alarma", c):
                pg.press("playpause")
                return "Hecho."
            if re.search(r"(siguiente|pr[oó]xima|pasa|salta|cambia).*(canci[oó]n|tema|pista)", c):
                pg.press("nexttrack")
                return "Siguiente canción."
            if re.search(r"(anterior|atr[aá]s).*(canci[oó]n|tema|pista)", c):
                pg.press("prevtrack")
                return "Canción anterior."
            if re.search(r"(minimiza|esconde|oculta).*(todo|todas|ventanas)|muestra(me)? el escritorio", c):
                pg.hotkey("win", "d")
                return "Hecho."
            if re.search(r"\bminimiza\b", c):
                pg.hotkey("win", "down")
                return "Ventana minimizada."

        m = re.match(r"(?:cierra|cerrar|ci[eé]rrame)\s+(?:la\s+|el\s+|los\s+|las\s+|mi\s+)?"
                     r"(?:aplicaci[oó]n\s+|app\s+|programa\s+)?(.+)", c)
        if m:
            return self.close_app(m.group(1), confirm=CONFIRM_ON)
        return _PASS

    def close_app(self, name, confirm=False):
        try:
            import psutil
        except Exception:
            return "Necesito psutil para cerrar aplicaciones: py -m pip install psutil."
        key = re.sub(r"[^a-z0-9ñ]", "", name.lower().replace("ó", "o").replace("é", "e").replace("á", "a"))
        alias = {"vscode": "code", "visualstudiocode": "code", "codigo": "code", "edge": "msedge",
                 "microsoftedge": "msedge", "googlechrome": "chrome", "word": "winword",
                 "powerpoint": "powerpnt", "calculadora": "calculator"}
        key = alias.get(key, key)
        if len(key) < 3:
            return "Dime el nombre completo de la aplicación."
        protected = {"python", "pythonw", "py", "explorer", "svchost", "winlogon", "csrss", "system",
                     "services", "lsass", "dwm", "cmd", "powershell", "conhost", "windowsterminal",
                     "taskmgr", "searchhost", "sihost", "ctfmon", "fontdrvhost", "audiodg", "runtimebroker",
                     "msedgewebview2", "startmenuexperiencehost", "shellexperiencehost", "textinputhost"}
        mine = {p.name() for p in psutil.Process().parents()} | {psutil.Process().name()}
        exact, loose, blocked = set(), set(), set()
        for p in psutil.process_iter(["name"]):
            n = p.info["name"] or ""
            stem = n.lower().removesuffix(".exe")
            flat = stem.replace(" ", "")
            if stem in protected or stem.startswith("ollama") or key not in flat:
                continue
            if n in mine:
                blocked.add(n)
            elif flat == key:
                exact.add(n)
            else:
                loose.add(n)
        names = exact or loose  # si hay coincidencia exacta, no se toca nada más (chrome != chromedriver)
        if not names and blocked:
            return f"No cierro {name} porque Jarvis se está ejecutando desde ahí."
        if not names:
            return f"No veo ninguna aplicación abierta que se llame {name}."
        if len(names) > 4:
            return f"Hay demasiados procesos que coinciden con {name}. Dime el nombre exacto."

        def kill():
            for n in names:
                subprocess.run(["taskkill", "/IM", n], capture_output=True, creationflags=NO_WINDOW)
            return f"Cerrando {name}."
        if confirm:
            return self.ask_confirm(f"¿Cierro {name}?", kill)
        return kill()

    def brightness(self, c):
        def ps(cmd):
            r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True,
                               text=True, timeout=12, creationflags=NO_WINDOW)
            return r.stdout.strip()
        try:
            out = ps("(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness).CurrentBrightness").splitlines()
            cur = int(out[0]) if out else -1
        except Exception:
            cur = -1
        if cur < 0:
            return "Esta pantalla no permite cambiar el brillo desde aquí."
        m = re.search(r"(\d{1,3})", c)
        if m:
            new = int(m.group(1))
        elif re.search(r"sube|subir|aumenta|m[aá]s", c):
            new = cur + 20
        elif re.search(r"baja|bajar|reduce|menos", c):
            new = cur - 20
        else:
            return "Dime a qué porcentaje, o si lo subo o lo bajo."
        new = max(5, min(100, new))
        ps(f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1,{new})")
        return f"Brillo al {new} por ciento."

    # ------------------------------------------------------------------
    # VISIÓN: "¿qué hay en mi pantalla?"
    # ------------------------------------------------------------------
    def screen_ask(self, question):
        pg = J.pyautogui
        if not pg:
            return "Necesito pyautogui para ver la pantalla."
        backend = self.resolve_backend()
        if not backend:
            return "No tengo ningún motor de IA disponible."
        if backend != "ollama" and SCREEN_LOCAL_ONLY:
            return ("Por privacidad solo miro tu pantalla con el modelo local. Arranca Ollama con un modelo "
                    "que admita imágenes, como gemma3, o define JARVIS_SCREEN_LOCAL_ONLY=0.")
        try:
            img = pg.screenshot()
            img.thumbnail((1280, 1280))
            buf = io.BytesIO()
            img.convert("RGB").save(buf, "JPEG", quality=80)
            raw = buf.getvalue()
        except Exception as e:
            return f"No he podido capturar la pantalla: {e}"
        system = ("Eres JARVIS, un asistente de voz. Describe y explica lo que se ve en la captura para responder "
                  "a la petición del usuario. Responde en español de España, con claridad y en un máximo de cinco "
                  "frases, sin Markdown ni listas, porque se leerá en voz alta. Si no se distingue algo, dilo.")
        self.set_state("thinking", "Mirando la pantalla…")
        try:
            with self.gemini_lock:
                if backend == "ollama":
                    body = json.dumps({
                        "model": os.getenv("JARVIS_VISION_MODEL", J.OLLAMA_MODEL), "stream": False,
                        "keep_alive": "30m", "options": {"num_predict": 500, "num_ctx": 8192},
                        "messages": [{"role": "system", "content": system},
                                     {"role": "user", "content": question,
                                      "images": [base64.b64encode(raw).decode("ascii")]}]}).encode("utf-8")
                    req = urllib.request.Request(J.OLLAMA_URL + "/api/chat", data=body,
                                                 headers={"Content-Type": "application/json"})
                    with urllib.request.urlopen(req, timeout=300) as r:
                        d = json.load(r)
                    out = ((d.get("message") or {}).get("content") or "").strip()
                else:
                    from google.genai import types
                    resp = self.gemini_client.models.generate_content(
                        model=J.GEMINI_CHAT_MODEL,
                        contents=[types.Part.from_bytes(data=raw, mime_type="image/jpeg"), question],
                        config={"system_instruction": system, "max_output_tokens": 500})
                    out = (resp.text or "").strip()
        except Exception as e:
            self.write("Sistema", f"Error de visión: {e}")
            return "No he podido analizar la pantalla. Comprueba que tu modelo admite imágenes (gemma3 sí)."
        return re.sub(r"[*_#`]", "", out) or "No he podido describir la pantalla."

    # ------------------------------------------------------------------
    # RESUMEN MATINAL
    # ------------------------------------------------------------------
    def morning_brief(self):
        def safe(fn):
            try:
                return fn()
            except Exception:
                return "ERR"
        with ThreadPoolExecutor(3) as ex:
            fw = ex.submit(safe, self.weather)
            fm = ex.submit(safe, lambda: J.fetch_moodle(days=3))
            fc = ex.submit(safe, J.fetch_unread)
            weather, mo, mail = fw.result(), fm.result(), fc.result()

        n = dt.datetime.now()
        saludo = "Buenos días" if n.hour < 13 else "Buenas tardes" if n.hour < 21 else "Buenas noches"
        parts = [f"{saludo}, {USER_NAME}. Hoy es {J.DIAS[n.weekday()]} {n.day} de {MESES[n.month - 1]}."]
        if weather and weather != "ERR":
            parts.append(weather)

        if mo == "ERR":
            parts.append("No he podido consultar Moodle.")
        elif mo is not None:
            if not mo:
                parts.append("No tienes entregas en Moodle para los próximos tres días.")
            else:
                items = "; ".join(f"{s}, {'vencida ' if w < n else ''}{J.when_phrase(w)}" for w, s, c in mo[:5])
                parts.append(f"En Moodle tienes {len(mo)} entregas próximas: {items}.")

        if mail == "ERR":
            parts.append("No he podido revisar el correo.")
        elif mail is not None:
            total, items = mail
            if total == 0:
                parts.append("No tienes correos sin leer.")
            else:
                top = ". ".join(f"{s}: {a}" for s, a in items[:3])
                parts.append(f"Tienes {total} correos sin leer. Los más recientes: {top}.")

        pend = [t["text"] for t in self.data["tasks"] if not t["done"]]
        if pend:
            parts.append(f"Tareas pendientes: {len(pend)}. " + "; ".join(pend[:5]) + ".")
        else:
            parts.append("No tienes tareas pendientes.")
        hoy = [r for r in self.data["reminders"] if r["when"][:10] == n.strftime("%Y-%m-%d")]
        if hoy:
            parts.append("Recordatorios de hoy: " + "; ".join(f"a las {r['when'][11:16]}, {r['text']}" for r in hoy) + ".")
        self.set_mood("happy", 6)
        return " ".join(parts)

    # ------------------------------------------------------------------
    # AVISOS AUTOMÁTICOS DE ENTREGAS
    # ------------------------------------------------------------------
    def deadline_tick(self):
        if not self.running:
            return
        if self.alerts_on:
            threading.Thread(target=self.deadline_check, daemon=True).start()
        self.after(ALERT_EVERY_MS, self.deadline_tick)

    def deadline_check(self):
        try:
            ev = J.fetch_moodle(days=2)
        except Exception:
            return
        if not ev:
            return
        now = dt.datetime.now()
        today = dt.date.today()
        key = lambda s, w: f"{s}|{w:%Y-%m-%d %H:%M}|{today}"  # noqa: E731
        urgent = [(w, s) for w, s, c in ev if w <= now + dt.timedelta(hours=24)]
        new = [(w, s) for w, s in urgent if key(s, w) not in self.notified]
        if not new:
            return
        self.notified.update(key(s, w) for w, s in new)
        self.data["notified"] = sorted(k for k in self.notified if k.endswith(str(today)))
        try:
            J.save_data(self.data)
        except Exception:
            pass
        for _ in range(60):  # espera a que Jarvis termine de hablar
            if not self.busy():
                break
            time.sleep(1)
        items = ". ".join(f"{s}, {'vencida ' if w < now else ''}{J.when_phrase(w)}" for w, s in new[:5])
        head = "tienes una entrega urgente" if len(new) == 1 else f"tienes {len(new)} entregas urgentes"
        self.set_mood("surprised", 3)
        self.say(f"Aviso de Moodle: {head}. {items}.")


if __name__ == "__main__":
    JarvisPlus().mainloop()