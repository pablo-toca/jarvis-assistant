"""
JARVIS EXTRA - capa nueva sobre jarvis_max.py (ejecuta este archivo en lugar de jarvis_max.py)
----------------------------------------------------------------------------------------------
    py -m pip install shazamio          (para "¿qué canción es esta?")
    py jarvis_extra.py

  Gustos que se afinan    "recomiéndame una serie"  ·  "recomiéndame una de ciencia ficción"  ·  "otra"
                          "me gusta" / "no me gusta" (la última recomendación)  ·  "me gusta el rock"
                          "ya la he visto"  ·  "dónde puedo verla"  ·  "qué sabes de mis gustos"  ·  "olvida mis gustos"
  Poner música            "ponme una canción"  ·  "ponme algo para estudiar"  ·  "ponme Daft Punk - Get Lucky"
                          (busca el primer vídeo de YouTube y lo reproduce; "en spotify" lo hace el Jarvis de siempre)
  Shazam                  "¿qué canción es esta?" · "shazam" · "qué suena en el ordenador"
  Teclas                  "pulsa control c" · "pulsa flecha abajo tres veces" · "pulsa f11" · "pulsa alt tab"
  Miscelánea              "tira dos dados" · "tira 2d20" · "cara o cruz" · "elige entre pizza, sushi o tacos"
                          "dame un número entre 1 y 50" · "cuánto falta para navidad" · "dime un dato curioso"
  Ojos del PC             "activa el seguimiento ocular" · "activa el modo asistido" · "desactiva el seguimiento ocular"
  Atención al estudiar    «activa el control de atención» · «cómo voy de concentración» · «desactiva el control de atención»
                          (con la cámara, solo en sesiones de estudio: avisa si ves el móvil, miras a otro lado o te vas)
  Ojos de Jarvis          ahora siguen el puntero por toda la pantalla, parpadean, respiran y rebotan al cambiar de ánimo.
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys
import threading
import time
import webbrowser

import attention_logic as AL
import jarvis_max as MX
import keys_logic as KL
import misc_logic as ML
import music_id as MID
import taste_logic as TL
from eyes_dynamic import DynamicEyes
from jarvis_max import JarvisMax

J = MX.JP.J
SHAZAM_SECS = float(os.getenv("JARVIS_SHAZAM_SECS", "9"))
TRACKER = MX.BASE / "Tracker_ojos.py"
ATT_CAM = MX.BASE / "attention_cam.py"
ATT_LIVE = MX.BASE / "attention_live.json"
ATT_CTL = MX.BASE / "attention_ctl.json"
ATT_LOG = MX.BASE / "attention_cam.log"
ATT_IDLE_OFF = 20.0   # segundos sin estar en un bloque de estudio activo tras los que se apaga la camara
RECENT = 1200  # segundos durante los que "otra", "me gusta", "ponla"... se refieren a lo último
JUSTWATCH = "https://www.justwatch.com/es/buscar?q="
BYE_RE = re.compile(r"\b(adiós|adios|apágate|apagate|hasta luego|cierra jarvis|goodbye)\b")


def join_es(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " y " + items[-1] if items else ""


class JarvisExtra(JarvisMax):
    def __init__(self):
        self.facts = ML.Facts()
        self.taste = None
        self.tracker_proc = None
        self.att_proc, self.att_mon, self.att_dead = None, None, False
        self.att_ctl_t, self.att_idle_since = 0.0, None
        self.last_time = 0.0
        self.last_how = ""          # "rec" | "play" | "id"
        self._ptr = (0, 0, 0.0)     # última posición del puntero y cuándo se movió
        super().__init__()

    # ------------------------------------------------------------------ arranque
    def start_background(self):
        super().start_background()
        self.taste = TL.Taste(self.data.setdefault("taste", {}))
        self.data.setdefault("attention", False)
        self.data.setdefault("attention_log", [])
        try:
            self.eyes = DynamicEyes.adopt(self.eyes, J.MOODS, J.rrect)
        except Exception as e:
            self.write("Sistema", f"Ojos dinámicos no disponibles ({type(e).__name__}); uso los de siempre.")

    def quit_app(self):
        self.stop_tracker()
        try:
            self.attention_stop()
        except Exception:
            pass
        super().quit_app()

    # ------------------------------------------------------------------ ojos
    def mouse_look(self):
        """Los ojos siguen el puntero por toda la pantalla; si lleva quieto un rato, vuelven a mirar a su aire."""
        try:
            px, py = self.winfo_pointerxy()
            lx, ly, t = self._ptr
            now = time.time()
            if (px, py) != (lx, ly):
                self._ptr = (px, py, now)
            elif now - t > 8:
                return None
            ex = self.eyes_canvas.winfo_rootx() + self.eyes.W / 2
            ey = self.eyes_canvas.winfo_rooty() + self.eyes.H / 2
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            clamp = lambda v: max(-1.0, min(1.0, v))
            return clamp((px - ex) / (sw / 2.2)), clamp((py - ey) / (sh / 2.2))
        except Exception:
            return None

    def poke_eyes(self, _e=None):
        super().poke_eyes(_e)
        try:
            self.eyes.kick(0.5)
        except Exception:
            pass

    # ------------------------------------------------------------------ IA con tus gustos
    def with_memory(self, system):
        out = super().with_memory(system)
        if self.taste and out.startswith("Eres JARVIS"):
            out += self.taste.prompt()
        return out

    # ------------------------------------------------------------------ reparto
    def process(self, text):
        c = text.lower().strip(" .,¿?¡!")
        yesno = bool(MX.JP.YES_RE.fullmatch(c) or MX.JP.NO_RE.fullmatch(c))
        if c and not self.await_input and not (self.confirm and yesno) and not BYE_RE.search(c):
            old, self.confirm = self.confirm, None  # una orden nueva descarta el "¿lo hago? sí/no" pendiente
            r = self.extra_orders(c)
            if r is not None:
                return r
            self.confirm = old
        return super().process(text)

    def extra_orders(self, c):
        r = self.attention_orders(c)
        if r is not None:
            return r
        r = self.tracker_orders(c)
        if r is not None:
            return r
        if re.search(r"\bshazam\b|qu[eé] (canci[oó]n|m[uú]sica|tema) (es esta|es esto|suena|est[aá] sonando|es)\b|"
                     r"qu[eé] suena\b|(identifica|reconoce|adivina) (esta|la) canci[oó]n", c):
            return self.shazam(c)
        kp = KL.parse(c)
        if kp is not None:
            return self.press_keys(*kp)
        r = ML.parse(c, self.facts)
        if r:
            return r
        if self.taste:
            fresh = self.taste.last and time.time() - self.last_time < RECENT
            it = TL.parse(c, bool(fresh))
            if it:
                return self.taste_act(it)
        return None

    # ------------------------------------------------------------------ teclas
    def press_keys(self, keys, count):
        if keys is None:
            return count  # aquí `count` trae el motivo del error
        v = KL.verdict(keys)
        if v == "refuse":
            return "Esa combinación no la envío."
        label = " + ".join(keys) + (f", {count} veces" if count > 1 else "")
        if v == "confirm":
            return self.ask_confirm(f"¿Pulso {label}?", lambda: self.do_press(keys, count, label))
        return self.do_press(keys, count, label)

    def do_press(self, keys, count, label):
        try:
            import pyautogui
        except ImportError:
            return "Necesito pyautogui para pulsar teclas: py -m pip install pyautogui."
        try:
            for _ in range(count):
                pyautogui.hotkey(*keys) if len(keys) > 1 else pyautogui.press(keys[0])
                time.sleep(0.06)
        except Exception as e:
            return f"No he podido pulsar {label} ({type(e).__name__})."
        return f"Pulsado {label}."

    # ------------------------------------------------------------------ gustos y música
    def taste_save(self):
        J.save_data(self.data)

    def remember_item(self, item, how):
        self.taste.remember(item)
        self.last_time, self.last_how = time.time(), how

    def taste_act(self, it):
        T, act = self.taste, it["act"]
        last = T.last
        if act == "reset":
            T.reset()
            self.taste_save()
            return "Gustos borrados. Empezamos de cero, jefe."
        if act == "show":
            return T.summary()
        if act == "recommend":
            return self.recommend(it["kind"], it["tags"])
        if act == "play":
            return self.play_request(it)
        if act == "reject":
            T.reject(last)
            self.taste_save()
            kind = last["kind"]
            if self.last_how == "play" and kind == "canción":
                return self.play_request({"query": None, "tags": []}, "Vale, otra. ")
            return self.recommend(kind, [], "Vale, otra distinta. ")
        if act == "play_last":
            if last and last["kind"] == "canción":
                return self.play_item(last)
            return self.where(last)
        if act == "where":
            return self.where(last)
        if act == "seen":
            T.mark_seen(last)
            self.taste_save()
            return "Anotado: esa ya la has visto. No te la vuelvo a recomendar."
        if act == "feel_last":
            if not last:
                return "No tengo nada reciente a lo que referirme. Dime el título o pídeme una recomendación."
            T.feel(last, it["pol"])
            self.taste_save()
            return "Apuntado, más como esa." if it["pol"] > 0 else "Apuntado, evitaré cosas así."
        if act == "feel_item":
            T.feel(it["item"], it["pol"])
            self.taste_save()
            return f"Apuntado: {it['item']['title']}."
        if act == "feel_tags":
            T.feel_tags(it["tags"], it["pol"])
            self.taste_save()
            return ("Apuntado: más " if it["pol"] > 0 else "Apuntado: menos ") + join_es(it["tags"]) + "."
        if act == "feel_free":
            T.feel({"title": it["text"][:80], "tags": ()}, it["pol"])
            self.taste_save()
            return "Apuntado."
        return None

    def recommend(self, kind, tags, intro=""):
        item = self.taste.recommend(kind, tags)
        if not item:
            return "No tengo nada que recomendarte de eso."
        self.remember_item(item, "rec")
        self.taste_save()
        feel = join_es(item["tags"][:3])
        if kind == "canción":
            return f"{intro}Te propongo {item['title']}. Es {feel}. Di «ponla» y suena."
        return f"{intro}Te recomiendo {item['title']}. Va de {feel}. Si ya la has visto, dímelo; si te gusta, di «me gusta»."

    def play_request(self, it, intro=""):
        if it.get("item"):
            item = it["item"]
        elif it.get("query") and not it.get("tags"):
            item = {"title": it["query"], "kind": "canción", "tags": ()}
        else:
            item = self.taste.recommend("canción", it.get("tags") or [])
        return intro + self.play_item(item)

    def play_item(self, item):
        url = MID.youtube_url(item["title"])
        try:
            webbrowser.open(url)
        except Exception:
            return "No he podido abrir el navegador."
        self.taste.played(item)
        self.last_time, self.last_how = time.time(), "play"
        self.taste_save()
        self.set_mood("happy", 5)
        return f"Poniendo {item['title']}."

    def where(self, item):
        if not item:
            return "No sé de qué título hablas. Pídeme primero una recomendación."
        webbrowser.open(JUSTWATCH + MX.quote_plus(item["title"]))
        return f"Te abro dónde ver {item['title']}."

    # ------------------------------------------------------------------ Shazam
    def shazam(self, c):
        try:
            import shazamio  # noqa: F401
        except ImportError:
            return "Para reconocer canciones instala shazamio: py -m pip install shazamio."
        pc = bool(re.search(r"\ben (el )?(pc|ordenador|equipo)\b|\bdel (pc|ordenador)\b", c))
        self.say("Escuchando unos segundos.", wait=True)
        self.set_state("listening", "Escuchando la canción…")
        was_on, self.mic_on = self.mic_on, False  # que no transcriba la música como si fueran órdenes
        note = ""
        try:
            audio = MID.record_loopback(SHAZAM_SECS) if pc else None
            if audio is None:
                if pc:
                    note = " (No pude capturar el audio del PC; usé el micrófono.)"
                audio = MID.record_mic(SHAZAM_SECS)
        except Exception as e:
            return f"No he podido grabar audio ({type(e).__name__})."
        finally:
            self.mic_on = was_on
        if MID.level(audio) < 0.003:
            return "No oigo música. Sube el volumen o acerca el micrófono." + note
        self.set_state("thinking", "Reconociendo…")
        try:
            res = MID.recognize(MID.to_wav(audio))
        except Exception as e:
            return f"No he podido consultar el reconocedor ({type(e).__name__}). ¿Hay internet?"
        if not res:
            return "No la he reconocido. Prueba con más volumen o dándome más segundos." + note
        title = f"{res['artist']} - {res['title']}".strip(" -")
        known = TL.find_item(title)
        item = {"title": title, "kind": "canción", "tags": known["tags"] if known else ()}
        self.remember_item(item, "id")
        return f"Es {res['title']}, de {res['artist']}. Di «me gusta» y la apunto, o «ponla» para escucharla.{note}"


    # ------------------------------------------------------------------ atención en el modo estudio (cámara)
    def attention_orders(self, c):
        if re.search(r"(desactiva|apaga|quita|deja de)\w* (el |la )?(control|vigilancia|detector|modo|vigilarme)( de)?( la)?( atenci[oó]n| concentraci[oó]n)?", c) \
                and re.search(r"atenci[oó]n|concentraci[oó]n|vigilarme|vigilancia", c):
            self.data["attention"] = False
            J.save_data(self.data)
            self.attention_stop(speak_log=False)
            return "Vigilancia de atención desactivada. La cámara no se usará en tus sesiones."
        if re.search(r"(activa|enciende|pon|inicia|conecta)\w* (el |la )?(control|vigilancia|detector|modo) (de )?(la )?(atenci[oó]n|concentraci[oó]n)|"
                     r"vig[ií]lame (mientras|cuando) estudi|(controla|vigila|detecta) si (uso|miro|cojo) (el )?m[oó]vil", c):
            self.data["attention"] = True
            J.save_data(self.data)
            extra = self.attention_start() if self.sess else " Empieza una sesión de estudio y la activo."
            return ("Vigilancia de atención activada: uso la cámara solo mientras estudias y no guardo ninguna imagen. "
                    "Te aviso si veo el móvil, si miras a otro lado mucho rato o si te vas." + extra)
        if re.search(r"c[oó]mo voy de (atenci[oó]n|concentraci[oó]n)|(estado|resumen) de (la )?(atenci[oó]n|concentraci[oó]n)|"
                     r"cu[aá]nto me he distra[ií]do|he estado concentrado", c):
            return self.attention_report()
        if re.search(r"recalibra\w* (la )?c[aá]mara|calibra\w* (la )?(atenci[oó]n|vigilancia)", c):
            if not (self.att_mon and self.sess):
                return "La vigilancia solo se calibra dentro de una sesión de estudio con la vigilancia activada."
            self._att_kill()
            self.att_dead = False
            return self._att_spawn() or "Recalibrando: mira a la pantalla con normalidad unos segundos."
        return None

    def attention_title(self):
        return getattr(getattr(self, "persona", None), "title", "jefe") or "jefe"

    def attention_report(self):
        if self.att_mon is not None and self.att_mon.stats()["focus_pct"] is not None:
            return "En esta sesión: " + self.att_mon.summary()
        today = dt.date.today().isoformat()
        rows = [r for r in self.data.get("attention_log", []) if r.get("date") == today and r.get("focus_pct") is not None]
        if not rows:
            return "Hoy no tengo datos de atención. Activa la vigilancia y empieza una sesión de estudio."
        w = sum(r["watched_min"] for r in rows) or 1.0
        pct = sum(r["focus_pct"] * r["watched_min"] for r in rows) / w
        phone = sum(r.get("phone_min", 0) for r in rows)
        return (f"Hoy, en {int(round(w))} minutos vigilados: concentración del {pct:.0f} %"
                + (f" y {phone:.0f} min con el móvil." if phone >= 0.5 else " y casi nada de móvil."))

    def _att_write_ctl(self):
        try:
            with open(ATT_CTL, "w") as f:
                json.dump({"ts": time.time()}, f)
            self.att_ctl_t = time.time()
        except Exception:
            pass

    def _att_spawn(self):
        """Lanza el sensor de cámara. Devuelve un texto de aviso (vacío si todo bien)."""
        if self.att_proc and self.att_proc.poll() is None:
            return ""
        if not ATT_CAM.exists():
            return " No encuentro attention_cam.py en la carpeta de Jarvis."
        if self.tracker_proc and self.tracker_proc.poll() is None:
            return " No puedo vigilar: el seguimiento ocular está usando la cámara. Ciérralo y vuelve a empezar."
        for f in (ATT_LIVE,):
            try:
                f.unlink()
            except Exception:
                pass
        self._att_write_ctl()
        try:
            log = open(ATT_LOG, "w")
            flags = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW
            self.att_proc = subprocess.Popen([sys.executable, str(ATT_CAM)], cwd=str(MX.BASE),
                                             stdout=log, stderr=subprocess.STDOUT, creationflags=flags)
        except Exception as e:
            return f" No he podido arrancar la cámara de atención ({type(e).__name__})."
        return " Vigilancia de atención en marcha: mira a la pantalla con normalidad unos segundos para calibrar."

    def _att_kill(self):
        p, self.att_proc = self.att_proc, None
        if p and p.poll() is None:
            try:
                p.terminate()
            except Exception:
                pass
        for f in (ATT_LIVE, ATT_CTL):
            try:
                f.unlink()
            except Exception:
                pass

    def attention_start(self):
        if not self.data.get("attention"):
            return ""
        if self.att_mon is not None and self.att_proc and self.att_proc.poll() is None:
            return ""
        if self.att_mon is None:
            self.att_mon = AL.AttentionMonitor()
        self.att_dead, self.att_idle_since = False, None
        return self._att_spawn()

    def attention_stop(self, speak_log=True):
        """Apaga la cámara y, si hubo datos suficientes, guarda la sesión. Devuelve el resumen (para decirlo)."""
        self._att_kill()
        mon, self.att_mon, self.att_dead, self.att_idle_since = self.att_mon, None, False, None
        if mon is None:
            return ""
        st = mon.stats()
        if st["focus_pct"] is None or st["watched_s"] < 60:
            return ""
        try:
            subject = (self.sess or {}).get("subject") or self.last_subject or "general"
            log = self.data.setdefault("attention_log", [])
            log.append(mon.to_log(subject, dt.date.today().isoformat()))
            del log[:-300]
            J.save_data(self.data)
        except Exception:
            pass
        return " " + mon.summary() if speak_log else ""

    def attention_sample(self):
        try:
            with open(ATT_LIVE) as f:
                return json.load(f)
        except Exception:
            return None

    def attention_watch(self, s):
        """Se llama cada segundo desde el modo estudio."""
        if self.att_mon is None:
            return
        now = time.time()
        active = s["phase"] == "study" and not s["paused"]
        if now - self.att_ctl_t >= 3 and self.att_proc is not None:
            self._att_write_ctl()
        # cámara apagada en descansos y pausas; se vuelve a encender (y recalibra) al retomar
        if not active:
            self.att_idle_since = self.att_idle_since or now
            if self.att_proc and now - self.att_idle_since >= ATT_IDLE_OFF:
                self._att_kill()
        else:
            self.att_idle_since = None
            if self.att_proc is None and not self.att_dead:
                msg = self._att_spawn()
                if msg.startswith(" No "):
                    self.att_dead = True
                    self.say(msg.strip())
        if self.att_proc is not None and self.att_proc.poll() is not None and not self.att_dead:
            err = (self.attention_sample() or {}).get("error", "")
            self.att_dead, self.att_proc = True, None
            self.say({"camera_busy": "No puedo usar la cámara: otra aplicación la tiene abierta, quizá el seguimiento ocular.",
                      "no_face_during_calibration": "No te he visto durante la calibración; sin cara no puedo vigilar.",
                      "no_face_model": "Falta el archivo face_landmarker.task para la vigilancia."}.get(
                          err, "El sensor de atención se ha parado. Lo dejo desactivado en esta sesión."))
        for ev in self.att_mon.feed(now, self.attention_sample(), active):
            self.attention_alert(ev)

    def attention_alert(self, ev):
        kind = ev["kind"]
        txt = AL.line(kind, ev.get("n", 0), self.attention_title())
        if not txt:
            return
        if kind in ("PHONE", "LOOK_AWAY"):
            self.set_mood("angry", 4)
        self.say(txt)

    # estos tres engancharon el modo estudio de jarvis_study.py
    def study_watch(self, s):
        super().study_watch(s)
        try:
            self.attention_watch(s)
        except Exception:
            pass

    def study_start(self, subject="", focus=False):
        r = super().study_start(subject, focus)
        try:
            if self.sess and self.data.get("attention"):
                r += self.attention_start()
        except Exception:
            pass
        return r

    def study_end(self):
        r = super().study_end()
        try:
            if self.att_mon is not None:
                r += self.attention_stop()
        except Exception:
            pass
        return r

    # ------------------------------------------------------------------ seguimiento ocular
    def tracker_orders(self, c):
        if re.search(r"(activa|enciende|abre|inicia|arranca|lanza)\w* (el )?(modo (asistido|manual)|seguimiento (ocular|de ojos)|"
                     r"control (con|por) (los )?ojos|rastreador de ojos|tracker)", c):
            return self.start_tracker(bool(re.search(r"asistid|manual", c)))
        if re.search(r"(desactiva|apaga|para|det[eé]n|cierra)\w* (el )?(modo (asistido|manual)|seguimiento (ocular|de ojos)|"
                     r"control (con|por) (los )?ojos|rastreador de ojos|tracker)", c):
            return "Seguimiento ocular cerrado." if self.stop_tracker() else "El seguimiento ocular no estaba en marcha."
        return None

    def start_tracker(self, assist):
        if not TRACKER.exists():
            return "No encuentro Tracker_ojos.py en la carpeta de Jarvis."
        self.stop_tracker()
        args = [sys.executable, str(TRACKER)] + (["--assist"] if assist else [])
        try:
            self.tracker_proc = subprocess.Popen(args, cwd=str(MX.BASE))
        except Exception as e:
            return f"No he podido arrancar el seguimiento ocular ({type(e).__name__})."
        return ("Seguimiento ocular en modo asistido: usa el ratón con normalidad; aprendo dónde miras y corrijo el tracker. "
                "Pulsa M en su ventana para pasar al control con la mirada."
                if assist else "Seguimiento ocular en marcha. Si no está calibrado, pulsa C en su ventana.")

    def stop_tracker(self):
        p, self.tracker_proc = self.tracker_proc, None
        if p and p.poll() is None:
            try:
                p.terminate()
                return True
            except Exception:
                return False
        return False


if __name__ == "__main__":
    if MX.already_running():
        raise SystemExit("Jarvis ya está abierto (mira la bandeja del sistema).")
    JarvisExtra().mainloop()
