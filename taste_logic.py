"""
TASTE LOGIC - gustos que se afinan con lo que pides (series, películas y música)
-------------------------------------------------------------------------------
Sin red ni tkinter. Guarda pesos por etiqueta (ciencia ficción, rock, relax...) que suben con
"me gusta", "ponme..." y bajan con "no me gusta", "otra". Recomienda del catálogo (así nunca se
inventa una serie que no existe) y se mueve un poco al azar para no repetir siempre lo mismo.
"""
import math
import random
import re
import unicodedata

# ---------------------------------------------------------------------------
# Etiquetas y sinónimos
# ---------------------------------------------------------------------------
TAG_ALIASES = [
    (r"ciencia ficci[oó]n|sci-?fi|ciencia-ficci[oó]n", "ciencia ficción"),
    (r"terror|miedo|sustos?", "terror"), (r"comedia|humor|re[ií]r|gracios\w*", "comedia"),
    (r"drama|dram[aá]tic\w*", "drama"), (r"crimen|polic[ií]aca?s?|mafia", "crimen"),
    (r"misterio|intriga", "misterio"), (r"fantas[ií]a", "fantasía"), (r"animaci[oó]n|dibujos", "animación"),
    (r"anime|manga", "anime"), (r"m[eé]dic[oa]s?|medicina|hospital\w*", "médica"),
    (r"hist[oó]ric\w*", "histórica"), (r"acci[oó]n", "acción"), (r"superh[eé]roes?|marvel", "superhéroes"),
    (r"thriller|suspense", "thriller"), (r"espa[ñn]ol\w*|de espa[ñn]a", "español"),
    (r"documental\w*", "documental"), (r"distop[ií]a\w*|apocal[ií]ptic\w*", "distopía"),
    (r"tecnolog[ií]a|inteligencia artificial|robots?", "tecnología"), (r"psicol[oó]gic\w*", "psicológica"),
    (r"b[eé]lic\w*|guerra", "bélica"), (r"sitcom", "sitcom"),
    (r"rock", "rock"), (r"pop", "pop"), (r"rap|hip ?hop", "rap"), (r"electr[oó]nic\w*|techno", "electrónica"),
    (r"indie", "indie"), (r"cl[aá]sica", "clásica"), (r"lo-?fi", "lofi"), (r"metal", "metal"),
    (r"jazz", "jazz"), (r"ambient\w*", "ambient"), (r"latin\w*|reguet[oó]n", "latino"),
    (r"estudiar|concentrarme|concentraci[oó]n", "estudiar"), (r"relaj\w*|relax|tranquil\w*|chill", "relax"),
    (r"energ[ií]a|animad\w*|entrenar|gimnasio|motivaci[oó]n", "energía"), (r"fiesta|bailar", "fiesta"),
    (r"[eé]pic\w*", "épica"),
]
_ALIAS_RX = [(re.compile(r"\b(?:" + p + r")s?(?!\w)", re.I), t) for p, t in TAG_ALIASES]


def tags_in(text):
    found = []
    for rx, tag in _ALIAS_RX:
        if rx.search(text or "") and tag not in found:
            found.append(tag)
    return found


# ---------------------------------------------------------------------------
# Catálogo (títulos reales)
# ---------------------------------------------------------------------------
def _mk(kind, rows):
    return [dict(title=t, kind=kind, tags=tuple(g.split())) for t, g in rows]


def _t(s):  # "ciencia_ficción" -> usamos guion bajo en los catálogos para tener etiquetas de una palabra
    return s


SERIES = _mk("serie", [
    ("Breaking Bad", "drama crimen thriller"), ("Better Call Saul", "drama crimen"),
    ("Dark", "ciencia_ficción misterio thriller"), ("Black Mirror", "ciencia_ficción antología tecnología distopía"),
    ("The Expanse", "ciencia_ficción"), ("Chernobyl", "drama histórica"),
    ("Severance", "ciencia_ficción misterio psicológica"), ("Stranger Things", "ciencia_ficción terror misterio"),
    ("The Boys", "superhéroes acción comedia"), ("Arcane", "animación fantasía acción"),
    ("Fullmetal Alchemist: Brotherhood", "anime fantasía acción"), ("Death Note", "anime thriller psicológica"),
    ("Attack on Titan", "anime acción distopía"), ("Cyberpunk: Edgerunners", "anime ciencia_ficción tecnología"),
    ("Peaky Blinders", "drama crimen histórica"), ("Succession", "drama comedia"), ("The Bear", "drama comedia"),
    ("Ted Lasso", "comedia"), ("Brooklyn Nine-Nine", "comedia sitcom"), ("The Office", "comedia sitcom"),
    ("Fleabag", "comedia drama"), ("House", "médica drama misterio"), ("Grey's Anatomy", "médica drama"),
    ("Scrubs", "médica comedia sitcom"), ("The Pitt", "médica drama"), ("Band of Brothers", "bélica histórica drama"),
    ("Sherlock", "misterio crimen"), ("Mindhunter", "crimen psicológica thriller"),
    ("True Detective", "crimen misterio thriller"), ("Juego de tronos", "fantasía drama acción"),
    ("The Last of Us", "terror drama distopía"), ("Fallout", "ciencia_ficción distopía acción comedia"),
    ("Andor", "ciencia_ficción acción drama"), ("Loki", "superhéroes ciencia_ficción fantasía"),
    ("Silo", "ciencia_ficción distopía misterio"), ("Foundation", "ciencia_ficción"),
    ("La casa de papel", "thriller crimen español acción"), ("El Ministerio del Tiempo", "ciencia_ficción histórica español"),
    ("Merlí", "drama español"), ("Cosmos", "documental"), ("Planeta Tierra", "documental"),
    ("Love, Death & Robots", "animación ciencia_ficción antología"), ("Rick y Morty", "animación ciencia_ficción comedia"),
    ("BoJack Horseman", "animación comedia drama"), ("Avatar: la leyenda de Aang", "animación fantasía acción"),
    ("Gravity Falls", "animación misterio comedia"), ("The Mandalorian", "ciencia_ficción acción"),
])
FILMS = _mk("película", [
    ("Interstellar", "ciencia_ficción drama"), ("Origen", "ciencia_ficción thriller acción"),
    ("Blade Runner 2049", "ciencia_ficción distopía"), ("Ex Machina", "ciencia_ficción psicológica tecnología thriller"),
    ("Her", "ciencia_ficción drama tecnología"), ("Gattaca", "ciencia_ficción distopía drama"),
    ("Marte (The Martian)", "ciencia_ficción comedia"), ("La llegada", "ciencia_ficción drama"),
    ("Iron Man", "superhéroes acción tecnología"), ("Los Vengadores", "superhéroes acción"),
    ("Spider-Man: Un nuevo universo", "animación superhéroes"), ("Parásitos", "thriller drama comedia"),
    ("El viaje de Chihiro", "animación fantasía anime"), ("Your Name", "anime drama fantasía"),
    ("Akira", "anime ciencia_ficción distopía"), ("Whiplash", "drama"), ("El Padrino", "crimen drama"),
    ("Pulp Fiction", "crimen comedia"), ("Seven", "thriller crimen psicológica"),
    ("El truco final", "misterio thriller drama"), ("Mad Max: Furia en la carretera", "acción distopía"),
    ("Los otros", "terror español misterio"), ("REC", "terror español"),
    ("Ocho apellidos vascos", "comedia español"), ("El secreto de sus ojos", "thriller español drama"),
    ("Contagio", "thriller médica"),
])
SONGS = _mk("canción", [
    ("AC/DC - Back in Black", "rock energía"), ("Black Sabbath - Iron Man", "metal rock"),
    ("Queen - Don't Stop Me Now", "rock energía fiesta"), ("Nirvana - Smells Like Teen Spirit", "rock energía"),
    ("Metallica - Enter Sandman", "metal energía"), ("Pink Floyd - Comfortably Numb", "rock relax"),
    ("Arctic Monkeys - Do I Wanna Know?", "rock indie"), ("Tame Impala - The Less I Know the Better", "indie electrónica"),
    ("Radiohead - Everything In Its Right Place", "indie electrónica estudiar"),
    ("Daft Punk - Harder, Better, Faster, Stronger", "electrónica energía"), ("Daft Punk - Get Lucky", "electrónica fiesta pop"),
    ("Justice - D.A.N.C.E.", "electrónica fiesta"), ("Kavinsky - Nightcall", "electrónica"),
    ("The Weeknd - Blinding Lights", "pop energía"), ("Dua Lipa - Levitating", "pop fiesta"),
    ("Michael Jackson - Billie Jean", "pop"), ("Coldplay - Viva la Vida", "pop rock"),
    ("Oasis - Wonderwall", "rock indie"), ("The Killers - Mr. Brightside", "rock indie energía"),
    ("Gorillaz - Feel Good Inc.", "indie electrónica rap"), ("Kendrick Lamar - HUMBLE.", "rap energía"),
    ("Eminem - Lose Yourself", "rap energía"), ("Mac Miller - Self Care", "rap relax"),
    ("Nujabes - Feather", "lofi jazz estudiar relax"), ("Ludovico Einaudi - Nuvole Bianche", "clásica estudiar relax"),
    ("Hans Zimmer - Time", "clásica estudiar épica"), ("Hans Zimmer - Cornfield Chase", "clásica estudiar épica"),
    ("Brian Eno - An Ending (Ascent)", "ambient estudiar relax"), ("Bonobo - Kerala", "electrónica relax estudiar"),
    ("Miles Davis - So What", "jazz relax estudiar"), ("Bill Evans - Waltz for Debby", "jazz relax"),
    ("lofi hip hop radio beats to relax study to", "lofi estudiar relax"),
    ("Vetusta Morla - Valiente", "indie español rock"), ("Izal - Copacabana", "indie español pop"),
    ("Love of Lesbian - Club de fans de John Boy", "indie español"), ("Extremoduro - So payaso", "rock español"),
    ("Estopa - Vacaciones", "español pop fiesta"), ("Rosalía - Malamente", "pop español latino"),
    ("Bad Bunny - Tití Me Preguntó", "latino rap fiesta"), ("C. Tangana - Tú me dejaste de querer", "español pop latino"),
    ("Quevedo - Bzrp Music Sessions Vol. 52", "rap español fiesta"), ("Imagine Dragons - Believer", "rock pop energía"),
    ("Fleetwood Mac - Dreams", "rock pop relax"),
])
CATALOG = {"serie": SERIES, "película": FILMS, "canción": SONGS}
for _items in CATALOG.values():
    for _i in _items:
        _i["tags"] = tuple(t.replace("_", " ") for t in _i["tags"])

KIND_WORDS = [(r"\b(series?|capitulos?|cap[ií]tulos?)\b", "serie"), (r"\banime\b", "serie"),
              (r"\b(pel[ií]cula|peli|pelis|pel[ií]culas|film)\b", "película"),
              (r"\b(canci[oó]n|canciones|m[uú]sica|tema|temazo|disco)\b", "canción")]


def kind_in(text):
    for rx, k in KIND_WORDS:
        if re.search(rx, text or ""):
            return k
    return None


def norm(s):
    return "".join(ch for ch in unicodedata.normalize("NFD", (s or "").lower()) if unicodedata.category(ch) != "Mn")


def find_item(text):
    """Busca un título del catálogo dentro del texto (sin acentos). Devuelve el item o None."""
    t = norm(text)
    best = None
    for items in CATALOG.values():
        for it in items:
            name = norm(it["title"])
            parts = [name] + ([norm(it["title"].split(" - ", 1)[1])] if " - " in it["title"] else [])
            if any(p and len(p) >= 4 and re.search(r"\b" + re.escape(p) + r"\b", t) for p in parts):
                if best is None or len(name) > len(norm(best["title"])):
                    best = it
    return best


# ---------------------------------------------------------------------------
# Perfil
# ---------------------------------------------------------------------------
class Taste:
    CLAMP, DECAY = 6.0, 0.995

    def __init__(self, data=None, rng=None):
        self.d = data if data is not None else {}
        for k, v in (("w", {}), ("liked", []), ("disliked", []), ("seen", []), ("history", [])):
            self.d.setdefault(k, v)
        self.rng = rng or random.Random()
        self.last = None  # último item recomendado / puesto / reconocido

    # -- actualización
    def bump(self, tags, delta):
        w = self.d["w"]
        for k in list(w):
            w[k] *= self.DECAY
        for t in tags:
            w[t] = max(-self.CLAMP, min(self.CLAMP, w.get(t, 0.0) + delta))
        for k in [k for k, v in w.items() if abs(v) < 0.05]:
            del w[k]

    def feel(self, item, pol):
        """pol=+1 me gusta, -1 no me gusta."""
        if not item:
            return
        key = item["title"]
        self.bump(item.get("tags", ()), 1.0 * pol)
        good, bad = self.d["liked"], self.d["disliked"]
        for lst in (good, bad):
            if key in lst:
                lst.remove(key)
        (good if pol > 0 else bad).append(key)
        del good[:-200], bad[:-200]

    def feel_tags(self, tags, pol):
        self.bump(tags, 1.5 * pol)

    def mark_seen(self, item):
        if item and item["title"] not in self.d["seen"]:
            self.d["seen"].append(item["title"])
            del self.d["seen"][:-300]

    def reject(self, item):
        if item:
            self.bump(item.get("tags", ()), -0.4)

    def played(self, item):
        if item:
            self.bump(item.get("tags", ()), 0.4)
            self.remember(item)

    def remember(self, item):
        self.last = item
        h = self.d["history"]
        h.append(item["title"])
        del h[:-60]

    # -- recomendación
    def score(self, item, want=()):
        w = self.d["w"]
        s = sum(w.get(t, 0.0) for t in item["tags"]) / math.sqrt(max(1, len(item["tags"])))
        s += 4.0 * sum(1 for t in want if t in item["tags"])
        return s

    def recommend(self, kind, want=()):
        items = CATALOG.get(kind, [])
        recent = set(self.d["history"][-12:])
        gone = set(self.d["disliked"]) | set(self.d["seen"])
        if kind != "canción":
            gone |= set(self.d["liked"])  # lo que ya viste y te gustó no se recomienda otra vez
        pool = [i for i in items if i["title"] not in gone and i["title"] not in recent]
        if want:
            matching = [i for i in pool if any(t in i["tags"] for t in want)]
            pool = matching or pool
        if not pool:
            pool = [i for i in items if i["title"] not in gone] or items
        return max(pool, key=lambda i: self.score(i, want) + self.rng.gauss(0, 0.7))

    # -- resumen
    def top(self, n=4):
        w = self.d["w"]
        pos = [k for k, v in sorted(w.items(), key=lambda kv: -kv[1]) if v >= 0.8][:n]
        neg = [k for k, v in sorted(w.items(), key=lambda kv: kv[1]) if v <= -0.8][:n]
        return pos, neg

    def summary(self):
        pos, neg = self.top()
        if not pos and not neg:
            return "Todavía no sé nada de tus gustos. Dime qué te gusta o pídeme que te recomiende algo y iré aprendiendo."
        out = "Por lo que sé, te van " + ", ".join(pos) if pos else "Aún no tengo claro qué te gusta"
        if neg:
            out += (". No" if pos else ", pero no") + " te convencen " + ", ".join(neg)
        return out + "."

    def prompt(self):
        pos, neg = self.top(5)
        if not pos and not neg:
            return ""
        s = " Gustos aprendidos del usuario:"
        if pos:
            s += " le gustan " + ", ".join(pos) + "."
        if neg:
            s += " no le gustan " + ", ".join(neg) + "."
        return s

    def reset(self):
        for k in ("w", "liked", "disliked", "seen", "history"):
            self.d[k] = {} if k == "w" else []
        self.last = None


# ---------------------------------------------------------------------------
# Interpretación de frases
# ---------------------------------------------------------------------------
_NOT_MUSIC = (r"temporizador|alarma|recordatorio|volumen|brillo|despertador|chiste|cuenta atr[aá]s|pomodoro|modo|sesi[oó]n|"
              r"timer|nota|tarea|resumen|tiempo|noticias|reloj|cron[oó]metro|ventana|pesta[ñn]a|cara|hora|calculadora")
_DEMO = r"(?:esa|ese|esta|este|eso|esto|la|lo|[eé]sa|[eé]se)"


def parse(c, has_last=False):
    """Devuelve un dict de intención o None. `has_last`: hay algo reciente a lo que referirse."""
    t = c.strip(" .,¿?¡!")
    if re.fullmatch(r"(olvida|borra|resetea|reinicia) (todos )?(mis )?gustos", t):
        return {"act": "reset"}
    if re.fullmatch(r"(qu[eé] (sabes|conoces) de (mis gustos|m[ií])|mis gustos|qu[eé] gustos tengo|qu[eé] gustos tienes de m[ií]|"
                    r"qu[eé] me gusta)", t):
        return {"act": "show"}

    if has_last and re.fullmatch(r"(otra|otro|otra distinta|otra diferente|otra cosa|c[aá]mbiala|cambia de (serie|canci[oó]n|pel[ií]cula)|"
                                 r"esa no|esa serie no|esa canci[oó]n no|no me convence|no me apetece esa|otra por favor)", t):
        return {"act": "reject"}
    if has_last and re.fullmatch(r"(ponla|ponlo|ponme esa|reproduce esa|p[oó]nmela|ponla ya)", t):
        return {"act": "play_last"}
    if has_last and re.search(r"d[oó]nde (puedo )?(la |lo )?(ver|veo|encuentro)|en qu[eé] plataforma", t):
        return {"act": "where"}
    if re.search(r"\bya (la|lo) (he visto|vi|conozco)\b|\bya la he visto\b", t):
        return {"act": "seen"}

    # me gusta / no me gusta
    m = re.match(r"(?:(no) )?me (?:ha )?(?:gust[oó]|gusta|encant[oó]|encanta|flipa|mola|convence)(?: mucho| bastante| un mont[oó]n)?(?: (.+))?$", t)
    m2 = re.match(r"(?:(odio)|detesto|paso de)\s+(.+)$", t)
    if m or m2:
        pol = -1 if (m and m.group(1)) or m2 else 1
        obj = (m.group(2) if m else m2.group(2)) or ""
        obj = obj.strip()
        if not obj or re.fullmatch(_DEMO + r"( (canci[oó]n|serie|pel[ií]cula|peli|tema|disco))?", obj):
            return {"act": "feel_last", "pol": pol}
        obj = re.sub(r"^(?:el|la|los|las|lo|un|una)\s+", "", obj)
        tags = tags_in(obj)
        item = find_item(obj)
        if item:
            return {"act": "feel_item", "pol": pol, "item": item}
        if tags:
            return {"act": "feel_tags", "pol": pol, "tags": tags}
        return {"act": "feel_free", "pol": pol, "text": obj}
    m = re.match(r"(?:esa|este|esta|ese|eso) (?:canci[oó]n|serie|pel[ií]cula|peli|tema) (?:(no) )?me (?:gust[oó]|gusta|encant[oó]|encanta)", t)
    if m:
        return {"act": "feel_last", "pol": -1 if m.group(1) else 1}

    # recomendaciones
    rec = re.search(r"recomi[eé]nd\w*|sugi[eé]r\w*|qu[eé] (?:serie|pel[ií]cula|peli|anime|canci[oó]n|m[uú]sica)\b.*(?:veo|escucho|me recomiendas|puedo ver)|"
                    r"qu[eé] (?:veo|puedo ver|escucho)\b|algo (?:para|que) (?:ver|escuchar)|dime (?:una|alguna) (?:serie|pel[ií]cula|peli|anime|canci[oó]n)", t)
    if rec and not re.search(r"\b(la hora|el tiempo)\b", t):
        kind = kind_in(t) or ("canción" if re.search(r"escuch", t) else "serie")
        tags = tags_in(t)
        if kind != "canción" and re.search(r"\banime\b", t) and "anime" not in tags:
            tags.append("anime")
        return {"act": "recommend", "kind": kind, "tags": tags}

    # poner música
    m = re.match(r"(?:ponme|pon|reproduce|quiero escuchar|quiero o[ií]r|p[oó]nme|ponedme|escuchar)\s+(.+)$", t)
    if m:
        rest = m.group(1).strip()
        if re.search(_NOT_MUSIC, rest) or re.match(r"en spotify", rest):
            return None
        generic = re.match(r"(?:una |alguna |algo de |un |otra |otro )?(?:canci[oó]n|canciones|m[uú]sica|tema|temazo|cosa|algo)\b\s*(.*)$", rest)
        if generic:
            return {"act": "play", "query": None, "tags": tags_in(generic.group(1))}
        item = find_item(rest)
        if item:
            return {"act": "play", "query": item["title"], "tags": [], "item": item}
        only_tags = tags_in(rest)
        if only_tags and len(rest.split()) <= 4 and not re.search(r"\b(de|del)\s+[A-ZÁÉÍÓÚ]", rest):
            return {"act": "play", "query": None, "tags": only_tags}
        return {"act": "play", "query": re.sub(r"^(?:la canci[oó]n|el tema|el disco|el [aá]lbum|a|de)\s+", "", rest), "tags": []}
    return None
