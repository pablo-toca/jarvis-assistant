"""
MUSIC ID - "Jarvis, ¿qué canción es esta?" (reconocimiento tipo Shazam, gratis y sin cuenta)
-----------------------------------------------------------------------------------------
Graba unos segundos del micrófono (o del audio del PC si tienes `soundcard`) y se lo pasa a
`shazamio`, que usa el reconocedor de Shazam. Instalación:   py -m pip install shazamio
(opcional, para oír lo que suena EN el PC sin micrófono:      py -m pip install soundcard)
"""
import asyncio
import io
import re
import wave
from urllib.parse import quote_plus
from urllib.request import Request, urlopen

RATE = 44100


def to_wav(samples, rate=RATE):
    """samples: array numpy int16 (n,) o (n, canales) -> bytes WAV mono."""
    import numpy as np
    a = np.asarray(samples)
    if a.ndim > 1:
        a = a.mean(axis=1)
    if a.dtype != np.int16:
        a = (np.clip(a, -1.0, 1.0) * 32767).astype(np.int16) if a.dtype.kind == "f" else a.astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(a.tobytes())
    return buf.getvalue()


def level(samples):
    """Volumen medio (0 a 1) para avisar de que no se oye nada."""
    import numpy as np
    a = np.asarray(samples, dtype="float64")
    if a.size == 0:
        return 0.0
    if a.dtype.kind in "iu" or abs(a).max() > 1.5:
        a = a / 32768.0
    return float(np.sqrt(np.mean(a ** 2)))


def record_mic(seconds=8, rate=RATE):
    import sounddevice as sd
    data = sd.rec(int(seconds * rate), samplerate=rate, channels=1, dtype="int16")
    sd.wait()
    return data


def record_loopback(seconds=8, rate=RATE):
    """Audio que sale por los altavoces del PC (necesita `soundcard`). Devuelve None si no se puede."""
    try:
        import soundcard as sc
        spk = sc.default_speaker()
        mic = sc.get_microphone(id=str(spk.name), include_loopback=True)
        with mic.recorder(samplerate=rate) as rec:
            return rec.record(numframes=int(seconds * rate))
    except Exception:
        return None


def parse_result(out):
    """Respuesta de shazamio -> {'title','artist','url'} o None si no la reconoce."""
    track = (out or {}).get("track") if isinstance(out, dict) else None
    if not track or not track.get("title"):
        return None
    return {"title": track.get("title", ""), "artist": track.get("subtitle", ""), "url": track.get("url", "")}


async def _recognize(wav_bytes):
    from shazamio import Shazam
    s = Shazam()
    fn = getattr(s, "recognize", None) or getattr(s, "recognize_song")
    return await fn(wav_bytes)


def recognize(wav_bytes, timeout=30):
    loop = asyncio.new_event_loop()
    try:
        return parse_result(loop.run_until_complete(asyncio.wait_for(_recognize(wav_bytes), timeout)))
    finally:
        loop.close()


def first_video_id(html):
    """Primer vídeo de una página de resultados de YouTube."""
    m = re.search(r'"videoId":"([\w-]{11})"', html or "")
    return m.group(1) if m else None


def youtube_url(query, timeout=8):
    """URL del primer resultado (se reproduce solo al abrirla). Si falla, la página de búsqueda."""
    search = "https://www.youtube.com/results?search_query=" + quote_plus(query)
    try:
        req = Request(search, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "es-ES,es;q=0.9"})
        vid = first_video_id(urlopen(req, timeout=timeout).read().decode("utf-8", "ignore"))
        if vid:
            return f"https://www.youtube.com/watch?v={vid}"
    except Exception:
        pass
    return search
