import random, re, sys
import pytest
import persona as P
import protocolo_vengadores as V


def mk(**kw):
    return P.Persona("jefe", "Pablo", rng=random.Random(kw.pop("seed", 1)), **kw)


def test_all_banks_format_cleanly():
    p = mk(quip_rate=1.0)
    samples = ["Sistemas en línea. Di Jarvis, seguido de tu orden.", "Dime.", "Hasta luego.", "A tu servicio.",
               "Funcionando a pleno rendimiento. ¿Y tú?", "Así mejor.", "Hecho.", "Anotado: comprar pilas.",
               "Anotado. Lo recordaré.", "Tarea completada: física.", "Tarea eliminada: física.", "Abriendo Spotify.",
               "Bloqueando el equipo.", "Cerrando Chrome.", "Silenciado.", "Volumen subido.", "El temporizador ha terminado.",
               "Recordatorio: llamar a mamá.", "Temporizador de 5 minutos en marcha.", "Buenos días. ¿En qué puedo ayudarte?",
               "Ha ocurrido un error: x", "No encuentro ninguna aplicación llamada foo.", "Sesión terminada. Has estudiado 50 minutos.",
               "Pausa para los ojos.", "Has sacado 7 de 10."]
    for s in samples:
        for _ in range(60):
            out = p.rewrite(s)
            assert "{" not in out and "}" not in out, (s, out)
            assert out.strip()


def test_data_preserved():
    p = mk(quip_rate=1.0)
    for _ in range(30):
        assert "comprar pilas" in p.rewrite("Anotado: comprar pilas.")
        assert "Spotify" in p.rewrite("Abriendo Spotify.") or p.rewrite("Abriendo Spotify.") == "Abriendo Spotify."
        assert "llamar a mamá" in p.rewrite("Recordatorio: llamar a mamá.")
        assert "7 de 10" in p.rewrite("Has sacado 7 de 10.")


def test_abriendo_keeps_app_when_replaced():
    p = mk(quip_rate=1.0)
    outs = {p.rewrite("Abriendo Chrome.") for _ in range(80)}
    assert all("Chrome" in o for o in outs)


def test_greeting_part_of_day():
    p = mk()
    for _ in range(20):
        o = p.rewrite("Buenos tardes. ¿En qué puedo ayudarte?")
        assert "tardes" in o


def test_disabled_english_long_unknown():
    assert P.Persona(enabled=False).rewrite("Dime.") == "Dime."
    assert mk().rewrite("Dime.", lang="en") == "Dime."
    long = "Dime. " * 50
    assert mk().rewrite(long) == long
    assert mk().rewrite("La capital de Francia es París.") == "La capital de Francia es París."


def test_quips_off():
    p = mk(quip_rate=0.0)
    for _ in range(50):
        assert p.rewrite("Anotado: algo.") == "Anotado: algo."


def test_deterministic():
    a = [mk(seed=7).rewrite("Hasta luego.") for _ in range(3)]
    assert len(set(a)) == 1


def test_no_immediate_repeat():
    p = mk()
    outs = [p.rewrite("Dime.") for _ in range(40)]
    assert all(outs[i] != outs[i + 1] for i in range(39))


def test_speech_clean():
    c = P.speech_clean
    assert c("**Hola** `x` 50% 21°C 5€") == "Hola x 50 por ciento 21 grados 5 euros"
    assert "http" not in c("mira https://a.com/x ya")
    assert c("- uno\n- dos") == "uno. dos"
    assert c("Hola 😀") == "Hola"
    assert "pe de efe" in c("el PDF")
    assert c("[web](https://x.com) vale") == "web vale"
    assert "…" in c("bueno...")


def test_humanize_rate():
    r = random.Random(3)
    vals = {P.humanize_rate("+4%", r) for _ in range(50)}
    assert all(re.fullmatch(r"[+-]\d+%", v) for v in vals) and len(vals) > 1
    assert all(1 <= int(v[:-1]) <= 7 for v in vals)
    assert P.humanize_rate("rápido") == "rápido"


def test_directive_and_jokes():
    d = P.directive("jefe", "Pablo")
    assert "jefe" in d and "Pablo" in d and "{" not in d
    assert len(P.JOKES) >= 10 and all(j.strip() for j in P.JOKES)


def test_plugin_every_bank_nonempty_and_matches_trigger():
    assert all(V.HEROES[k] for k in V.HEROES)
    rx = re.compile(V.TRIGGERS[0])
    for phrase in ["protocolo stark", "protocolo casa fiestas", "protocolo ultron", "protocolo veronica",
                   "protocolo vengadores", "protocolo maquina de guerra"]:
        assert rx.search(phrase), phrase
        assert isinstance(V.run(None, phrase), str)
