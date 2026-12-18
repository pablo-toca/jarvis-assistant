import datetime as dt
import os

import pytest

import max_logic as M

TODAY = dt.date(2026, 12, 13)


def test_language():
    assert M.lang_switch("habla en inglés") == "en"
    assert M.lang_switch("switch to spanish") == "es"
    assert M.lang_switch("traduce esto al inglés") is None
    assert M.detect_lang("The Fourier transform is a way to see the frequencies of a signal") == "en"
    assert M.detect_lang("La transformada de Fourier es una forma de ver las frecuencias") == "es"
    assert M.feynman_in_english("modo feynman en inglés de la fft") == "modo feynman de la fft"
    assert M.english_to_command("give me a test on signals") == "hazme un test de signals"
    assert M.DONE_RE.sub("", "it filters noise, I'm done.") == "it filters noise,"


def test_file_search(tmp_path):
    a, b = tmp_path / "factura_octubre.pdf", tmp_path / "factura_mayo.pdf"
    for f in (a, b):
        f.write_text("x")
        os.utime(f, (dt.datetime(2026, 12, 1).timestamp(),) * 2)
    q = M.parse_file_query("busca el pdf de la factura de octubre", TODAY)
    assert q["words"] == ["factura"] and q["month"] == "octubre"
    assert M.match_files([(f, f.stat().st_mtime) for f in (a, b)], q) == [a]


def test_organize_never_overwrites_and_can_undo(tmp_path):
    (tmp_path / "PDF").mkdir()
    (tmp_path / "PDF" / "a.pdf").write_text("viejo")
    (tmp_path / "a.pdf").write_text("nuevo")
    (tmp_path / "app.lnk").write_text("x")
    (tmp_path / "jarvis.py").write_text("x")
    done = M.move_files(M.organize_plan(tmp_path))
    assert len(done) == 1 and (tmp_path / "PDF" / "a.pdf").read_text() == "viejo"
    assert (tmp_path / "PDF" / "a (2).pdf").read_text() == "nuevo"
    assert M.undo_moves(done) == 1 and (tmp_path / "a.pdf").read_text() == "nuevo"


def test_agent_plan_is_validated():
    raw = ('{"actions":[{"tool":"format_disk","args":{}},{"tool":"open_url","args":{"url":"file:///c"}},'
           '{"tool":"open_app","args":{"name":"code"}},{"tool":"close_app","args":{"name":"steam"}}]}')
    plan = M.parse_plan(raw)
    assert [t for t, _ in plan] == ["open_app", "close_app"] and M.needs_confirm(plan)
    assert M.parse_plan("basura") == []
    assert M.looks_like_action("prepárame el entorno para programar")
    assert not M.looks_like_action("qué es una proteína")
    assert M.is_compound("abre chrome y apunta comprar pilas")


@pytest.mark.parametrize("code", [
    "import os\nTRIGGERS=['x']\ndef run(j,t): return ''",
    "TRIGGERS=['x']\ndef run(j,t): return open('a').read()",
    "TRIGGERS=['x']\ndef run(j,t): return j._app",
    "import random\nTRIGGERS=['x']\ndef run(j,t): return random._os.getcwd()",
    "TRIGGERS=['x']\ndef run(j,t): return ().__class__",
])
def test_plugin_filter_blocks(code):
    assert M.check_plugin(code)


def test_plugin_filter_allows_simple():
    assert M.check_plugin("import random\nTRIGGERS=['lanza un dado']\ndef run(j,t): return str(random.randint(1,6))") == []


def test_windows():
    assert M.parse_window_orders("pon chrome a la izquierda y vs code a la derecha") == [
        ("chrome", "left"), ("vs code", "right")]
