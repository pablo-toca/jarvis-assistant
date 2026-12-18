"""
Sensor de atencion para el modo estudio de Jarvis (lo lanza Jarvis; tambien puedes probarlo a mano).

    py attention_cam.py --show        ventana de prueba con lo que ve (Q para salir)
    py attention_cam.py               modo normal: sin ventana, escribe attention_live.json

Mide, ~6 veces por segundo, tres cosas y las escribe en attention_live.json:
    face        hay una cara delante de la camara
    on_screen   miras hacia la pantalla (cabeza + ojos), respecto a tu postura de los primeros segundos
    phone       se ve un movil en la imagen (detector de objetos de MediaPipe)
No se guarda ni se envia ninguna imagen: todo se procesa en memoria y se descarta.
Si Jarvis deja de dar señales de vida (se cierra de golpe), el sensor se apaga solo: no deja la camara encendida.

Necesita lo mismo que Tracker_ojos.py (opencv, mediapipe, face_landmarker.task). El detector de moviles
(efficientdet_lite0.tflite, ~4 MB) se descarga la primera vez; sin el, solo se detecta mirada/ausencia.
La camara no se puede compartir: si Tracker_ojos.py esta abierto, cierralo antes.
"""
import json
import os
import statistics
import sys
import time
import urllib.request

import cv2
import mediapipe as mp
import numpy as np

BASE = os.path.dirname(os.path.abspath(__file__))
LIVE = os.path.join(BASE, "attention_live.json")
CTL = os.path.join(BASE, "attention_ctl.json")          # latido de Jarvis: {"ts": ...}
FACE_MODEL = os.path.join(BASE, "face_landmarker.task")
DET_MODEL = os.path.join(BASE, "efficientdet_lite0.tflite")
DET_URL = ("https://storage.googleapis.com/mediapipe-models/object_detector/"
           "efficientdet_lite0/float16/1/efficientdet_lite0.tflite")

CAM_INDEX = int(os.getenv("JARVIS_ATT_CAM", "0"))
FPS = 6.0
CAL_SECONDS = 6.0          # al empezar: mira a la pantalla con normalidad; esa postura es la referencia
TOL = float(os.getenv("JARVIS_ATT_TOL", "1.0"))   # >1 = mas permisivo, <1 = mas estricto
YAW_TOL, PITCH_TOL = 0.20 * TOL, 0.12 * TOL
EYES_DOWN_MAX, EYES_SIDE_MAX = 0.55, 0.55
PHONE_SCORE = float(os.getenv("JARVIS_ATT_PHONE_SCORE", "0.30"))
DET_EVERY = 0.5            # el detector de objetos es lo mas pesado: 2 veces por segundo
PHONE_HOLD = 1.0           # un movil detectado "dura" 1 s (evita parpadeos entre fotogramas)
HEARTBEAT_TIMEOUT = 15.0   # sin latido de Jarvis durante tanto tiempo -> se apaga


def write_live(d):
    d["t"] = time.time()
    tmp = LIVE + ".tmp"
    try:
        with open(tmp, "w") as f:
            json.dump(d, f)
        os.replace(tmp, LIVE)
    except Exception:
        pass


def heartbeat_alive(started):
    """True mientras Jarvis siga dando señales (o durante el margen inicial)."""
    try:
        with open(CTL) as f:
            ts = float(json.load(f)["ts"])
        return time.time() - ts < HEARTBEAT_TIMEOUT
    except Exception:
        return time.time() - started < HEARTBEAT_TIMEOUT


def open_camera():
    cap = None
    for backend in ((cv2.CAP_DSHOW,) if os.name == "nt" else ()) + (cv2.CAP_ANY,):
        cap = cv2.VideoCapture(CAM_INDEX, backend)
        if cap.isOpened():
            break
        cap.release()
        cap = None
    if cap is None:
        return None
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    return cap


def make_face_landmarker():
    Vision = mp.tasks.vision
    opts = Vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=FACE_MODEL),
        running_mode=Vision.RunningMode.IMAGE, num_faces=1, output_face_blendshapes=True)
    return Vision.FaceLandmarker.create_from_options(opts)


def make_detector():
    """Detector de moviles; None si no se puede (la mirada y la ausencia siguen funcionando)."""
    try:
        if not os.path.exists(DET_MODEL):
            print("Descargando el detector de moviles (una sola vez, ~4 MB)...", flush=True)
            urllib.request.urlretrieve(DET_URL, DET_MODEL)
        Vision = mp.tasks.vision
        opts = Vision.ObjectDetectorOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=DET_MODEL),
            running_mode=Vision.RunningMode.IMAGE, score_threshold=PHONE_SCORE,
            category_allowlist=["cell phone"], max_results=3)
        return Vision.ObjectDetector.create_from_options(opts)
    except Exception as e:
        print(f"Sin detector de moviles ({type(e).__name__}: {e}). Solo mirada y ausencia.", flush=True)
        try:
            if os.path.exists(DET_MODEL) and os.path.getsize(DET_MODEL) < 100_000:
                os.remove(DET_MODEL)     # descarga a medias
        except Exception:
            pass
        return None


def head_ratios(lm):
    """yaw y pitch como cocientes de la geometria de la cara (sin unidades; 0 de yaw = de frente)."""
    nose, re, le, chin = lm[1], lm[33], lm[263], lm[152]
    eye_w = abs(le.x - re.x) or 1e-6
    yaw = (nose.x - (re.x + le.x) / 2.0) / eye_w
    mid_y = (re.y + le.y) / 2.0
    pitch = (nose.y - mid_y) / ((chin.y - mid_y) or 1e-6)
    return float(yaw), float(pitch)


def eye_gaze(blend):
    """(mirada hacia abajo, mirada de lado) de 0 a 1 a partir de los blendshapes eyeLook*."""
    g = lambda k: blend.get(k, 0.0)
    down = (g("eyeLookDownLeft") + g("eyeLookDownRight")) / 2.0
    side = abs((g("eyeLookInLeft") + g("eyeLookOutRight")) - (g("eyeLookOutLeft") + g("eyeLookInRight"))) / 2.0
    return float(down), float(side)


def main():
    show = "--show" in sys.argv
    started = time.time()
    cap = open_camera()
    if cap is None:
        write_live({"error": "camera_busy"})
        print("No puedo abrir la camara (¿esta abierto Tracker_ojos.py u otra aplicacion?).", flush=True)
        return 2
    if not os.path.exists(FACE_MODEL):
        write_live({"error": "no_face_model"})
        print(f"Falta {FACE_MODEL}", flush=True)
        return 3
    try:
        landmarker = make_face_landmarker()
    except Exception as e:
        write_live({"error": f"face_model:{type(e).__name__}"})
        print(f"No puedo cargar el modelo de cara: {e}", flush=True)
        return 3
    detector = make_detector()
    print("Sensor de atencion en marcha. Mira a la pantalla con normalidad unos segundos (calibrando).", flush=True)

    cal_yaw, cal_pitch = [], []
    base_yaw = base_pitch = None
    cal_t0 = time.time()
    phone_until, phone_score, next_det = 0.0, 0.0, 0.0
    fails, period = 0, 1.0 / FPS

    try:
        while True:
            t0 = time.time()
            if not heartbeat_alive(started):
                print("Jarvis no da señales: apago la camara.", flush=True)
                break
            ok, frame = cap.read()
            if not ok:
                fails += 1
                if fails > 30:
                    write_live({"error": "camera_lost"})
                    break
                time.sleep(0.1)
                continue
            fails = 0
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

            # ---- cara y mirada
            face, on_screen, yaw_dev, pitch_dev, down, side = False, False, 0.0, 0.0, 0.0, 0.0
            res = landmarker.detect(image)
            if res.face_landmarks:
                face = True
                lm = res.face_landmarks[0]
                yaw, pitch = head_ratios(lm)
                blend = {c.category_name: c.score for c in (res.face_blendshapes[0] if res.face_blendshapes else [])}
                down, side = eye_gaze(blend)
                if base_yaw is None:
                    if time.time() - cal_t0 <= CAL_SECONDS:
                        cal_yaw.append(yaw)
                        cal_pitch.append(pitch)
                    if time.time() - cal_t0 > CAL_SECONDS and len(cal_yaw) >= 8:
                        base_yaw, base_pitch = statistics.median(cal_yaw), statistics.median(cal_pitch)
                        print(f"Referencia fijada (yaw {base_yaw:+.2f}, pitch {base_pitch:+.2f}).", flush=True)
                if base_yaw is not None:
                    yaw_dev, pitch_dev = yaw - base_yaw, pitch - base_pitch
                    on_screen = (abs(yaw_dev) <= YAW_TOL and abs(pitch_dev) <= PITCH_TOL
                                 and down < EYES_DOWN_MAX and side < EYES_SIDE_MAX)
            elif base_yaw is None and time.time() - cal_t0 > CAL_SECONDS * 6:
                write_live({"error": "no_face_during_calibration"})
                break

            # ---- movil
            if detector is not None and t0 >= next_det:
                next_det = t0 + DET_EVERY
                try:
                    dres = detector.detect(image)
                    best = max((c.score for d in dres.detections for c in d.categories), default=0.0)
                    if best >= PHONE_SCORE:
                        phone_until, phone_score = t0 + PHONE_HOLD, best
                except Exception:
                    pass
            phone = t0 < phone_until

            write_live({"face": face, "on_screen": bool(on_screen), "phone": bool(phone),
                        "calibrating": base_yaw is None, "yaw_dev": round(yaw_dev, 3),
                        "pitch_dev": round(pitch_dev, 3), "eyes_down": round(down, 2),
                        "eyes_side": round(side, 2), "phone_score": round(phone_score, 2),
                        "detector": detector is not None})

            if show:
                txt = ("CALIBRANDO" if base_yaw is None else
                       f"{'MIRANDO' if on_screen else 'FUERA'}  yaw{yaw_dev:+.2f} pit{pitch_dev:+.2f} "
                       f"abajo{down:.2f} lado{side:.2f}")
                cv2.putText(frame, txt, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                            (0, 255, 0) if on_screen else (0, 0, 255), 2)
                cv2.putText(frame, f"cara:{face} movil:{phone} ({phone_score:.2f})", (10, 52),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255) if phone else (255, 255, 255), 2)
                cv2.imshow("Atencion (Q = salir)", frame)
                if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                    break
            time.sleep(max(0.0, period - (time.time() - t0)))
    except KeyboardInterrupt:
        pass
    finally:
        try:
            cap.release()
            cv2.destroyAllWindows()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
