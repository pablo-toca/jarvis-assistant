"""
EYES DYNAMIC - ojos de Jarvis más vivos (sustituye al dibujado de Eyes sin tocar tu archivo base)
----------------------------------------------------------------------------------------------
Qué añade respecto a los ojos originales:
  * Siguen el puntero por TODA la pantalla (no solo dentro de la ventana), con un muelle con ligero rebote.
  * Micro-movimientos permanentes (los ojos reales nunca están quietos) y miradas por la sala cuando no hay ratón.
  * Parpadeo asimétrico (cierra rápido, abre más lento), parpadeos dobles y parpadeo al dar un gran salto de mirada.
  * Respiración suave, rebote elástico al cambiar de ánimo, y balanceo al hablar.
  * La "pupila" interior se desplaza con paralaje y cambia de tamaño: se dilata al escuchar, se contrae al pensar.
Se usa con `DynamicEyes.adopt(ojos_existentes)`: comparte canvas y figuras con los ojos originales.
"""
import math
import random
import time

PUPIL = {"listening": 0.66, "thinking": 0.46, "surprised": 0.70, "happy": 0.60, "sad": 0.52, "angry": 0.48,
         "sleepy": 0.50, "speaking": 0.58}


def _rrect(cx, cy, w, h, r, n=5):
    r = max(1.0, min(r, w / 2, h / 2))
    pts = []
    for ccx, ccy, start in ((cx + w / 2 - r, cy - h / 2 + r, -90), (cx + w / 2 - r, cy + h / 2 - r, 0),
                            (cx - w / 2 + r, cy + h / 2 - r, 90), (cx - w / 2 + r, cy - h / 2 + r, 180)):
        for i in range(n + 1):
            a = math.radians(start + 90 * i / n)
            pts.append((ccx + r * math.cos(a), ccy + r * math.sin(a)))
    return pts


class DynamicEyes:
    """Misma interfaz que Eyes: update(mood, speaking, mouse, talk)."""
    KEYS = ("h", "w", "top", "tilt", "happy", "rh", "r", "g", "b")

    def __init__(self, base, moods, rrect=_rrect):
        self.__dict__ = base.__dict__  # comparte estado (canvas, polígonos, tamaño) con los ojos originales
        self._moods, self._rrect = moods, rrect
        d = self.__dict__
        d.setdefault("vel", [0.0, 0.0])
        d.setdefault("bounce", 0.0)
        d.setdefault("bounce_v", 0.0)
        d.setdefault("last_mood", None)
        d.setdefault("blink_queue", 0)
        d.setdefault("t_prev", time.time())
        d.setdefault("pupil", 0.55)
        d.setdefault("far_gaze", False)

    @classmethod
    def adopt(cls, base, moods, rrect=_rrect):
        return cls(base, moods, rrect)

    # ------------------------------------------------------------------ utilidades
    def kick(self, amount=0.35):
        """Rebote elástico (cambio de ánimo, toque en los ojos)."""
        self.bounce_v += amount

    def _target(self, mood):
        m = self._moods[mood]
        r, g, b = m["col"]
        t = {k: m[k] for k in ("h", "w", "top", "tilt", "happy", "rh")}
        t.update(r=r, g=g, b=b)
        return t

    # ------------------------------------------------------------------ animación
    def update(self, mood, speaking, mouse, talk):
        now = time.time()
        dt = max(0.001, min(0.1, now - self.t_prev))
        self.t_prev = now
        m = self._moods[mood]
        tgt = self._target(mood)
        for k in self.KEYS:
            self.cur[k] += (tgt[k] - self.cur[k]) * 0.20
        c = self.cur

        if mood != self.last_mood:
            if self.last_mood is not None:
                self.kick(0.30 if mood in ("surprised", "happy") else 0.16)
            self.last_mood = mood
        # oscilador amortiguado para el rebote
        self.bounce_v += (-90.0 * self.bounce - 9.0 * self.bounce_v) * dt
        self.bounce += self.bounce_v * dt

        # ---- hacia dónde miran
        if m["lx"] is not None:
            tl = [m["lx"], m["ly"]]
            if mood == "thinking":  # al pensar, saltitos hacia arriba
                tl = [m["lx"] + 0.25 * math.sin(now * 1.7), m["ly"] + 0.15 * math.sin(now * 2.3)]
        elif mouse:
            tl = list(mouse)
        else:
            if now > self.next_sac:
                if random.random() < 0.3:
                    self.sac = [0.0, 0.0]
                else:
                    self.sac = [random.uniform(-0.9, 0.9), random.uniform(-0.5, 0.45)]
                self.next_sac = now + random.uniform(0.9, 3.8)
            tl = self.sac
        # micro-movimientos (siempre)
        tl = [tl[0] + 0.035 * math.sin(now * 3.1) + 0.02 * math.sin(now * 7.3),
              tl[1] + 0.03 * math.sin(now * 2.7 + 1.0) + 0.015 * math.sin(now * 6.1)]
        # muelle: acelera hacia el objetivo, con un poco de rebote
        jump = math.hypot(tl[0] - self.look[0], tl[1] - self.look[1])
        for i in (0, 1):
            acc = 140.0 * (tl[i] - self.look[i]) - 17.0 * self.vel[i]
            self.vel[i] += acc * dt
            self.look[i] += self.vel[i] * dt
            self.look[i] = max(-1.4, min(1.4, self.look[i]))

        # ---- parpadeo: cierra rápido, abre más lento; doble parpadeo; parpadeo en saltos grandes
        sleepy = mood == "sleepy"
        close_t, open_t = (0.20, 0.30) if sleepy else (0.07, 0.13)
        blink = 0.0
        if self.blink_start is None:
            if now >= self.next_blink or (jump > 1.1 and random.random() < 0.25):
                self.blink_start = now
        else:
            e = now - self.blink_start
            if e < close_t:
                blink = e / close_t
            elif e < close_t + open_t:
                blink = 1 - (e - close_t) / open_t
            else:
                self.blink_start = None
                self.next_blink = now + (random.uniform(4, 8) if sleepy else random.uniform(2.2, 5.5))
                if random.random() < 0.22:
                    self.next_blink = now + 0.18  # doble parpadeo

        # ---- geometría
        W, H = self.W, self.H
        ew0, eh0 = min(W * 0.2, 150), min(H * 0.6, 110)
        breathe = 1.0 + 0.018 * math.sin(now * 1.6)
        ew = ew0 * c["w"] * (1 - 0.35 * self.bounce) * breathe
        gap = ew0 * 0.85
        pulse = (talk * 0.20 + 0.05 * math.sin(now * 16)) if speaking else 0.0
        sway = 0.06 * math.sin(now * 5.0) * ew0 if speaking else 0.0
        glow = 0.5 + 0.5 * math.sin(now * (3.0 if mood == "listening" else 1.2))
        col = "#%02x%02x%02x" % (int(c["r"]), int(c["g"]), int(c["b"]))
        mix = 0.35 + 0.15 * glow
        lt = "#%02x%02x%02x" % tuple(min(255, int(v + (255 - v) * mix)) for v in (c["r"], c["g"], c["b"]))
        goal = PUPIL.get(mood, 0.55)
        self.pupil += (goal - self.pupil) * 0.08
        ps = self.pupil * (1 + 0.04 * math.sin(now * 2.2))

        for i, sx in enumerate((-1, 1)):
            s = 1 if sx == -1 else -1
            eh = max(2.0, eh0 * c["h"] * (c["rh"] if sx == 1 else 1.0) * (1 + pulse) * (1 + 0.45 * self.bounce) * breathe
                     * (1 - 0.93 * blink))
            # el ojo más cercano al objetivo se abre un pelín más (profundidad)
            eh *= 1 + 0.04 * self.look[0] * sx * -1
            cx = W / 2 + sx * gap + self.look[0] * ew0 * 0.35 + sway
            cy = H / 2 + self.look[1] * eh0 * 0.25 - 4 * self.bounce * eh0 / 100
            top, tilt, happy = c["top"], c["tilt"], c["happy"]
            flat, flat_in = [], []
            icx = cx + self.look[0] * ew * 0.10   # paralaje: la pupila se desplaza más que el ojo
            icy = cy + self.look[1] * eh * 0.10
            for x, y in self._rrect(cx, cy, ew, eh, min(ew, eh) * 0.32):
                u = (x - cx) / (ew / 2)
                inner = (u * s + 1) / 2
                t = cy - eh / 2 + eh * top + eh * (max(0, tilt) * inner + max(0, -tilt) * (1 - inner))
                b = cy + eh / 2 - eh * happy * 0.75 * (1 - u * u)
                if t > b:
                    t = b = (t + b) / 2
                y = min(max(y, t), b)
                flat += (x, y)
                flat_in += (icx + (x - cx) * ps, icy + (y - cy) * ps)
            self.c.coords(self.pol[i], *flat)
            self.c.coords(self.inn[i], *flat_in)
            self.c.itemconfig(self.pol[i], fill=col)
            self.c.itemconfig(self.inn[i], fill=lt)
