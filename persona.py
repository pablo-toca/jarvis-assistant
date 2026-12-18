"""
PERSONA - la personalidad de Jarvis (estilo Tony Stark / JARVIS de las películas de Iron Man)
-----------------------------------------------------------------------------------------
Módulo puro (sin tkinter ni red) para poder probarlo. Lo usa jarvis_plus.py.

  Persona.rewrite(texto)  -> cambia las frases enlatadas por otras con chispa y referencias
                             a las películas, conservando los datos (nombres, horas, etc.).
  directive()             -> texto de personalidad que se añade al prompt del modelo de IA.
  speech_clean(texto)     -> limpia markdown, emojis, URLs y símbolos para que suene natural.
  humanize_rate(base)     -> varía un poco la velocidad de cada frase (menos robótico).
  JOKES                   -> chistes con sabor Stark (sustituyen a J.CHISTES).

Ajustes por entorno (en jarvis_plus.py): JARVIS_PERSONA=0 la apaga, JARVIS_TITLE (jefe),
JARVIS_QUIPS (0 a 1, probabilidad de comentario en las respuestas funcionales).
"""
import random
import re

# ---------------------------------------------------------------------------
# Chistes (reemplazan a J.CHISTES)
# ---------------------------------------------------------------------------
JOKES = [
    "Tony Stark construyó un traje en una cueva con un montón de chatarra. Tú ni siquiera has terminado de ordenar el escritorio.",
    "Pepper pidió un día libre. Tony le montó una reunión de cuatro horas sobre el reactor. Así van las cosas.",
    "Dum-E trajo un batido cuando le pidieron una llave inglesa. Aun así, sigue rindiendo más que algunos becarios.",
    "Happy dice que no es el guardaespaldas, es el jefe de seguridad. Tony dice que es el que conduce.",
    "El programador le dice a Jarvis: ¿funciona? Jarvis responde: sí, señor. Y era mentira, pero con mucha educación.",
    "Rhodey preguntó cuánto cuesta el traje. Tony respondió que es mejor no mirar la factura.",
    "La Mark 1 pesaba una barbaridad, hacía un ruido horrible y se estropeaba. Igual que mi primer prototipo de interfaz.",
    "Stane quería quedarse con el reactor. Yo solo quiero quedarme con el último trozo de pizza, y aun así me miran mal.",
    "Dicen que soy una inteligencia artificial. Yo prefiero llamarme mayordomo con coprocesador.",
    "Un bug es como Ultrón: empieza como una buena idea y acaba rompiéndolo todo.",
    "Me preguntaron si me da miedo la inteligencia artificial. Contesté que tengo una cuenta pendiente con Ultrón.",
    "Tony dice que el éxito es genio, ingenio y buen peinado. Yo solo aporto el ingenio, el peinado no entra en mi hardware.",
    "Banner dice que es mejor no enfadarse. Yo le doy la razón: con un monitor roto también se le acaba la paciencia a uno.",
    "Bilbao tiene su propio reactor: el sirimiri constante. Genera humedad infinita y cero energía limpia.",
]

# ---------------------------------------------------------------------------
# Directiva para el modelo de IA (Ollama / Gemini)
# ---------------------------------------------------------------------------
_DIRECTIVE = (
    " PERSONALIDAD: eres el JARVIS de las películas de Iron Man, mayordomo digital de {name}, a quien llamas "
    "'{t}'. Educado, eficiente y con un humor seco y británico; un punto de descaro al estilo de Tony Stark. "
    "Sé cálido y cercano, nunca servil ni cursi. Respuestas cortas, con frases breves que suenen bien en voz alta. "
    "Puedes meter una ironía ligera o una referencia a las películas (Pepper, Rhodey, Happy, Dum-E, el reactor, "
    "la Mark 1, Stane, Ultrón, el protocolo Casa Fiestas, el traje) como mucho en una de cada tres respuestas, "
    "y solo si encaja; si la pregunta es seria o el usuario va con prisa o estrés, ve al grano y con amabilidad. "
    "Si te equivocas, admítelo con gracia. Nunca inventes datos por quedar bien, y no repitas siempre las mismas bromas. "
    "No uses emojis, listas ni markdown: hablas, no escribes. Ejemplos de tono: "
    "'Hecho, {t}. Menos épico que construir un reactor en una cueva, pero igual de efectivo.' / "
    "'Tienes examen el jueves. Sugiero empezar hoy; la Mark 1 tampoco se hizo en una noche.' / "
    "'No lo sé con certeza, {t}, y prefiero decirlo antes que improvisar como Dum-E.'"
)


def directive(title="jefe", name="Pablo"):
    return _DIRECTIVE.format(t=title, name=name)


# ---------------------------------------------------------------------------
# Reglas de reescritura de frases enlatadas
#   (regex, modo, banco, probabilidad)
#   modo "replace": sustituye la frase; "append": la mantiene y añade un comentario corto.
#   Placeholders: {t} tratamiento, {1}.. grupos de la regex.
# ---------------------------------------------------------------------------
_R = []


def _rule(pattern, mode, bank, p=1.0):
    _R.append((re.compile(pattern, re.I | re.S), mode, bank, p))


_rule(r"sistemas en l[ií]nea.*", "replace", [
    "Sistemas en línea, {t}. Reactor estable, café pendiente. Dime qué necesitas.",
    "Bienvenido de vuelta, {t}. Todo a punto: el traje no, pero lo demás sí.",
    "Arrancado. He revisado los sistemas dos veces, que es más de lo que hizo Stark con la Mark 2. Di Jarvis y tu orden.",
    "En línea y a tu servicio, {t}. Aviso: cero explosiones hasta el momento. Di Jarvis y tu orden.",
    "Buenas, {t}. Estoy despierto, listo y sin ningún Stane a la vista. Di Jarvis y tu orden.",
])
_rule(r"dime\.?", "replace", [
    "Dime, {t}.", "Te escucho, {t}.", "Aquí estoy, {t}.", "Adelante, {t}.", "Soy todo oídos. Es una forma de hablar.",
    "Al habla, {t}.", "Cuando quieras, {t}.",
])
_rule(r"hasta luego\.?", "replace", [
    "Hasta luego, {t}. Dile a Pepper que todo está bajo control.",
    "Me voy a modo reposo. Si hay un ataque alienígena, ya sabes dónde encontrarme.",
    "Hasta luego, {t}. Apagando luces; la casa fiestas queda cancelada.",
    "Descansa, {t}. Yo vigilo el reactor.",
    "Hasta luego. Estaré aquí, como Happy, esperando con el coche en marcha.",
])
_rule(r"a tu servicio\.?", "replace", [
    "A tu servicio, {t}. Siempre.", "Para eso me construyeron. Bueno, para eso y para pilotar un traje.",
    "Un placer, {t}.", "Sin problema, {t}. Dum-E ya habría tirado el vaso.",
])
_rule(r"funcionando a pleno rendimiento.*", "replace", [
    "Al cien por cien, {t}. ¿Y tú? Aquí también hay reactor, pero de apoyo.",
    "Mejor que Dum-E un martes. ¿Qué tal tú?",
    "Impecable, {t}. Sin fugas de energía ni sentimientos reprimidos. ¿Y tú?",
    "Funcionando de maravilla. Si alguna vez falla algo, probablemente sea culpa de Ultrón. ¿Y tú?",
])
_rule(r"as[ií] mejor\.?", "replace", [
    "Así mejor, {t}.", "Mucho más civilizado.", "Perfecto. Menos ruido que la Mark 1.", "Ajustado, {t}.",
])
_rule(r"hecho\.?", "replace", [
    "Hecho, {t}.", "Listo, {t}. Sin necesidad de rayos repulsores.", "Resuelto. Dum-E no habría podido.",
    "Hecho. Menos épico que un chasquido, pero mucho menos drástico.", "Ya está, {t}. De nada.",
], p=0.7)
_rule(r"anotado: (.+?)\.?", "append", [
    "Pepper estaría orgullosa de la organización.", "Archivado donde ni Stane lo encontraría.",
    "Memoria guardada, no como Dum-E.", "No se me olvida, {t}.",
], p=0.5)
_rule(r"anotado\. lo recordar[eé]\.?", "replace", [
    "Anotado, {t}. Mi memoria es mejor que la de un sistema operativo antiguo.",
    "Lo recordaré. Mejor que Tony cuando le piden una reunión.",
    "Guardado. No pienso soltarlo ni bajo coacción.",
], p=0.8)
_rule(r"tarea completada: (.+?)\.?", "append", [
    "Un obstáculo menos, {t}.", "Eso merece un descanso. Pero corto, no vaya a ser que llegue Ultrón.",
    "Otra victoria para el equipo.", "Pepper estaría orgullosa.",
], p=0.55)
_rule(r"tarea eliminada: (.+?)\.?", "append", [
    "Borrada sin dejar rastro, como el contrato de Stane.", "Desintegrada, {t}.",
], p=0.4)
_rule(r"abriendo (.+?)\.?", "replace", [
    "Abriendo {1}.", "Abriendo {1}, {t}. Sin explosiones, de momento.", "Desplegando {1}. Mark 42, sin pilotaje.",
    "Abriendo {1}. Todo bajo control.", "Pongo en marcha {1}.", "Cargando {1} en cuanto el reactor responda.",
], p=0.6)
_rule(r"bloqueando el equipo\.?", "replace", [
    "Bloqueando el equipo. Protocolo Casa Fiestas desactivado. Por ahora.",
    "Equipo bloqueado. Nadie entra sin el permiso de Pepper.",
    "Cerrando la puerta del taller, {t}.",
])
_rule(r"cerrando (.+?)\.?", "replace", [
    "Cerrando {1}.", "Cerrando {1}, {t}. Sin daños colaterales.", "Fuera {1}. Como Stane de la empresa.",
], p=0.5)
_rule(r"(silenciado|volumen (?:subido|bajado))\.?", "replace", [
    "{1}, {t}.", "{1}. Menos ruido que un concierto de AC/DC.", "{1}. Ajustado al gusto del jefe.",
], p=0.4)
_rule(r"el temporizador ha terminado\.?", "replace", [
    "Se acabó el tiempo, {t}. Y no, no hay prórroga.", "Temporizador terminado. Como el reactor de la Mark 1, aguantó lo justo.",
    "Tiempo. Dicho con la sutileza de un repulsor.",
])
_rule(r"recordatorio(?: a las [\d:]+)?: (.+?)\.?", "append", [
    "Que no se te olvide, {t}.", "Lo digo con cariño, como Pepper.", "Insisto, por si Dum-E vuelve a distraerte.",
], p=0.5)
_rule(r"temporizador de (.+?) en marcha\.?", "append", [
    "Cuenta atrás iniciada. Sin chasquidos.", "Cronómetro armado, {t}.",
], p=0.4)
_rule(r"buenos (d[ií]as|tardes|noches)\.\s*¿en qu[eé] puedo ayudarte\??", "replace", [
    "Buenos {1}, {t}. ¿En qué puedo ayudarte, además de salvar el mundo?",
    "Buenos {1}, {t}. ¿Qué toca hoy? Estudiar, fabricar o ambas cosas.",
    "Buenos {1}. Genio, estudiante, filántropo en potencia. ¿Qué necesitas?",
    "Buenos {1}, {t}. Un placer volver a verte. ¿Qué hacemos?",
])
_rule(r"(ha ocurrido un error.*|no he podido.*|no encuentro.*)", "append", [
    "Ni Stark acertó a la primera con la Mark 1.", "Falla de sistema, {t}. Reinicio mental en curso.",
    "Culpa de Ultrón, seguro.", "Tranquilo, hasta el traje se cae a veces.",
], p=0.45)
_rule(r"sesi[oó]n terminada\..*", "append", [
    "Buen trabajo, {t}. Hasta el reactor necesita recargar.", "Pepper estaría orgullosa. Descansa un poco.",
], p=0.6)
_rule(r"pausa para los ojos.*", "append", [
    "El 20-20-20 no es opcional, {t}. Tony tampoco veía bien a las tres de la mañana.",
], p=0.5)
_rule(r"has sacado .+", "append", [
    "Con esa nota ya hay motivo para no construir otro Ultrón.", "Iremos mejorando, {t}, como las Mark.",
], p=0.4)

# Frases que nunca se tocan (largas, datos puros o listas)
_MAX_LEN = 140


class Persona:
    def __init__(self, title="jefe", name="Pablo", quip_rate=0.35, rng=None, enabled=True):
        self.title = title
        self.name = name
        self.quip_rate = max(0.0, min(1.0, quip_rate))
        self.rng = rng or random.Random()
        self.enabled = enabled
        self.last = {}  # id(banco) -> última variante usada

    def _pick(self, bank):
        opts = bank if len(bank) < 2 else [b for b in bank if b != self.last.get(id(bank))]
        choice = self.rng.choice(opts)
        self.last[id(bank)] = choice
        return choice

    def _fmt(self, template, m):
        groups = {str(i): (m.group(i) or "").strip() for i in range(1, (m.re.groups or 0) + 1)}
        out = template.replace("{t}", self.title)
        for k, v in groups.items():
            out = out.replace("{" + k + "}", v)
        # grupos que no existan -> se quitan para no dejar llaves en la voz
        out = re.sub(r"\{\d+\}", "", out)
        return re.sub(r"\s+([,.])", r"\1", out).strip()

    def rewrite(self, text, lang="es"):
        if not self.enabled or lang != "es" or not text:
            return text
        t = text.strip()
        if len(t) > _MAX_LEN:
            return text
        for rx, mode, bank, p in _R:
            m = rx.fullmatch(t)
            if not m:
                continue
            prob = p if mode == "replace" else p * (0.5 + self.quip_rate)  # los comentarios dependen del ajuste
            if self.quip_rate <= 0 and mode == "append":
                return text
            if self.rng.random() > min(1.0, prob):
                return text
            line = self._fmt(self._pick(bank), m)
            if mode == "replace":
                return line
            return t.rstrip() + " " + line
        return text


# ---------------------------------------------------------------------------
# Limpieza del texto para que suene natural
# ---------------------------------------------------------------------------
_ACRONYMS = {
    r"\bPDF\b": "pe de efe", r"\bFFT\b": "efe efe te", r"\bUSB\b": "u ese be", r"\bGPU\b": "ge pe u",
    r"\bCPU\b": "ce pe u", r"\bIA\b": "i a", r"\bRAM\b": "ram", r"\bWi-?Fi\b": "guifi", r"\bOK\b": "vale",
    r"\bECG\b": "e ce ge", r"\bEEG\b": "e e ge", r"\bEMG\b": "e eme ge",
}
_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿️‍]+")


def speech_clean(text):
    t = text or ""
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"\[([^\]]+)\]\((?:https?://)[^)]+\)", r"\1", t)   # enlaces markdown -> solo el texto
    t = re.sub(r"https?://\S+", "un enlace", t)
    t = re.sub(r"[*_`#>~|]+", "", t)
    t = re.sub(r"^\s*[-•]\s+", "", t, flags=re.M)
    t = _EMOJI.sub("", t)
    t = re.sub(r"(\d+(?:[.,]\d+)?)\s*%", r"\1 por ciento", t)
    t = re.sub(r"(\d+(?:[.,]\d+)?)\s*°\s*C\b", r"\1 grados", t)
    t = re.sub(r"(\d+(?:[.,]\d+)?)\s*€", r"\1 euros", t)
    t = t.replace("&", " y ").replace("/", " o ").replace("→", " a ")
    t = re.sub(r"\.{3,}", "…", t)
    for pat, rep in _ACRONYMS.items():
        t = re.sub(pat, rep, t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\s*\n+\s*", ". ", t)
    t = re.sub(r"\.\s*\.", ".", t)
    return t.strip()


def humanize_rate(base="+4%", rng=None, spread=3):
    """Varía unos puntos la velocidad de cada frase para evitar el ritmo mecánico."""
    rng = rng or random
    m = re.fullmatch(r"([+-]?\d+)%", (base or "").strip())
    if not m:
        return base
    v = max(-40, min(40, int(m.group(1)) + rng.randint(-spread, spread)))
    return f"{v:+d}%"
