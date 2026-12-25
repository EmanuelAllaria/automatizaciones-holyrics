import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

_FORMATOS_DE_IMAGEN = ("image2", "_pipe", "gif", "apng", "webp")
_SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_qsv_ok: bool | None = None


class ErrorVideo(Exception):
    pass


@dataclass(frozen=True)
class InfoVideo:
    formato: str
    codec_video: str
    codec_audio: str | None
    pix_fmt: str
    duracion: float | None = None

    @property
    def codecs_compatibles(self) -> bool:
        return (
            self.codec_video == "h264"
            and self.pix_fmt == "yuv420p"
            and self.codec_audio in (None, "aac")
        )


def ffmpeg_disponible(ffmpeg: str, ffprobe: str) -> bool:
    return bool(shutil.which(ffmpeg)) and bool(shutil.which(ffprobe))


def analizar_video(ruta: Path, ffprobe: str) -> InfoVideo | None:
    """Devuelve la info si el archivo es realmente un video, o None si no lo es."""
    try:
        resultado = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries",
             "format=format_name,duration:stream=codec_type,codec_name,pix_fmt",
             "-of", "json", str(ruta)],
            capture_output=True, text=True, timeout=120, creationflags=_SIN_VENTANA,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if resultado.returncode != 0:
        return None

    datos = json.loads(resultado.stdout or "{}")
    formato = datos.get("format", {}).get("format_name", "")
    if any(f in formato for f in _FORMATOS_DE_IMAGEN):
        return None

    streams = datos.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video:
        return None
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    try:
        duracion = float(datos.get("format", {}).get("duration") or 0) or None
    except (TypeError, ValueError):
        duracion = None
    return InfoVideo(
        formato=formato,
        codec_video=video.get("codec_name", ""),
        codec_audio=audio.get("codec_name") if audio else None,
        pix_fmt=video.get("pix_fmt", ""),
        duracion=duracion,
    )


def qsv_disponible(ffmpeg: str) -> bool:
    global _qsv_ok
    if _qsv_ok is None:
        prueba = subprocess.run(
            [ffmpeg, "-hide_banner", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=1",
             "-t", "0.2", "-c:v", "h264_qsv", "-f", "null", "-"],
            capture_output=True, creationflags=_SIN_VENTANA,
        )
        _qsv_ok = prueba.returncode == 0
    return _qsv_ok


def _comando_conversion(ffmpeg: str, origen: Path, salida: Path, info: InfoVideo, rapido_qsv: bool) -> list[str]:
    comando = [ffmpeg, "-y", "-v", "error", "-i", str(origen), "-map", "0:v:0", "-map", "0:a:0?"]
    if info.codecs_compatibles:
        comando += ["-c", "copy"]
    elif rapido_qsv:
        comando += [
            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2,format=nv12",
            "-c:v", "h264_qsv", "-preset", "faster", "-global_quality", "23",
            "-c:a", "aac", "-b:a", "192k",
        ]
    else:
        comando += [
            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
        ]
    comando += ["-movflags", "+faststart", str(salida)]
    return comando


def convertir_video(origen: Path, info: InfoVideo, destino_sin_ext: Path, ffmpeg: str) -> Path:
    """Deja el video como MP4 H.264/AAC. Si los codecs ya sirven, solo cambia el contenedor sin recodificar."""
    salida = destino_sin_ext.with_suffix(".mp4")
    usar_qsv = (not info.codecs_compatibles) and qsv_disponible(ffmpeg)
    resultado = subprocess.run(
        _comando_conversion(ffmpeg, origen, salida, info, usar_qsv),
        capture_output=True, text=True, creationflags=_SIN_VENTANA,
    )
    if resultado.returncode != 0 and usar_qsv:
        salida.unlink(missing_ok=True)
        resultado = subprocess.run(
            _comando_conversion(ffmpeg, origen, salida, info, False),
            capture_output=True, text=True, creationflags=_SIN_VENTANA,
        )
    if resultado.returncode != 0:
        salida.unlink(missing_ok=True)
        raise ErrorVideo(resultado.stderr.strip()[-1000:] or "ffmpeg falló sin mensaje")
    return salida
