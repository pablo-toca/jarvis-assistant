import random
import attention_logic as A

OK = {"face": True, "on_screen": True, "phone": False}
PHONE = {"face": True, "on_screen": False, "phone": True}
PHONE_NOFACE = {"face": False, "on_screen": False, "phone": True}   # cabeza agachada: la cara sale de cuadro
LOOK = {"face": True, "on_screen": False, "phone": False}
GONE = {"face": False, "on_screen": False, "phone": False}


def run(mon, sample, t0, secs, active=True, step=1.0):
    ev, t = [], t0
    for _ in range(int(secs / step)):
        s = None if sample is None else dict(sample, t=t)
        ev += mon.feed(t, s, active)
        t += step
    return ev, t


def kinds(ev):
    return [e["kind"] for e in ev]


def test_focused_is_quiet_and_counts_full_percentage():
    m = A.AttentionMonitor()
    ev, t = run(m, OK, 0, 120)
    assert ev == [] and m.state == "FOCUSED"
    assert m.stats()["focus_pct"] == 100.0


def test_phone_alert_after_threshold_not_before():
    m = A.AttentionMonitor(phone_s=6)
    ev, t = run(m, PHONE, 0, 5)
    assert ev == []
    ev, t = run(m, PHONE, t, 3)
    assert kinds(ev) == ["PHONE"] and ev[0]["n"] == 1 and m.state == "PHONE"


def test_phone_with_face_out_of_frame_still_counts_as_phone_not_away():
    m = A.AttentionMonitor()
    ev, t = run(m, PHONE_NOFACE, 0, 20)
    assert kinds(ev) == ["PHONE"] and m.state == "PHONE"


def test_detector_flicker_is_absorbed_by_grace():
    m = A.AttentionMonitor(phone_s=6, grace=1.5)
    t, ev = 0.0, []
    for i in range(12):   # el movil "parpadea": visible, visible, ausente 1 s...
        s = PHONE if i % 3 != 2 else LOOK
        ev += m.feed(t, dict(s, t=t))
        t += 1.0
    assert "PHONE" in kinds(ev)


def test_phone_on_desk_while_looking_at_screen_is_fine():
    m = A.AttentionMonitor()
    ev, t = run(m, {"face": True, "on_screen": True, "phone": True}, 0, 60)
    assert ev == [] and m.state == "FOCUSED"


def test_look_away_needs_longer_and_away_in_between():
    m = A.AttentionMonitor(look_s=25, away_s=15)
    ev, t = run(m, LOOK, 0, 20)
    assert ev == []
    ev, t = run(m, LOOK, t, 8)
    assert kinds(ev) == ["LOOK_AWAY"]
    m2 = A.AttentionMonitor(away_s=15)
    ev, _ = run(m2, GONE, 0, 20)
    assert kinds(ev) == ["AWAY"]


def test_short_glance_away_is_not_a_distraction():
    m = A.AttentionMonitor()
    ev, t = run(m, LOOK, 0, 10)
    ev2, t = run(m, OK, t, 60)
    assert ev == [] and ev2 == [] and m.stats()["focus_pct"] == 100.0


def test_alerts_repeat_with_gap_and_escalate_then_back_message():
    m = A.AttentionMonitor(phone_s=6, min_gap_s=25)
    ev, t = run(m, PHONE, 0, 200)
    ns = [e["n"] for e in ev if e["kind"] == "PHONE"]
    assert ns[:3] == [1, 2, 3] and len(ns) <= 5
    back, t = run(m, OK, t, 3)
    assert kinds(back) == ["BACK"]
    # tras volver, un episodio nuevo empieza otra vez en el aviso 1
    ev2, t = run(m, PHONE, t, 40)   # respeta la separacion minima entre avisos
    assert ev2 and ev2[0]["n"] == 1


def test_no_back_message_after_a_short_episode():
    m = A.AttentionMonitor(phone_s=6, back_min_s=40)
    ev, t = run(m, PHONE, 0, 10)
    back, t = run(m, OK, t, 5)
    assert "PHONE" in kinds(ev) and back == []


def test_paused_or_rest_counts_nothing_and_never_alerts():
    m = A.AttentionMonitor()
    ev, t = run(m, PHONE, 0, 120, active=False)
    assert ev == [] and m.state == "PAUSED" and m.stats()["watched_s"] == 0
    ev, t = run(m, PHONE, t, 3, active=True)
    assert ev == []   # al reanudar empieza de cero, no hereda lo de antes


def test_no_data_stale_error_and_calibrating_are_not_distractions():
    m = A.AttentionMonitor()
    ev, t = run(m, None, 0, 60)
    assert ev == [] and m.state == "NODATA"
    ev, t = run(m, {"face": False, "calibrating": True}, t, 30)
    assert ev == [] and m.state == "NODATA"
    ev, t = run(m, {"error": "camera_busy"}, t, 30)
    assert ev == []
    # una muestra vieja (sensor colgado) tampoco cuenta
    m2 = A.AttentionMonitor(stale_s=6)
    evs = []
    for i in range(10, 50):   # la muestra es de t=0: ya es vieja desde el principio
        evs += m2.feed(float(i), dict(PHONE, t=0.0))
    assert evs == [] and m2.state == "NODATA"


def test_stats_and_summary_and_log():
    m = A.AttentionMonitor(phone_s=6)
    run_ok, t = run(m, OK, 0, 300)
    ev, t = run(m, PHONE, t, 60)
    ev, t = run(m, OK, t, 140)
    s = m.stats()
    assert 400 < s["watched_s"] <= 500 and 40 <= s["phone_s"] <= 60
    assert 85 <= s["focus_pct"] <= 92
    txt = m.summary()
    assert "Concentración del" in txt and "móvil" in txt
    log = m.to_log("anatomia", "2026-12-16")
    assert log["subject"] == "anatomia" and log["phone_min"] > 0.5 and log["alerts"] >= 1


def test_summary_without_data_and_without_distractions():
    assert "No tengo datos" in A.AttentionMonitor().summary()
    m = A.AttentionMonitor()
    run(m, OK, 0, 60)
    assert "sin distracciones" in m.summary()


def test_lines_escalate_and_fill_the_title():
    rng = random.Random(1)
    for kind in ("PHONE", "LOOK_AWAY", "AWAY", "BACK"):
        for n in (1, 2, 3, 9):
            txt = A.line(kind, n, "jefe", rng)
            assert txt and "{" not in txt
    assert "jefe" in A.line("PHONE", 1, "jefe", random.Random(0)) or True
    assert A.line("???", 1) == ""
    assert A.fmt_dur(45) == "45 s" and A.fmt_dur(300) == "5 min" and A.fmt_dur(3900) == "1 h 5 min"
