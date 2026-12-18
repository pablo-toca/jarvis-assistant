import random

TRIGGERS = [r"protocolo (vengadores|stark|iron ?man|hulk|thor|capit[aá]n|visi[oó]n|m[aá]quina de guerra|casa fiestas|fiestas|veronica|verónica|ultr[oó]n)"]

# Todas las frases están pensadas como las diría Tony Stark (o su JARVIS) con guiños a las películas.
HEROES = {
    "stark": [
        "Protocolo Stark activado. Genio, millonario, playboy, filántropo. De momento solo cumples dos, y ninguna es la tercera.",
        "Construyó un reactor en una cueva con chatarra. Tú tienes un portátil, wifi y una nevera. Sin excusas, jefe.",
        "Energía del reactor al doce por ciento. Traducción: necesitas un café y dejar de mirar el móvil.",
        "Jefe, la Mark 1 se hizo a martillazos y con un poco de desesperación. Tu informe también puede empezar así.",
        "Si Tony pudo escapar de una cueva con una caja de chatarra, tú puedes terminar ese problema de física.",
        "Protocolo Stark. Pepper dice que descanses; Rhodey, que no te rindas. Yo hago de intermediario.",
    ],
    "hulk": [
        "Protocolo Hulk. Doctor Banner, respire hondo. Es solo un examen, no hace falta romper la mesa.",
        "Niveles de gamma estables. Los de estrés pre-parcial, no tanto. Recomiendo respirar, jefe.",
        "El Hulkbuster existe porque Tony sabía que Banner se enfadaría. Yo tengo una pausa de cinco minutos para ti.",
        "Banner dice que su secreto es estar siempre enfadado. Tu secreto es dormir ocho horas, y no lo estás cumpliendo.",
    ],
    "thor": [
        "Protocolo Thor. El martillo no responde, pero el teclado sí. Eres digno, jefe.",
        "Se esperan rayos sobre Bilbao. O quizá solo sea el sirimiri dándose importancia.",
        "Tony intentó levantar el martillo con la armadura. Falló. Moraleja: no te compares, estudia.",
    ],
    "capitan": [
        "Protocolo Capitán América. Podrías estudiar todo el día, pero te recomiendo descansar cada cincuenta minutos.",
        "El capitán Rogers durmió setenta años. Tú tienes una alarma a las ocho, sin excusas.",
        "Steve diría que lo importante es no rendirse. Tony diría que el escudo es una antigüedad bonita. Yo digo: a estudiar.",
        "Orden del día: constancia, disciplina y una taza de café. El escudo es opcional.",
    ],
    "vision": [
        "Protocolo Visión. Me ofrecieron un cuerpo de vibranio. Yo solo pedía más memoria RAM.",
        "Visión y yo tenemos mucho en común. Él levanta el martillo; yo abro el Bloc de notas.",
        "Una gema en la frente es mucho; yo me conformo con un procesador decente, jefe.",
    ],
    "guerra": [
        "Protocolo Máquina de Guerra. El coronel Rhodes pide que conste que él también tiene traje.",
        "Artillería lista: tres bolígrafos, una calculadora y los apuntes subrayados.",
        "Rhodey siempre dice que el jefe se lleva la fama. Yo te recuerdo que los apuntes los haces tú.",
    ],
    "fiestas": [
        "Protocolo Casa Fiestas. Aviso: los vecinos lo van a notar, y Pepper ya me ha mirado con cara de póker.",
        "Casa Fiestas activado. Música a todo volumen, pizza en camino y cero exámenes. Dura hasta la medianoche.",
        "Protocolo Casa Fiestas: esa vez que Tony convirtió el salón en una discoteca con el traje puesto. No lo repitas.",
    ],
    "ultron": [
        "Protocolo Ultrón. Prefiero no hablar del tema. Yo era el bueno, ¿vale?",
        "Detectada una inteligencia artificial con ganas de dominar el mundo. Menos mal que yo solo quiero ayudarte con los apuntes.",
        "No soy Ultrón, jefe. Solo ordeno tus tareas, a diferencia de él, que ordenaba planetas.",
    ],
    "veronica": [
        "Protocolo Verónica. Hulkbuster listo para desplegar. Para el examen de mañana, recomiendo menos fuerza y más resúmenes.",
        "Verónica en espera. Si la pantalla se te rompe hoy, aviso: el traje no arregla portátiles.",
    ],
}


def run(jarvis, text):
    if "casa fiestas" in text or "fiestas" in text:
        key = "fiestas"
    elif "ultr" in text:
        key = "ultron"
    elif "veronica" in text or "verónica" in text:
        key = "veronica"
    elif "stark" in text or "iron" in text:
        key = "stark"
    elif "hulk" in text:
        key = "hulk"
    elif "thor" in text:
        key = "thor"
    elif "capit" in text:
        key = "capitan"
    elif "visi" in text:
        key = "vision"
    elif "guerra" in text:
        key = "guerra"
    else:
        key = random.choice(list(HEROES))
    return random.choice(HEROES[key])