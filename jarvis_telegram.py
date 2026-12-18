"""
JARVIS TELEGRAM - mando a distancia desde el móvil para JarvisMax
----------------------------------------------------------------
Configuración (una vez, en PowerShell; mejor variables de entorno que escribirlo en max_config.json):
    setx JARVIS_TG_TOKEN "tu_token_de_botfather"
    setx JARVIS_TG_CHAT_ID "tu_id_numerico"

Opcionales:
    setx JARVIS_TG_ALLOW_ALL "1"      # permite también las órdenes bloqueadas por seguridad
    setx JARVIS_TG_DENY "plugin|instala|teclea"   # tu propia lista de órdenes bloqueadas (expresión regular)

Ejecutar (en lugar de jarvis_max.py; ahora incluye también jarvis_extra.py):
    py jarvis_telegram.py

Qué corrige respecto a la versión anterior
  * Las preguntas a la IA ya llegan al móvil (antes llegaba "Hecho, jefe." y el PC hablaba solo en casa).
  * Desde el móvil el PC no habla: la respuesta se captura y se manda por Telegram.
  * Comprueba también el remitente (from.id), no solo el chat.
  * Bloquea por defecto órdenes delicadas (plugins, teclear, mover/borrar archivos...).
  * Avisa en el chat de Jarvis si el token es incorrecto o si hay otro Jarvis usando el mismo bot.
  * Responde a /start y /ayuda, y acepta "/captura" como "captura".
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from jarvis_extra import JarvisExtra

TG_TOKEN = os.getenv("JARVIS_TG_TOKEN", "").strip()
TG_CHAT_ID = str(os.getenv("JARVIS_TG_CHAT_ID", "")).strip()
ALLOW_ALL = os.getenv("JARVIS_TG_ALLOW_ALL", "0") == "1"
DENY_RE = re.compile(os.getenv("JARVIS_TG_DENY", r"plugin|instala|teclea|escribe|dicta|\bpega\b|mueve|organiza|"
                                                  r"borra|elimina|contrase|pulsa|presiona|aprieta|seguimiento|tracker|"
                                                  r"vigilancia|vig[ií]lame|control de atenci|c[aá]mara"), re.I)
HELP = ("Jarvis a distancia. Escríbeme cualquier orden como si hablaras con él: «captura», «bloquea el "
        "ordenador», «qué tengo mañana», «cuánto he estudiado hoy»…\n"
        "Desde aquí el PC no habla: te contesto por este chat.")


class JarvisTelegram(JarvisExtra):
    def __init__(self):
        self._tg_local = threading.local()  # solo el hilo de Telegram captura la voz
        super().__init__()

    # ------------------------------------------------------------ arranque
    def start_background(self):
        super().start_background()
        # Si aún no están en variables de entorno, intenta leerlos de max_config.json
        mcfg = getattr(self, "mcfg", {}) or {}
        token = TG_TOKEN or mcfg.get("telegram_token", "")
        chat_id = TG_CHAT_ID or str(mcfg.get("telegram_chat_id", ""))
        if token and chat_id:
            threading.Thread(target=self.tg_loop, args=(token, chat_id), daemon=True).start()
            self.write("Sistema", "Mando de Telegram activo.")
        else:
            self.write("Sistema", "Telegram sin configurar (faltan JARVIS_TG_TOKEN y JARVIS_TG_CHAT_ID).")

    # --------------------------------------- la voz del PC se calla en turnos remotos
    def enqueue_tts(self, text, ev=None, *a, **k):
        buf = getattr(self._tg_local, "buf", None)
        if buf is not None:  # este hilo está atendiendo una orden de Telegram
            t = re.sub(r"[*_#`]", "", text or "").strip()
            if t:
                buf.append(t)
            if ev:
                ev.set()
            return None
        return super().enqueue_tts(text, ev, *a, **k)

    # ------------------------------------------------------------ API
    def _tg_api(self, token, method, data=None, timeout=35):
        url = f"https://api.telegram.org/bot{token}/{method}"
        body = urllib.parse.urlencode(data).encode("utf-8") if data else None
        req = urllib.request.Request(url, data=body)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def _tg_send_text(self, token, chat_id, text):
        # Telegram limita los mensajes a 4096 caracteres
        for i in range(0, len(text), 4000):
            self._tg_api(token, "sendMessage", {"chat_id": chat_id, "text": text[i:i + 4000]})

    def _tg_send_photo(self, token, chat_id, photo_path, caption=""):
        boundary = f"----JarvisBoundary{time.time_ns()}"
        raw = Path(photo_path).read_bytes()
        parts = [
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat_id}\r\n".encode(),
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"caption\"\r\n\r\n{caption}\r\n".encode(),
            (f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"{Path(photo_path).name}\"\r\n"
             "Content-Type: image/png\r\n\r\n").encode() + raw + b"\r\n",
            f"--{boundary}--\r\n".encode(),
        ]
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendPhoto",
            data=b"".join(parts),
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))

    # ------------------------------------------------------------ órdenes
    def _tg_execute(self, token, chat_id, text):
        self.write("Tú (Telegram)", text)
        low = text.lower().strip()

        if low.startswith("/"):  # comandos de Telegram: /start, /ayuda, /captura...
            cmd = low.split()[0].split("@")[0]
            if cmd in ("/start", "/ayuda", "/help"):
                self._tg_send_text(token, chat_id, HELP)
                return
            text = low = low[1:]

        if not ALLOW_ALL and DENY_RE.search(low):
            self.write("Sistema", f"Orden bloqueada desde Telegram: {text}")
            self._tg_send_text(token, chat_id, "Esa orden está bloqueada por seguridad desde el móvil. "
                                               "Hazla desde el PC (o define JARVIS_TG_ALLOW_ALL=1).")
            return

        # Caso especial: si pides una captura, la hace y te manda la foto al móvil
        if re.search(r"(captura|pantallazo|screenshot)", low) and not re.search(r"en (?:mi |la )?pantalla", low):
            reply = self.screenshot()
            pics = Path(os.environ.get("USERPROFILE", ".")) / "Pictures"
            latest = max(pics.glob("Jarvis_*.png"), key=lambda p: p.stat().st_mtime, default=None)
            if latest and latest.exists():
                self._tg_send_photo(token, chat_id, latest, caption=reply)
                self.write("Jarvis", reply)
                return

        # Cualquier otra orden pasa por todo el cerebro de JarvisMax, pero con la voz del PC silenciada
        self._tg_local.buf = []
        try:
            reply = self.process(text)
            spoken = " ".join(self._tg_local.buf)
        except Exception as e:
            reply, spoken = f"Ha ocurrido un error: {e}", ""
        finally:
            self._tg_local.buf = None
        out = (reply or spoken or "").strip()
        if out:
            try:  # personalidad Stark si está activa
                out = self.persona.rewrite(out, getattr(self, "turn_lang", "es") or "es")
            except Exception:
                pass
            self.write("Jarvis", out)
            self._tg_send_text(token, chat_id, out)
        else:
            self._tg_send_text(token, chat_id, "Hecho, jefe.")

    # ------------------------------------------------------------ bucle
    def tg_loop(self, token, allowed_chat_id):
        offset, fails = 0, 0
        try:  # descarta lo acumulado mientras el PC estaba apagado (offset -1 = solo el último)
            old = self._tg_api(token, "getUpdates", {"offset": -1, "timeout": 0}, timeout=10).get("result", [])
            if old:
                offset = old[-1]["update_id"] + 1
        except Exception:
            pass

        while self.running:
            try:
                res = self._tg_api(token, "getUpdates", {"offset": offset, "timeout": 25,
                                                         "allowed_updates": json.dumps(["message"])}, timeout=35)
                fails = 0
                for upd in res.get("result", []):
                    offset = upd["update_id"] + 1
                    msg = upd.get("message") or {}
                    chat_id = str((msg.get("chat") or {}).get("id", ""))
                    from_id = str((msg.get("from") or {}).get("id", ""))
                    text = (msg.get("text") or "").strip()
                    # Filtro de seguridad: solo tu chat Y tu usuario
                    if not text or chat_id != allowed_chat_id or from_id != allowed_chat_id:
                        continue
                    try:
                        self._tg_execute(token, chat_id, text)
                    except Exception as e:
                        self.write("Sistema", f"Telegram: error al atender la orden ({e})")
            except urllib.error.HTTPError as e:
                if e.code == 401:
                    self.write("Sistema", "Telegram: el token es incorrecto. Revisa JARVIS_TG_TOKEN.")
                    return
                if e.code == 409:
                    self.write("Sistema", "Telegram: otro Jarvis está usando este bot. Cierra el otro.")
                fails += 1
                time.sleep(min(30, 3 * fails))
            except Exception:
                fails += 1
                if fails == 5:
                    self.write("Sistema", "Telegram: sin conexión, sigo reintentando.")
                time.sleep(min(30, 3 * fails))


if __name__ == "__main__":
    from jarvis_max import already_running
    if already_running():
        raise SystemExit("Jarvis ya está abierto (mira la bandeja del sistema).")
    JarvisTelegram().mainloop()
