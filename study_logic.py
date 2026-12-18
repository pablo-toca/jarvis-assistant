"""
study_logic.py - lógica pura de Jarvis Study (sin tkinter, audio ni red).
Está separada para poder probarla con pytest:  py -m pytest -q
"""
import datetime as dt
import json
import math
import random
import re
import unicodedata
from array import array
from collections import defaultdict
from pathlib import Path

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MASTERED_DAYS = 60
LEGACY_INTERVALS = {1: 1, 2: 2, 3: 4, 4: 8, 5: 16}


def norm(s):
    return unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode()


# ----------------------------------------------------------------------------
# Fechas en español ("el 20 de diciembre", "20/12", "mañana", "el viernes")
# ----------------------------------------------------------------------------
_MES_N = {norm(m): i + 1 for i, m in enumerate(MESES)}
_MES_N["setiembre"] = 9
_DIA_N = {norm(d): i for i, d in enumerate(DIAS)}


def _safe_date(y, m, d):
    try:
        return dt.date(y, m, d)
    except ValueError:
        return None


def parse_date_es(text, today=None):
    today = today or dt.date.today()
    t = norm(text)
    if re.search(r"\bpasado manana\b", t):
        return today + dt.timedelta(days=2)
    if re.search(r"\bmanana\b", t):
        return today + dt.timedelta(days=1)
    if re.search(r"\bhoy\b", t):
        return today

    m = re.search(r"\b(\d{1,2})\s+de\s+(" + "|".join(_MES_N) + r")(?:\s+(?:de|del)\s+(\d{4}))?\b", t)
    if m:
        day, mon, year = int(m.group(1)), _MES_N[m.group(2)], m.group(3)
        d = _safe_date(int(year) if year else today.year, mon, day)
        if d and not year and d < today:
            d = _safe_date(today.year + 1, mon, day)
        return d

    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", t)
    if m:
        day, mon, year = int(m.group(1)), int(m.group(2)), m.group(3)
        y = int(year) + (2000 if year and len(year) == 2 else 0) if year else today.year
        d = _safe_date(y, mon, day)
        if d and not year and d < today:
            d = _safe_date(today.year + 1, mon, day)
        return d

    m = re.search(r"\b(" + "|".join(_DIA_N) + r")\b", t)
    if m:
        delta = (_DIA_N[m.group(1)] - today.weekday()) % 7 or 7
        return today + dt.timedelta(days=delta)

    m = re.search(r"\bel\s+(\d{1,2})\b", t)
    if m:
        day = int(m.group(1))
        d = _safe_date(today.year, today.month, day)
        if d and d < today:
            y, mo = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
            d = _safe_date(y, mo, day)
        return d
    return None


def parse_exam_add(c, today=None):
    """'el examen de señales es el 20 de diciembre' -> ('señales', date)."""
    m = re.search(r"\b(?:examen|parcial|control|final|prueba)\s+(?:de|del|sobre)\s+(.+?)"
                  r"(?:\s+(?:es|ser[aá]|cae|tengo|el|para|este|esta|ma[ñn]ana|pasado|hoy)\b|\s*$)", c)
    if not m:
        return None
    subj = m.group(1).strip(" ,.")
    d = parse_date_es(c[m.end(1):], today)
    if not subj or not d:
        return None
    return subj, d


def days_phrase(d, today=None):
    n = (d - (today or dt.date.today())).days
    if n < 0:
        return f"hace {-n} día{'s' if n != -1 else ''}"
    if n == 0:
        return "hoy"
    if n == 1:
        return "mañana"
    return f"dentro de {n} días"


# ----------------------------------------------------------------------------
# Estadísticas
# ----------------------------------------------------------------------------
_NOT_SUBJECT = {"estudio", "estudiado", "hoy", "semana", "tiempo", "total", "todo", "ayer", "estudiar"}


def parse_stats_query(c):
    """'cuánto he estudiado de señales esta semana' -> (True, 'señales')."""
    week = "semana" in c
    t = re.sub(r"\b(hoy|esta semana|la semana|semana|ayer)\b", " ", c)
    t = re.sub(r"\s+(?:de|del|en|sobre)\s*$", "", t.strip())  # conector que queda colgando
    m =re.search(r"\b(?:de|sobre|en)\s+(?!la\b|los\b|las\b|el\b)([a-zñáéíóú ]+?)\s*$", t)
    subject = m.group(1).strip() if m else ""
    if norm(subject) in _NOT_SUBJECT:
        subject = ""
    return week, subject


def summarize_tests(tests, today=None, days=60):
    """Resumen por asignatura: {subject: (media %, nº tests, último %)}."""
    today = today or dt.date.today()
    start = (today - dt.timedelta(days=days)).isoformat()
    by = defaultdict(list)
    for t in tests:
        if t.get("review") or not t.get("total") or t["date"] < start:
            continue
        by[t["subject"]].append(100.0 * t["score"] / t["total"])
    return {s: (sum(v) / len(v), len(v), v[-1]) for s, v in by.items()}


# ----------------------------------------------------------------------------
# Repaso espaciado (SM-2 simplificado)
# ----------------------------------------------------------------------------
def sm2_update(card, ok, today=None):
    """Actualiza la tarjeta y devuelve True si ya está dominada (se puede retirar)."""
    today = today or dt.date.today()
    box = card.get("box", 1)
    ef = float(card.get("ef", 2.5))
    reps = int(card.get("reps", max(0, box - 1)))
    interval = int(card.get("interval", LEGACY_INTERVALS.get(box, 1)))
    if ok:
        reps += 1
        interval = 1 if reps == 1 else 3 if reps == 2 else max(1, round(interval * ef))
    else:
        reps, interval, ef = 0, 1, max(1.3, ef - 0.2)
    card.update(ef=round(ef, 2), reps=reps, interval=interval,
                due=(today + dt.timedelta(days=interval)).isoformat())
    return bool(ok and interval >= MASTERED_DAYS)


def new_card(q, subject, today=None):
    today = today or dt.date.today()
    return {"id": str(random.getrandbits(48)), "subject": subject, "q": q["q"], "options": q["options"],
            "answer": q["answer"], "explanation": q.get("explanation", ""), "ef": 2.5, "reps": 0,
            "interval": 1, "due": (today + dt.timedelta(days=1)).isoformat()}


def cards_to_tsv(cards):
    """Texto tabulado (anverso<TAB>reverso<TAB>etiqueta) que Anki importa directamente."""
    def clean(s):
        return re.sub(r"\s+", " ", str(s)).replace("\t", " ").strip()
    lines = []
    for c in cards:
        front = clean(c["q"]) + "<br>" + "<br>".join(f"{'ABCD'[i]}) {clean(o)}" for i, o in enumerate(c["options"]))
        back = f"{'ABCD'[c['answer']]}) {clean(c['options'][c['answer']])}"
        if c.get("explanation"):
            back += "<br>" + clean(c["explanation"])
        lines.append(f"{front}\t{back}\t{clean(c.get('subject', '')).replace(' ', '_')}")
    return "\n".join(lines) + ("\n" if lines else "")


# ----------------------------------------------------------------------------
# Plan de estudio
# ----------------------------------------------------------------------------
def allocate_blocks(weights, n):
    """Reparte n bloques entre etiquetas según su peso (método del mayor resto)."""
    tot = sum(w for w in weights.values() if w > 0)
    if not weights or tot <= 0 or n <= 0:
        return {}
    raw = {k: n * w / tot for k, w in weights.items() if w > 0}
    out = {k: int(v) for k, v in raw.items()}
    left = n - sum(out.values())
    for k in sorted(raw, key=lambda k: (raw[k] - out[k], raw[k]), reverse=True)[:left]:
        out[k] += 1
    return {k: v for k, v in out.items() if v > 0}


def plan_days(items, today=None, per_day=4, days=7, horizon=21):
    """items: [{'label', 'date', 'kind'}]. Devuelve [(fecha, {etiqueta: bloques})]."""
    today = today or dt.date.today()
    out = []
    for i in range(days):
        day = today + dt.timedelta(days=i)
        w = defaultdict(float)
        for it in items:
            left = (it["date"] - day).days
            if left < 0 or left > horizon:
                continue
            w[it["label"]] += (3.0 if it.get("kind") == "exam" else 2.0) / (left + 1)
        alloc = allocate_blocks(dict(w), per_day)
        if alloc:
            out.append((day, alloc))
    return out


# ----------------------------------------------------------------------------
# Test generado por IA
# ----------------------------------------------------------------------------
QUIZ_SCHEMA = {
    "type": "object",
    "properties": {"questions": {"type": "array", "items": {
        "type": "object",
        "properties": {"q": {"type": "string"},
                       "options": {"type": "array", "items": {"type": "string"}},
                       "answer": {"type": "integer"},
                       "explanation": {"type": "string"}},
        "required": ["q", "options", "answer", "explanation"]}}},
    "required": ["questions"],
}


def parse_quiz(raw):
    raw = re.sub(r"```(?:json)?", "", raw)
    a, b = raw.find("["), raw.rfind("]")
    if a < 0 or b <= a:
        return []
    try:
        data = json.loads(raw[a:b + 1])
    except Exception:
        return []
    out = []
    for q in data:
        try:
            opts = [str(o).strip() for o in q["options"]][:4]
            ans = q["answer"]
            if isinstance(ans, str):
                ans = "ABCD".index(ans.strip().upper()[:1]) if ans.strip()[:1].upper() in "ABCD" else int(ans)
            ans = int(ans)
            if len(opts) != 4 or not 0 <= ans < 4 or not str(q["q"]).strip():
                continue
            correct = opts[ans]
            random.shuffle(opts)  # los modelos suelen poner la correcta siempre en el mismo sitio
            out.append({"q": str(q["q"]).strip(), "options": opts, "answer": opts.index(correct),
                        "explanation": str(q.get("explanation", "")).strip()})
        except Exception:
            continue
    return out


# ----------------------------------------------------------------------------
# Modo conversación: tras una respuesta, la siguiente frase no necesita "Jarvis"
# ----------------------------------------------------------------------------
class _Whole:
    """Falso 'match': todo el texto es la orden."""
    def end(self, *_):
        return 0


class FollowWake:
    """Sustituye a WAKE_RE: acepta la palabra de activación o, mientras la ventana
    de conversación esté abierta, cualquier frase."""
    def __init__(self, real, app):
        self.real, self.app = real, app

    def search(self, text):
        m = self.real.search(text)
        if m:
            return m
        if text and text.strip() and self.app.follow_active():
            self.app.follow_until = 0.0  # se consume; la siguiente respuesta la reabre
            return _Whole()
        return None


# ----------------------------------------------------------------------------
# Búsqueda semántica (vectores locales) y fusión de rankings
# ----------------------------------------------------------------------------
def rrf(rankings, k=60, top=10):
    """Reciprocal Rank Fusion de varias listas de índices ordenadas."""
    score = defaultdict(float)
    for r in rankings:
        for pos, idx in enumerate(r):
            score[idx] += 1.0 / (k + pos + 1)
    return sorted(score, key=score.get, reverse=True)[:top]


class VectorStore:
    """Vectores normalizados en un archivo binario; la fila i corresponde al fragmento i."""

    def __init__(self, bin_path, meta_path):
        self.bin, self.meta = Path(bin_path), Path(meta_path)
        self.dim, self.keys, self.data = 0, [], array("f")
        self.index = {}

    def load(self):
        try:
            meta = json.loads(self.meta.read_text(encoding="utf-8"))
            arr = array("f")
            with open(self.bin, "rb") as f:
                arr.frombytes(f.read())
            dim, keys = int(meta["dim"]), list(meta["keys"])
            if dim and len(arr) == dim * len(keys):
                self.dim, self.keys, self.data = dim, keys, arr
                self.index = {k: i for i, k in enumerate(keys)}
        except Exception:
            self.dim, self.keys, self.data, self.index = 0, [], array("f"), {}

    def save(self):
        self.meta.write_text(json.dumps({"dim": self.dim, "keys": self.keys}), encoding="utf-8")
        with open(self.bin, "wb") as f:
            f.write(self.data.tobytes())

    @staticmethod
    def _unit(v):
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def sync(self, keys, texts, embed_fn, batch=16, progress=None, stop=lambda: False):
        """Deja la tabla alineada con `keys`; solo calcula los vectores que faltan."""
        todo = [i for i, k in enumerate(keys) if k not in self.index]
        new = {}
        for s in range(0, len(todo), batch):
            if stop():
                return False
            ids = todo[s:s + batch]
            vecs = embed_fn([texts[i] for i in ids])
            for i, v in zip(ids, vecs):
                new[keys[i]] = self._unit(v)
            if progress:
                progress(min(s + batch, len(todo)), len(todo))
        dim = self.dim or (len(next(iter(new.values()))) if new else 0)
        data = array("f")
        for k in keys:
            if k in new:
                data.extend(new[k])
            else:
                j = self.index[k]
                data.extend(self.data[j * dim:(j + 1) * dim])
        self.dim, self.keys, self.data = dim, list(keys), data
        self.index = {k: i for i, k in enumerate(self.keys)}
        self.save()
        return True

    def search(self, qvec, k=10):
        if not self.dim or not self.keys:
            return []
        q = self._unit(qvec)
        if len(q) != self.dim:
            return []
        try:
            import numpy as np
            mat = np.frombuffer(self.data, dtype=np.float32).reshape(len(self.keys), self.dim)
            sims = mat @ np.asarray(q, dtype=np.float32)
            top = np.argsort(-sims)[:k]
            return [int(i) for i in top if sims[i] > 0.2]
        except ImportError:
            d, sims = self.dim, []
            for i in range(len(self.keys)):
                row = self.data[i * d:(i + 1) * d]
                sims.append((sum(a * b for a, b in zip(row, q)), i))
            sims.sort(reverse=True)
            return [i for s, i in sims[:k] if s > 0.2]
