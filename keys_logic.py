"""
KEYS LOGIC - "pulsa control c", "pulsa flecha abajo tres veces", "pulsa f11" -> teclas de pyautogui.
Sin dependencias: solo traduce el español a nombres de tecla y decide qué combinaciones piden confirmación.
"""
import re

KEYMAP = {
    "control": "ctrl", "ctrl": "ctrl", "alt": "alt", "mayusculas": "shift", "mayúsculas": "shift", "shift": "shift",
    "windows": "win", "ventana": "win", "win": "win", "super": "win", "inicio": "home",
    "enter": "enter", "intro": "enter", "entrar": "enter", "retorno": "enter",
    "espacio": "space", "tabulador": "tab", "tab": "tab", "escape": "esc", "esc": "esc",
    "retroceso": "backspace", "borrar": "backspace", "suprimir": "delete", "supr": "delete", "delete": "delete",
    "arriba": "up", "abajo": "down", "izquierda": "left", "derecha": "right",
    "fin": "end", "repag": "pageup", "avpag": "pagedown",
    "mas": "+", "más": "+", "punto": ".", "coma": ",", "menos": "-",
}
_LETTERS = set("abcdefghijklmnopqrstuvwxyz0123456789")
_COUNT = {"una": 1, "un": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
          "nueve": 9, "diez": 10}
MAX_REPEAT = 20

# Combinaciones que nunca se envían, y las que piden confirmación
REFUSED = [{"ctrl", "alt", "delete"}]
CONFIRM = [{"alt", "f4"}]


def _clean(phrase):
    t = phrase.lower().strip(" .,¿?¡!")
    t = re.sub(r"\b(la|el|las|los|tecla|teclas|por favor|ahora)\b", " ", t)
    t = re.sub(r"\b(flecha|cursor)\b", " ", t)
    t = re.sub(r"\b(hacia)\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def parse(c):
    """'pulsa control c' -> (['ctrl','c'], 1). Devuelve None si no es una orden de teclas, o (None, motivo) si no se entiende."""
    m = re.match(r"(?:pulsa|presiona|aprieta|toca|pulsame|púlsame)\s+(.+)$", c.strip())
    if not m:
        return None
    rest = m.group(1)
    count = 1
    mc = re.search(r"\b(\d+|una|un|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)\s+veces?\b", rest)
    if mc:
        tok = mc.group(1)
        count = int(tok) if tok.isdigit() else _COUNT[tok]
        rest = rest[:mc.start()] + rest[mc.end():]
    if count > MAX_REPEAT or count < 1:
        return None, f"Como mucho {MAX_REPEAT} veces seguidas."
    rest = _clean(rest)
    rest = re.sub(r"\s*\+\s*", " ", rest)
    rest = re.sub(r"\b(y|mas|más)\b", " ", rest) if re.search(r"\b(control|ctrl|alt|windows|mayusculas|mayúsculas|shift)\b", rest) else rest
    tokens = [t for t in rest.split() if t]
    keys = []
    for t in tokens:
        if t in KEYMAP:
            keys.append(KEYMAP[t])
        elif re.fullmatch(r"f([1-9]|1[0-2])", t):
            keys.append(t)
        elif len(t) == 1 and t in _LETTERS:
            keys.append(t)
        else:
            return None, f"No sé qué tecla es «{t}»."
    if not keys:
        return None, "No he entendido qué tecla pulsar."
    if len(keys) > 4:
        return None, "Demasiadas teclas a la vez."
    return keys, count


def verdict(keys):
    """'ok' | 'confirm' | 'refuse'"""
    s = set(keys)
    if any(r <= s for r in REFUSED):
        return "refuse"
    if any(r <= s for r in CONFIRM):
        return "confirm"
    return "ok"
