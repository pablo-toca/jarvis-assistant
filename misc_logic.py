"""
MISC LOGIC - utilidades sueltas y divertidas (dados, moneda, elegir, cuenta atrás, datos curiosos)
Sin tkinter ni red. Cada función recibe el texto ya en minúsculas y devuelve una respuesta, o None.
"""
import datetime as dt
import random
import re

from study_logic import parse_date_es

WORDS = {"un": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6}

FACTS = [
    "El corazón humano late unas cien mil veces al día.",
    "Los pulpos tienen tres corazones.",
    "La córnea no tiene vasos sanguíneos: recibe el oxígeno directamente del aire.",
    "El cerebro pesa un dos por ciento del cuerpo y gasta alrededor de un veinte por ciento de su energía.",
    "Las neuronas pueden transmitir impulsos a más de cien metros por segundo.",
    "Un bebé nace con unos doscientos setenta huesos o más; de adulto quedan doscientos seis.",
    "Estirado, el ADN de una sola célula humana mediría cerca de dos metros.",
    "Un día en Venus dura más que su año.",
    "La luz del Sol tarda unos ocho minutos y veinte segundos en llegar a la Tierra.",
    "Los plátanos son ligeramente radiactivos por el potasio cuarenta que contienen. No pasa nada, jefe.",
    "El primer bug informático documentado fue una polilla atrapada en un relé del Harvard Mark II, en 1947.",
    "El Guggenheim de Bilbao está recubierto por más de treinta mil láminas de titanio.",
    "En Iron Man 2 el paladio del reactor de Tony lo estaba envenenando, así que sintetizó un elemento nuevo.",
    "Paul Bettany puso la voz de JARVIS en las películas y después interpretó a Visión.",
    "En los cómics, Jarvis es Edwin Jarvis, el mayordomo de la familia Stark. En el cine es un sistema muy inteligente.",
    "La armadura Mark 1 se construyó en una cueva con chatarra de armas. Menos mal que no había Wi-Fi que distraiga.",
]

HOLIDAYS = {
    "navidad": (12, 25), "nochebuena": (12, 24), "nochevieja": (12, 31), "fin de año": (12, 31),
    "año nuevo": (1, 1), "reyes": (1, 6), "los reyes": (1, 6), "verano": (6, 21), "san valentin": (2, 14),
    "san valentín": (2, 14), "halloween": (10, 31),
}


def _num(tok, default=1):
    if tok is None or tok == "":
        return default
    return int(tok) if tok.isdigit() else WORDS.get(tok, default)


def dice(c, rng=None):
    rng = rng or random
    m = re.search(r"\b(\d{1,2})\s*d\s*(\d{1,4})\b", c)
    if m:
        n, sides = int(m.group(1)), int(m.group(2))
    else:
        m = re.search(r"\b(?:tira|lanza|echa|tirar|lanzar)\s+(un|una|dos|tres|cuatro|cinco|seis|\d+)?\s*dados?(?:\s+de\s+(\d+))?", c)
        m2 = re.search(r"\bdado de (\d+)\b", c)
        if not (m or m2):
            return None
        n = _num(m.group(1)) if m else 1
        sides = int(m.group(2)) if m and m.group(2) else int(m2.group(1)) if m2 else 6
    if not (1 <= n <= 10 and 2 <= sides <= 1000):
        return "Con eso no puedo, jefe: hasta diez dados y de dos a mil caras."
    rolls = [rng.randint(1, sides) for _ in range(n)]
    if n == 1:
        return f"Ha salido {rolls[0]}."
    return "Han salido " + ", ".join(map(str, rolls[:-1])) + f" y {rolls[-1]}. Suman {sum(rolls)}."


def coin(c, rng=None):
    rng = rng or random
    if re.search(r"cara o cruz|(lanza|tira|echa)(r)? una moneda", c):
        return rng.choice(["Cara.", "Cruz."])
    return None


def choose(c, rng=None):
    rng = rng or random
    m = re.match(r"(?:elige|decide|escoge|elijas?|decídeme|decideme)(?: t[uú])?(?: entre)?\s+(.+)$", c)
    if not m:
        return None
    opts = [o.strip(" ,.") for o in re.split(r"\s*,\s*|\s+o\s+", m.group(1)) if o.strip(" ,.")]
    if len(opts) < 2:
        return None
    return rng.choice(["Me quedo con ", "Voto por ", "Sin dudarlo: "]) + rng.choice(opts) + "."


def number(c, rng=None):
    rng = rng or random
    m = re.search(r"n[uú]mero (?:aleatorio |al azar )?(?:entre|del) (-?\d+) (?:y|al|a) (-?\d+)", c)
    if not m:
        return None
    a, b = sorted((int(m.group(1)), int(m.group(2))))
    return f"Te doy el {rng.randint(a, b)}."


def countdown(c, today=None):
    m = re.search(r"cu[aá]nto (?:falta|queda)(?:n)? para (?:el |la |las |los )?(.+)$", c)
    if not m:
        return None
    today = today or dt.date.today()
    what = m.group(1).strip(" ?.")
    if what in HOLIDAYS:
        mo, d = HOLIDAYS[what]
        target = dt.date(today.year, mo, d)
        if target < today:
            target = dt.date(today.year + 1, mo, d)
    else:
        target = parse_date_es(what, today)
    if not target:
        return None
    n = (target - today).days
    if n == 0:
        return f"Es hoy: {what}."
    if n == 1:
        return f"Falta un día para {what}."
    return f"Faltan {n} días para {what}."


class Facts:
    """Datos curiosos sin repetir hasta que se acaban."""

    def __init__(self, rng=None):
        self.rng, self.bag = rng or random.Random(), []

    def next(self):
        if not self.bag:
            self.bag = FACTS[:]
            self.rng.shuffle(self.bag)
        return self.bag.pop()


def parse(c, facts, rng=None):
    """Punto de entrada: devuelve una respuesta o None."""
    if re.search(r"dato curioso|cu[eé]ntame algo (curioso|interesante)|sorpr[eé]ndeme", c):
        return facts.next()
    if re.search(r"estoy aburrid[oa]|no s[eé] qu[eé] hacer", c):
        return "Puedo recomendarte una serie, ponerte música o contarte un dato curioso. Tú eliges."
    for fn in (dice, coin, choose, number):
        r = fn(c, rng)
        if r:
            return r
    return countdown(c)
