"""
Control de atencion para el modo estudio (logica pura; el sensor de camara esta en attention_cam.py).

El sensor manda muestras  {"face", "on_screen", "phone", "calibrating"}  y esta clase decide:
  FOCUSED    mirando la pantalla (o distraccion demasiado corta para contar)
  PHONE      se ve un movil y NO estas mirando la pantalla (>= phone_s)
  LOOK_AWAY  cara visible pero mirando a otro lado / hacia abajo, sin movil (>= look_s)
  AWAY       no hay cara y no se ve movil (>= away_s)
  NODATA     sensor sin datos / calibrando / sin permiso de camara
  PAUSED     descanso o sesion en pausa (no cuenta nada)

Cada distraccion que dura mas que su umbral genera un aviso; si sigue, se repite con mas peso pero con
separacion minima entre avisos. Los parpadeos del detector (un movil que aparece y desaparece) se absorben
con 'grace'. Nada de esto guarda imagenes: solo cuenta segundos.
"""
import random

BAD = ("PHONE", "LOOK_AWAY", "AWAY")


class _Hold:
    """Cuanto tiempo lleva cumpliendose una condicion, tolerando huecos de hasta 'grace' segundos."""

    def __init__(self, grace):
        self.grace, self.start, self.last_true = grace, None, None

    def update(self, now, cond):
        if cond:
            if self.start is None:
                self.start = now
            self.last_true = now
        elif self.start is not None and now - self.last_true > self.grace:
            self.start = self.last_true = None
        return 0.0 if self.start is None else now - self.start

    def reset(self):
        self.start = self.last_true = None


class AttentionMonitor:
    def __init__(self, phone_s=6.0, look_s=25.0, away_s=15.0, grace=1.5, stale_s=6.0,
                 repeat_s=None, min_gap_s=25.0, back_min_s=40.0):
        self.phone_s, self.look_s, self.away_s = phone_s, look_s, away_s
        self.grace, self.stale_s = grace, stale_s
        self.repeat_s = repeat_s or {"PHONE": 45.0, "LOOK_AWAY": 90.0, "AWAY": 60.0}
        self.min_gap_s, self.back_min_s = min_gap_s, back_min_s
        self.reset()

    def reset(self):
        self.holds = {"PHONE": _Hold(self.grace), "LOOK_AWAY": _Hold(self.grace), "AWAY": _Hold(self.grace)}
        self.state, self.state_since = "PAUSED", None
        self.last_now = None
        self.last_alert_t = -1e9
        self.kind_alert_t = {}
        self.episode_n = {k: 0 for k in BAD}   # avisos del episodio en curso
        self.total_alerts = {k: 0 for k in BAD}
        self.bad_s = {k: 0.0 for k in BAD}
        self.watched_s = 0.0                     # tiempo activo con datos
        self.episode_start = None
        self.longest_bad_s = 0.0

    # ------------------------------------------------------------------ entrada
    def _classify(self, sample):
        face, on, phone = bool(sample.get("face")), bool(sample.get("on_screen")), bool(sample.get("phone"))
        looking = face and on
        return {"PHONE": phone and not looking,
                "LOOK_AWAY": face and not on and not phone,
                "AWAY": (not face) and not phone}

    def feed(self, now, sample, active=True):
        """now: segundos (time.time()). sample: dict del sensor o None. Devuelve lista de eventos
        [{"kind": "PHONE"|"LOOK_AWAY"|"AWAY"|"BACK", "seconds": float, "n": int}]."""
        dt = 0.0 if self.last_now is None else min(max(now - self.last_now, 0.0), 2.0)
        self.last_now = now
        events = []

        if not active:
            self._set_state("PAUSED", now)
            for h in self.holds.values():
                h.reset()
            self.episode_start = None
            self.episode_n = {k: 0 for k in BAD}
            return events

        stale = sample is None or sample.get("error") or now - float(sample.get("t", now)) > self.stale_s
        if stale or sample.get("calibrating"):
            self._set_state("NODATA", now)
            for h in self.holds.values():
                h.reset()
            return events

        self.watched_s += dt
        cond = self._classify(sample)
        held = {k: self.holds[k].update(now, cond[k]) for k in BAD}
        limit = {"PHONE": self.phone_s, "LOOK_AWAY": self.look_s, "AWAY": self.away_s}

        new = "FOCUSED"
        for k in BAD:   # prioridad: movil > mirar a otro lado > ausente (el primero que cruce su umbral)
            if held[k] >= limit[k]:
                new = k
                break

        prev = self.state
        if new in BAD:
            # al cruzar el umbral se cuenta tambien lo que ya llevaba acumulado
            self.bad_s[new] += held[new] if prev != new else dt
            if self.episode_start is None:
                self.episode_start = now - held[new]
            self.longest_bad_s = max(self.longest_bad_s, now - self.episode_start)
            first = prev != new
            again = (now - self.kind_alert_t.get(new, -1e9)) >= self.repeat_s[new]
            if (first or again) and now - self.last_alert_t >= self.min_gap_s:
                self.episode_n[new] += 1
                self.total_alerts[new] += 1
                self.kind_alert_t[new] = self.last_alert_t = now
                events.append({"kind": new, "seconds": held[new], "n": self.episode_n[new]})
        else:
            if prev in BAD and self.episode_start is not None:
                if now - self.episode_start >= self.back_min_s:
                    events.append({"kind": "BACK", "seconds": now - self.episode_start, "n": 0})
                self.episode_start = None
                self.episode_n = {k: 0 for k in BAD}
        self._set_state(new, now)
        return events

    def _set_state(self, st, now):
        if st != self.state:
            self.state, self.state_since = st, now

    # ------------------------------------------------------------------ salida
    def stats(self):
        bad = sum(self.bad_s.values())
        focus = max(0.0, self.watched_s - bad)
        pct = 100.0 * focus / self.watched_s if self.watched_s >= 1 else None
        return {"focus_pct": pct, "watched_s": self.watched_s, "phone_s": self.bad_s["PHONE"],
                "look_s": self.bad_s["LOOK_AWAY"], "away_s": self.bad_s["AWAY"],
                "alerts": sum(self.total_alerts.values()), "phone_alerts": self.total_alerts["PHONE"],
                "longest_bad_s": self.longest_bad_s}

    def summary(self):
        s = self.stats()
        if s["focus_pct"] is None:
            return "No tengo datos de la cámara de esta sesión."
        parts = [f"Concentración del {s['focus_pct']:.0f} %"]
        if s["phone_s"] >= 10:
            parts.append(f"móvil {fmt_dur(s['phone_s'])} ({s['phone_alerts']} aviso{'s' if s['phone_alerts'] != 1 else ''})")
        if s["look_s"] >= 20:
            parts.append(f"mirando a otro lado {fmt_dur(s['look_s'])}")
        if s["away_s"] >= 20:
            parts.append(f"fuera de la silla {fmt_dur(s['away_s'])}")
        if len(parts) == 1:
            parts.append("sin distracciones que contar")
        return ", ".join(parts) + "."

    def to_log(self, subject, date):
        s = self.stats()
        return {"subject": subject, "date": date, "focus_pct": None if s["focus_pct"] is None else round(s["focus_pct"], 1),
                "watched_min": round(s["watched_s"] / 60, 1), "phone_min": round(s["phone_s"] / 60, 1),
                "look_min": round(s["look_s"] / 60, 1), "away_min": round(s["away_s"] / 60, 1),
                "alerts": s["alerts"]}


def fmt_dur(sec):
    sec = int(round(sec))
    if sec < 90:
        return f"{sec} s"
    m = sec // 60
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60} min"


# ---------------------------------------------------------------------- frases (con el tono de Jarvis)
LINES = {
    "PHONE": [
        ["{t}, ese móvil no trae los apuntes de la asignatura. Déjalo.",
         "Detecto un teléfono y cero neuronas en la pantalla, {t}. Guárdalo.",
         "Ese aparato no te va a aprobar nada, {t}. Pantalla, por favor."],
        ["Segundo aviso con el móvil, {t}. Ni Stark tenía tan poca fuerza de voluntad.",
         "Sigue ahí el teléfono, {t}. Puedo esperar, pero el examen no."],
        ["{t}, tercer aviso. Si quieres, lo confisco: tengo un protocolo para eso y no te va a gustar.",
         "Insisto con el móvil, {t}. Esto ya es una intervención."],
    ],
    "LOOK_AWAY": [
        ["{t}, llevas un rato mirando a todas partes menos a los apuntes.",
         "La pantalla está por aquí, {t}. Por si te habías perdido.",
         "Tu mirada lleva un rato de excursión, {t}. Los apuntes siguen aquí."],
        ["Sigues en otra parte, {t}. Vuelve a la pantalla cuando quieras.",
         "{t}, esa pared no entra en el examen."],
    ],
    "AWAY": [
        ["{t}, no te veo en la silla. ¿Pausa o fuga?",
         "Silla vacía detectada, {t}. Si es un descanso, dímelo y pauso la sesión."],
        ["Sigues sin aparecer, {t}. Si te has ido de verdad, dime «pausa» y no te cuento los minutos."],
    ],
    "BACK": [
        ["De vuelta, {t}. Empezaba a temer que te hubieras ido a Malibú.",
         "Bienvenido de nuevo, {t}. Retomamos donde lo dejaste.",
         "Así me gusta, {t}. Cero reproches, solo apuntes."],
    ],
}


def line(kind, n=1, title="jefe", rng=None):
    """Frase para un aviso: n es el numero de aviso dentro del episodio (escala el tono)."""
    rng = rng or random
    tiers = LINES.get(kind)
    if not tiers:
        return ""
    bank = tiers[min(max(n, 1), len(tiers)) - 1]
    return rng.choice(bank).format(t=title)
