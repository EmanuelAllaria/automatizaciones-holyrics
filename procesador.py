import logging
import shutil
import uuid
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from config import Config
from destino import mover_a_holyrics
from nombres import limpiar_base
from procesar_imagen import convertir_imagen, medir_imagen
from procesar_video import ErrorVideo, analizar_video, convertir_video, ffmpeg_disponible, qsv_disponible
from tiempos import estimar_recode, texto_duracion, texto_espera

log = logging.getLogger("holyrics")


class Estado(Enum):
    PROCESADO = "procesado"
    IGNORADO = "ignorado"
    DESCARTADO = "descartado"
    ERROR = "error"


@dataclass(frozen=True)
class Resultado:
    estado: Estado
    detalle: str
    destino: Path | None = None


def procesar_archivo(origen: Path, nombre_original: str, cfg: Config) -> Resultado:
    """Valida el contenido real del archivo, lo convierte y lo deja en la carpeta de Holyrics."""
    base = limpiar_base(nombre_original)
    trabajo = cfg.carpeta_trabajo / uuid.uuid4().hex
    trabajo.mkdir(parents=True, exist_ok=True)
    try:
        tamano = medir_imagen(origen)
        if tamano:
            if max(tamano) < cfg.lado_minimo_imagen_px:
                return Resultado(Estado.IGNORADO, f"imagen de {tamano[0]}x{tamano[1]} px, probablemente logo de firma")
            convertida = convertir_imagen(origen, trabajo / base)
            final = mover_a_holyrics(convertida, cfg.carpeta_imagenes, base)
            return Resultado(Estado.PROCESADO, "imagen 1920x1080", final)

        if not ffmpeg_disponible(cfg.ffmpeg, cfg.ffprobe):
            return Resultado(Estado.ERROR, "no es imagen y ffmpeg/ffprobe no están instalados para revisar si es video")

        info = analizar_video(origen, cfg.ffprobe)
        if info is None:
            return Resultado(Estado.DESCARTADO, "no es una imagen ni un video válido")

        if info.codecs_compatibles:
            log.info(
                "Preparando video %s (%s): ya está en H.264, tarda %s",
                nombre_original, texto_duracion(info.duracion), texto_espera(5),
            )
        else:
            qsv = qsv_disponible(cfg.ffmpeg)
            log.info(
                "Recodificando video %s desde %s (%s): %s",
                nombre_original,
                info.codec_video,
                texto_duracion(info.duracion),
                texto_espera(estimar_recode(info.duracion, qsv)),
            )
        convertido = convertir_video(origen, info, trabajo / base, cfg.ffmpeg)
        final = mover_a_holyrics(convertido, cfg.carpeta_videos, base)
        accion = "sin recodificar" if info.codecs_compatibles else f"recodificado desde {info.codec_video}"
        return Resultado(Estado.PROCESADO, f"video mp4 ({accion})", final)
    except ErrorVideo as e:
        return Resultado(Estado.ERROR, f"ffmpeg falló: {e}")
    except Exception as e:
        log.exception("Error inesperado procesando %s", nombre_original)
        return Resultado(Estado.ERROR, f"error inesperado: {e}")
    finally:
        shutil.rmtree(trabajo, ignore_errors=True)
