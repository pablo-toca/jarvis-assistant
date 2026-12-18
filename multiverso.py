import random
import re

TRIGGERS = [
    r"en qu[eé] tierra (estamos|vivimos|estoy|nos encontramos)",
    r"qu[eé] tierra es (esta|esa|la m[ií]a)",
    r"dime (la|en qu[eé]) tierra",
    r"(qu[eé] (pasa|hay|sabes) (de|sobre|en) la tierra|h[aá]blame de la tierra) \d+",
    r"\bmultiverso\b",
]

# Tierras del multiverso Marvel (numeración oficial) con un comentario al estilo de Tony y su JARVIS
EARTHS = {
    "616": "la Tierra principal de los cómics. Aquí Tony aún se pelea con su propio ego y con la factura del seguro.",
    "199999": "la del cine: la de Iron Man, los Vengadores y la cueva donde Tony construyó la Mark 1. Es la mía, jefe.",
    "1610": "la Tierra Ultimate. Un Tony más joven, más arrogante y con peor sentido del orden. Lo que no es poco.",
    "838": "la del Doctor Strange del multiverso. Allí el Consejo Illuminati tiene sillas, y Tony tiene sillón.",
    "10005": "la de las películas de X-Men de Fox. Aquí nadie ha oído hablar de Stark Industries, qué descanso.",
    "96283": "la del Spider-Man de Raimi. Peter Parker no tiene traje de Tony, y se las apaña igual.",
    "65": "la de Spider-Gwen. Gwen Stacy es la Spider-Woman y nadie llama a Pepper por teléfono.",
    "2149": "la de los Marvel Zombies. Mejor no abrir la nevera allí, jefe.",
    "982": "la de Spider-Girl, una versión del futuro. Estoy seguro de que allí también hay un JARVIS.",
}
HOME = [
    "Estamos en la Tierra 199999, jefe: la del cine, la de Iron Man y la Mark 1 hecha en una cueva. Los fans llaman Tierra 1218 a la de verdad, la de los lectores. Yo, de momento, me quedo con la de Pepper.",
    "Tierra 199999. Aquí hay un reactor arc, un taller con Dum-E y un servidor que atiende por JARVIS. Le recomiendo no cambiar de universo sin avisar a Pepper.",
    "Según mis sensores, Tierra 199999, jefe. Si Strange aparece en el salón, avíseme: tengo que apuntarlo en la agenda.",
]


def run(jarvis, text):
    t = text.lower()
    m = re.search(r"tierra (\d+)", t)
    if m:
        n = m.group(1)
        if n in EARTHS:
            return "La Tierra " + n + " es " + EARTHS[n]
        return "De la Tierra " + n + " no tengo datos fiables, jefe. Prefiero no inventar: ni Stark acertó siempre con el multiverso."
    if "multiverso" in t:
        names = sorted(EARTHS)
        pick = random.sample(names, 3)
        return "Tengo catalogadas " + str(len(names)) + " Tierras. Por ejemplo la " + pick[0] + ", la " + pick[1] + " y la " + pick[2] + ". Pregúntame por cualquiera."
    return random.choice(HOME)
