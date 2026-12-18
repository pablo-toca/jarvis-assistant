"""
max_logic.py - lógica pura de Jarvis Max (sin ventana, audio ni red). Pruebas: py -m pytest -q
"""
import ast
import datetime as dt
import json
import re
import shutil
from pathlib import Path

from study_logic import MESES, norm

# ----------------------------------------------------------------------------
# Idioma
# ----------------------------------------------------------------------------
_EN_WORDS = set("the is are was you your and of to it that this in for with have has can what how not be do "
                "does will would i we they on at my me please about from or if so here there".split())
_ES_WORDS = set("el la los las es son que de del y en un una por para con no se lo su mi tu como pero mas "
                "he ha has tienes hoy te al".split())


def detect_lang(text):
    words = re.findall(r"[a-z]+", norm(text))
    en = sum(w in _EN_WORDS for w in words)
    es = sum(w in _ES_WORDS for w in words) + 2 * len(re.findall(r"[ñ¿¡áéíóú]", text.lower()))
    return "en" if en > es else "es"


def lang_switch(c):
    """'habla en inglés' -> 'en'; 'speak spanish' -> 'es'; si no es una orden de idioma, None."""
    t = norm(c).strip(" .!?")
    pre = (r"(?:jarvis )?(?:please )?(?:habla(?:me)?|cambia|pasa|ponte|speak|switch|talk|change)"
           r"(?: (?:en|a|al|to|in))?(?: (?:modo|idioma))? ")
    if re.fullmatch(pre + r"(?:ingles|english)", t) or t in ("modo ingles", "english mode"):
        return "en"
    if re.fullmatch(pre + r"(?:espanol|castellano|spanish)", t) or t in ("modo espanol", "spanish mode"):
        return "es"
    return None


_EN_COMMANDS = [
    (r"(?:yes|yeah|yep|sure|do it|go ahead)", "sí"),
    (r"(?:no|nope|don'?t)", "no"),
    (r"(?:cancel|never ?mind|forget it)", "cancela"),
    (r"(?:stop|be quiet|shut up|quiet)", "silencio"),
    (r"(?:feynman mode|let me explain|i(?:'ll| will| want to) explain)(?: about| on| to you)? (.+)", r"modo feynman de \1"),
    (r"(?:start|begin) studying (.+)", r"empieza a estudiar \1"),
    (r"(?:give me|make me|create) a (?:test|quiz)(?: about| on)? (.+)", r"hazme un test de \1"),
    (r"(?:summarize|summarise|give me a summary of) (?!.*clipboard)(.+)", r"resume \1"),
    (r"(?:open) (.+)", r"abre \1"),
    (r"(?:what time is it|what'?s the time)", "qué hora es"),
    (r"(?:what'?s the weather(?: like)?)", "qué tiempo hace"),
    (r"(?:good morning)", "buenos días"),
    (r"(?:how much have i studied)(.*)", r"cuánto he estudiado\1"),
    (r"(?:i'?m done studying|end (?:the )?study session)", "termina la sesión"),
    (r"(?:read this(?: to me)?)", "léeme esto"),
]


def english_to_command(c):
    """Traduce las órdenes fijas más habituales; el resto lo entiende la IA tal cual."""
    t = c.lower().strip(" .,!?")
    for pat, rep in _EN_COMMANDS:
        m = re.fullmatch(pat, t)
        if m:
            return m.expand(rep)
    return c


def feynman_in_english(c):
    """'modo feynman en inglés de la fft' -> 'modo feynman de la fft' (o None)."""
    if "feynman" not in c or not re.search(r"\b(?:en ingl[eé]s|in english)\b", c):
        return None
    return re.sub(r"\s*\b(?:en ingl[eé]s|in english)\b", "", c).strip()


DONE_RE = re.compile(r"\s*\b(?:he terminado|ya he terminado|ya est[aá]|fin de la explicaci[oó]n|"
                     r"i'?m done|i am done|that'?s it|that is all)[\s.!]*$", re.I)


# ----------------------------------------------------------------------------
# Archivos
# ----------------------------------------------------------------------------
KINDS = {
    "pdf": {".pdf"},
    "word": {".doc", ".docx"},
    "excel": {".xls", ".xlsx", ".csv"},
    "presentacion": {".ppt", ".pptx"},
    "powerpoint": {".ppt", ".pptx"},
    "foto": {".jpg", ".jpeg", ".png", ".heic", ".webp"},
    "imagen": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg"},
    "video": {".mp4", ".mkv", ".mov", ".avi"},
}
GROUPS = {
    "PDF": {".pdf"},
    "Documentos": {".doc", ".docx", ".txt", ".md", ".odt", ".rtf"},
    "Hojas de cálculo": {".xls", ".xlsx", ".csv", ".ods"},
    "Presentaciones": {".ppt", ".pptx"},
    "Imágenes": KINDS["imagen"] | {".heic"},
    "Vídeos": KINDS["video"],
    "Audio": {".mp3", ".wav", ".flac", ".m4a"},
    "Comprimidos": {".zip", ".rar", ".7z"},
}
_FILE_STOP = set("busca buscame encuentra el la los las un una de del mi mis que con sobre en archivo archivos "
                 "documento documentos carpeta pdf word excel presentacion powerpoint foto imagen video "
                 "descargas escritorio documentos hoy ayer esta semana mes".split()) | {norm(m) for m in MESES}


def parse_file_query(c, today=None):
    """'busca el pdf de la factura de octubre' -> palabras, extensiones, rango de fechas y carpeta."""
    today = today or dt.date.today()
    t = norm(c)
    exts = next((v for k, v in KINDS.items() if re.search(rf"\b{k}s?\b", t)), None)
    start = end = None
    month = None
    if re.search(r"\bhoy\b", t):
        start = end = today
    elif re.search(r"\bayer\b", t):
        start = end = today - dt.timedelta(days=1)
    elif "esta semana" in t:
        start, end = today - dt.timedelta(days=today.weekday()), today
    else:
        for i, m in enumerate(MESES, 1):
            if re.search(rf"\b{m}\b", t):
                year = today.year if i <= today.month else today.year - 1
                start = dt.date(year, i, 1)
                end = (dt.date(year + 1, 1, 1) if i == 12 else dt.date(year, i + 1, 1)) - dt.timedelta(days=1)
                month = m
                break
    where = next((w for w in ("descargas", "escritorio", "documentos") if re.search(rf"\b(?:en|de) (?:mis |el )?{w}\b", t)), None)
    words = [w for w in re.findall(r"[a-z0-9]+", t) if len(w) > 2 and w not in _FILE_STOP]
    return {"words": words, "exts": exts, "start": start, "end": end, "month": month, "where": where}


def match_files(files, q, limit=5):
    """files: [(Path, mtime)]. El mes puede venir de la fecha del archivo O de su nombre."""
    out = []
    for p, mtime in files:
        name = norm(p.stem)
        if q["exts"] and p.suffix.lower() not in q["exts"]:
            continue
        if q["start"]:
            d = dt.date.fromtimestamp(mtime)
            if not (q["start"] <= d <= q["end"] or (q["month"] and q["month"] in name)):
                continue
        hits = sum(w in name for w in q["words"])
        if q["words"] and not hits:
            continue
        out.append((hits, mtime, p))
    out.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [p for _, _, p in out[:limit]]


def safe_folder_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip(" .")
    if not name or name.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", "COM1", "LPT1"}:
        return "Ordenado"
    return name[:60]


def unique_dest(dest):
    """Nunca se sobrescribe: informe.pdf -> informe (2).pdf."""
    dest = Path(dest)
    n, out = 2, dest
    while out.exists():
        out = dest.with_name(f"{dest.stem} ({n}){dest.suffix}")
        n += 1
    return out


def organize_plan(folder):
    """[(origen, destino)] agrupando por tipo. Ignora carpetas, accesos directos, ocultos y código."""
    plan = []
    for p in sorted(Path(folder).iterdir()):
        if not p.is_file() or p.name.startswith((".", "~$")):
            continue
        group = next((g for g, exts in GROUPS.items() if p.suffix.lower() in exts), None)
        if group:
            plan.append((p, Path(folder) / group / p.name))
    return plan


def move_files(plan):
    """Mueve sin sobrescribir. Devuelve [(origen, destino_real)] para poder deshacer."""
    done = []
    for src, dst in plan:
        try:
            dst = unique_dest(dst)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            done.append((str(src), str(dst)))
        except OSError:
            continue  # archivo en uso o sin permiso: se deja donde está
    return done


def undo_moves(done):
    n = 0
    for src, dst in reversed(done):
        try:
            if Path(dst).exists():
                shutil.move(dst, str(unique_dest(src)))
                n += 1
        except OSError:
            continue
    return n


# ----------------------------------------------------------------------------
# Agente con herramientas
# ----------------------------------------------------------------------------
TOOLS = {
    # nombre: (argumentos, descripción, requiere confirmación)
    "open_app": (["name"], "abre una aplicación instalada", False),
    "open_url": (["url"], "abre una web https", False),
    "close_app": (["name"], "cierra una aplicación", True),
    "find_files": (["query"], "busca archivos del usuario", False),
    "organize": (["folder"], "ordena por tipo: descargas, escritorio o documentos", True),
    "move_today": (["folder_name"], "mueve las descargas de hoy a una carpeta", True),
    "window": (["app", "position"], "coloca una ventana: izquierda, derecha o maximizada", False),
    "type_text": (["text"], "escribe texto donde está el cursor", True),
    "web_answer": (["query"], "busca en internet y resume con fuentes", False),
    "timer": (["minutes"], "pone un temporizador", False),
    "add_task": (["text"], "apunta una tarea pendiente", False),
    "study": (["subject"], "empieza una sesión de estudio", False),
    "command": (["text"], "ejecuta una orden normal de Jarvis en español (tiempo, correo, Moodle, música...)", False),
}
AGENT_SCHEMA = {
    "type": "object",
    "properties": {"actions": {"type": "array", "items": {
        "type": "object",
        "properties": {"tool": {"type": "string", "enum": list(TOOLS)}, "args": {"type": "object"}},
        "required": ["tool", "args"]}}},
    "required": ["actions"],
}
_ACTION = (r"(?:abre|cierra|busca|encuentra|mueve|organiza|ordena|prepara(?:me)?|pon(?:me)?|coloca|escribe|apunta|"
           r"anota|empieza|arranca|lanza|open|close|find|move|organi[sz]e|prepare|set up|put|start|type|search)")


def looks_like_action(text):
    """Solo se consulta al agente si parece una orden; la charla normal no paga esa espera."""
    t = norm(text).strip(" .,!?")
    t = re.sub(r"^(?:(?:por favor|please|oye|puedes|podrias|can you|could you|quiero que|necesito que)\s+)+", "", t)
    return bool(re.match(_ACTION, t) or re.match(r"(?:abras|cierres|busques|muevas|organices|prepares|pongas)\b", t))


def is_compound(c):
    return len(re.findall(rf"(?:^|\by\s+|,\s*|\band\s+|\bluego\s+){_ACTION}\b", norm(c))) >= 2


def parse_plan(raw, max_actions=6):
    """Valida la salida del modelo: solo herramientas conocidas con argumentos de texto o número."""
    try:
        a, b = raw.find("{"), raw.rfind("}")
        items = json.loads(raw[a:b + 1])["actions"]
    except Exception:
        return []
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict) or it.get("tool") not in TOOLS or not isinstance(it.get("args"), dict):
            continue
        keys = TOOLS[it["tool"]][0]
        args = {k: str(it["args"].get(k, "")).strip()[:500] for k in keys}
        if not all(args.values()):
            continue
        if it["tool"] == "open_url" and not args["url"].lower().startswith("https://"):
            continue
        out.append((it["tool"], args))
    return out[:max_actions]


RISKY_COMMAND = re.compile(r"\b(cierra|apaga|bloquea|borra|elimina|olvida|quita|mueve|escribe|pega)\b")


def needs_confirm(plan):
    return any(TOOLS[t][2] or (t == "command" and RISKY_COMMAND.search(norm(a["text"]))) for t, a in plan)


def describe_plan(plan):
    names = {"open_app": "abrir {name}", "open_url": "abrir {url}", "close_app": "cerrar {name}",
             "find_files": "buscar {query}", "organize": "ordenar {folder}",
             "move_today": "mover las descargas de hoy a {folder_name}", "window": "poner {app} a la {position}",
             "type_text": "escribir «{text}»", "web_answer": "consultar en internet {query}",
             "timer": "temporizador de {minutes} minutos", "add_task": "apuntar {text}",
             "study": "empezar a estudiar {subject}", "command": "{text}"}
    return "; ".join(names[t].format(**a) for t, a in plan)


# ----------------------------------------------------------------------------
# Plugins
# ----------------------------------------------------------------------------
ALLOWED_IMPORTS = {"math", "random", "datetime", "re", "json", "time", "statistics", "string", "collections"}
BANNED_NAMES = {"eval", "exec", "compile", "open", "input", "__import__", "getattr", "setattr", "delattr",
                "globals", "locals", "vars", "breakpoint", "help", "exit", "quit", "memoryview"}
BANNED_ATTRS = {"os", "sys", "builtins", "subprocess", "codecs", "modules", "system", "popen", "format", "format_map"}


def check_plugin(code):
    """Devuelve la lista de problemas (vacía = pasa el filtro). NO es un sandbox completo."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return [f"error de sintaxis en la línea {e.lineno}"]
    bad = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            bad |= {f"import {a.name}" for a in n.names if a.name not in ALLOWED_IMPORTS}
        elif isinstance(n, ast.ImportFrom):
            if n.module not in ALLOWED_IMPORTS or any(a.name in BANNED_ATTRS or a.name.startswith("_") or a.name == "*"
                                                      for a in n.names):
                bad.add(f"from {n.module} import")
        elif isinstance(n, ast.Name) and (n.id in BANNED_NAMES or n.id.startswith("__")):
            bad.add(n.id)
        elif isinstance(n, ast.Attribute) and (n.attr.startswith("_") or n.attr in BANNED_ATTRS):
            bad.add("." + n.attr)
        elif isinstance(n, (ast.While, ast.ClassDef, ast.Global, ast.AsyncFunctionDef)):
            bad.add(type(n).__name__)  # un while infinito colgaría a Jarvis
    funcs = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    names = {t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    if "run" not in funcs:
        bad.add("falta la función run")
    if "TRIGGERS" not in names:
        bad.add("falta TRIGGERS")
    return sorted(bad)


# ----------------------------------------------------------------------------
# Ventanas
# ----------------------------------------------------------------------------
def parse_window_orders(c):
    """'pon chrome a la izquierda y vs code a la derecha' -> [('chrome','left'), ('vs code','right')]."""
    pos = {"izquierda": "left", "derecha": "right", "left": "left", "right": "right"}
    pat = r"(?:(?:pon|coloca|mueve|put|y|and|,)\s+)+(.+?)\s+(?:a la|on the|to the)\s+(izquierda|derecha|left|right)"
    return [(re.sub(r"^(?:el|la|the)\s+", "", a.strip()), pos[p]) for a, p in re.findall(pat, c)]
