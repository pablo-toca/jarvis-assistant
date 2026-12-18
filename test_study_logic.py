"""Pruebas de la lógica pura:  py -m pip install pytest   y luego   py -m pytest -q"""
import datetime as dt
import random

import pytest

import study_logic as L

TODAY = dt.date(2026, 12, 13)  # domingo


# ------------------------------------------------------------------ fechas
@pytest.mark.parametrize("text,expected", [
    ("el examen es el 20 de diciembre", dt.date(2026, 12, 20)),
    ("es el 5 de enero", dt.date(2027, 1, 5)),                 # ya pasó: año siguiente
    ("el 3 de marzo de 2028", dt.date(2028, 3, 3)),
    ("para el 20/12", dt.date(2026, 12, 20)),
    ("para el 20/12/27", dt.date(2027, 12, 20)),
    ("mañana", dt.date(2026, 12, 14)),
    ("pasado mañana", dt.date(2026, 12, 15)),
    ("el viernes", dt.date(2026, 12, 18)),
    ("el domingo", dt.date(2026, 12, 20)),                     # hoy es domingo: el siguiente
    ("el miércoles que viene", dt.date(2026, 12, 16)),
    ("el 20", dt.date(2026, 12, 20)),
    ("el 2", dt.date(2027, 1, 2)),
    ("el 31 de febrero", None),
    ("sin fecha", None),
])
def test_parse_date(text, expected):
    assert L.parse_date_es(text, TODAY) == expected


@pytest.mark.parametrize("c,expected", [
    ("el examen de señales es el 20 de diciembre", ("señales", dt.date(2026, 12, 20))),
    ("recuerda que mi examen de procesado de señales es el viernes", ("procesado de señales", dt.date(2026, 12, 18))),
    ("tengo el parcial de física mañana", ("física", dt.date(2026, 12, 14))),
    ("el examen de anatomía es el 14/01", ("anatomía", dt.date(2027, 1, 14))),
])
def test_parse_exam_add(c, expected):
    assert L.parse_exam_add(c, TODAY) == expected


@pytest.mark.parametrize("c", ["cuándo es el examen de señales", "cuántos días faltan para el examen de física",
                               "qué examen tengo mañana", "borra el examen de señales"])
def test_parse_exam_add_ignores_questions(c):
    assert L.parse_exam_add(c, TODAY) is None


def test_days_phrase():
    assert L.days_phrase(TODAY, TODAY) == "hoy"
    assert L.days_phrase(TODAY + dt.timedelta(days=1), TODAY) == "mañana"
    assert L.days_phrase(TODAY + dt.timedelta(days=7), TODAY) == "dentro de 7 días"
    assert L.days_phrase(TODAY - dt.timedelta(days=1), TODAY) == "hace 1 día"


# ---------------------------------------------------------- estadísticas
@pytest.mark.parametrize("c,expected", [
    ("cuánto he estudiado de señales esta semana", (True, "señales")),   # fallo original
    ("cuánto he estudiado de señales", (False, "señales")),
    ("cuánto he estudiado hoy", (False, "")),
    ("cuánto he estudiado esta semana", (True, "")),
    ("horas de estudio", (False, "")),                                   # "estudio" no es una asignatura
    ("resumen de estudio de la semana", (True, "")),
    ("cuánto he estudiado sobre análisis de datos", (False, "análisis de datos")),
])
def test_parse_stats_query(c, expected):
    assert L.parse_stats_query(c) == expected


def test_summarize_tests():
    tests = [{"subject": "señales", "date": "2026-12-10", "score": 6, "total": 8, "review": False},
             {"subject": "señales", "date": "2026-12-12", "score": 8, "total": 8, "review": False},
             {"subject": "señales", "date": "2026-12-12", "score": 1, "total": 8, "review": True},
             {"subject": "viejo", "date": "2026-01-01", "score": 8, "total": 8, "review": False}]
    r = L.summarize_tests(tests, TODAY)
    assert set(r) == {"señales"}
    avg, n, last = r["señales"]
    assert n == 2 and avg == pytest.approx(87.5) and last == 100.0


# -------------------------------------------------------------- repaso SM-2
def test_sm2_progression_and_reset():
    card = {"box": 1}
    days = []
    for _ in range(5):
        L.sm2_update(card, True, TODAY)
        days.append(card["interval"])
    assert days[:2] == [1, 3] and days == sorted(days) and days[-1] > days[2]
    L.sm2_update(card, False, TODAY)
    assert card["interval"] == 1 and card["reps"] == 0 and card["ef"] < 2.5
    assert card["due"] == "2026-12-14"


def test_sm2_mastered_and_legacy_cards():
    card = {"interval": 40, "ef": 2.5, "reps": 5}
    assert L.sm2_update(card, True, TODAY) is True            # 40 * 2.5 = 100 >= 60
    old = {"box": 5, "due": "2026-12-01"}                     # tarjeta antigua (Leitner)
    assert L.sm2_update(old, True, TODAY) is False and old["interval"] > 16 and "ef" in old
    assert L.sm2_update({"box": 1}, False, TODAY) is False


def test_ef_never_below_floor():
    card = {}
    for _ in range(20):
        L.sm2_update(card, False, TODAY)
    assert card["ef"] == 1.3


def test_cards_to_tsv():
    q = {"q": "¿Qué es\nla FFT?", "options": ["a", "b\tc", "d", "e"], "answer": 1, "explanation": "Rápida"}
    tsv = L.cards_to_tsv([L.new_card(q, "señales", TODAY)])
    front, back, tag = tsv.strip("\n").split("\t")
    assert "A) a<br>B) b c" in front and "\n" not in front
    assert back.startswith("B) b c") and "Rápida" in back and tag == "señales"
    assert L.cards_to_tsv([]) == ""


# ------------------------------------------------------------------- plan
def test_allocate_blocks_sums_to_n():
    for n in range(1, 9):
        a = L.allocate_blocks({"a": 5.0, "b": 3.0, "c": 1.0}, n)
        assert sum(a.values()) == n
    assert L.allocate_blocks({}, 4) == {}
    assert L.allocate_blocks({"a": 1}, 0) == {}


def test_plan_prioritises_closest_exam_and_skips_past():
    items = [{"label": "señales", "date": TODAY + dt.timedelta(days=2), "kind": "exam"},
             {"label": "física", "date": TODAY + dt.timedelta(days=15), "kind": "exam"},
             {"label": "pasado", "date": TODAY - dt.timedelta(days=1), "kind": "exam"},
             {"label": "lejano", "date": TODAY + dt.timedelta(days=90), "kind": "task"}]
    plan = L.plan_days(items, TODAY, per_day=4, days=1)
    assert len(plan) == 1
    alloc = plan[0][1]
    assert sum(alloc.values()) == 4 and alloc["señales"] > alloc["física"]
    assert "pasado" not in alloc and "lejano" not in alloc
    week = L.plan_days(items, TODAY, per_day=4, days=7)
    assert all(sum(a.values()) == 4 for _, a in week)
    assert L.plan_days([], TODAY) == []


# ------------------------------------------------------------------- quiz
def test_parse_quiz_object_and_array():
    random.seed(1)
    raw = ('```json\n{"questions": [{"q": "¿2+2?", "options": ["3", "4", "5", "6"], "answer": 1, '
           '"explanation": "suma"}, {"q": "mala", "options": ["a", "b"], "answer": 0}]}\n```')
    qs = L.parse_quiz(raw)
    assert len(qs) == 1 and qs[0]["options"][qs[0]["answer"]] == "4"
    assert L.parse_quiz("nada") == [] and L.parse_quiz("[1,2,") == []
    letter = L.parse_quiz('[{"q":"x","options":["a","b","c","d"],"answer":"C","explanation":""}]')
    assert letter[0]["options"][letter[0]["answer"]] == "c"


# ---------------------------------------------------------- modo conversación
class FakeApp:
    def __init__(self, active):
        self.active, self.follow_until = active, 0.0

    def follow_active(self):
        return self.active


def test_follow_wake():
    import re
    real = re.compile(r"\b[jy]ar[vb][ií]s\b")
    app = FakeApp(True)
    fw = L.FollowWake(real, app)
    m = fw.search("jarvis qué hora es")
    assert m.end() == len("jarvis")
    m = fw.search("y mañana qué tiempo hará")           # sin palabra de activación pero con ventana abierta
    assert m.end() == 0
    assert fw.search("") is None and fw.search("   ") is None
    app.active = False
    assert fw.search("hola qué tal") is None


# ----------------------------------------------------------- búsqueda semántica
def fake_embed(texts):
    """Vectores de 3 dimensiones: [tiene 'fft', tiene 'fisica', constante]."""
    return [[1.0 if "fft" in t else 0.0, 1.0 if "fisica" in t else 0.0, 0.1] for t in texts]


def test_rrf_prefers_items_in_both_lists():
    assert L.rrf([[3, 1, 2], [1, 5, 3]], top=2) == [1, 3]


def test_vector_store_sync_search_and_reuse(tmp_path):
    vs = L.VectorStore(tmp_path / "v.bin", tmp_path / "v.json")
    keys = ["a|1|0", "b|1|0", "c|1|0"]
    texts = ["la fft es rapida", "fisica cuantica", "otra cosa"]
    calls = []

    def embed(batch):
        calls.append(len(batch))
        return fake_embed(batch)
    assert vs.sync(keys, texts, embed, batch=2) is True
    assert calls == [2, 1]
    assert vs.search(fake_embed(["fft"])[0], k=2)[0] == 0
    assert vs.search(fake_embed(["fisica"])[0], k=2)[0] == 1

    # Reindexado: se añade un fragmento y se quita otro; solo se calcula el nuevo.
    calls.clear()
    vs2 = L.VectorStore(tmp_path / "v.bin", tmp_path / "v.json")
    vs2.load()
    keys2 = ["b|1|0", "d|1|0", "a|1|0"]
    texts2 = ["fisica cuantica", "fft otra vez", "la fft es rapida"]
    assert vs2.sync(keys2, texts2, embed) is True
    assert calls == [1]
    assert set(vs2.search(fake_embed(["fft"])[0], k=2)) == {1, 2}   # filas alineadas con keys2


def test_vector_store_stop_and_corrupt(tmp_path):
    vs = L.VectorStore(tmp_path / "v.bin", tmp_path / "v.json")
    assert vs.sync(["a"], ["x"], fake_embed, stop=lambda: True) is False
    (tmp_path / "v.json").write_text("{roto", encoding="utf-8")
    vs.load()
    assert vs.keys == [] and vs.search([1, 0, 0]) == []
