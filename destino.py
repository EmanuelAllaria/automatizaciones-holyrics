import logging
import os
import shutil
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from nombres import nombre_disponible


def configurar_logs(carpeta_logs: Path) -> logging.Logger:
    carpeta_logs.mkdir(parents=True, exist_ok=True)
    formato = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S")

    archivo = RotatingFileHandler(
        carpeta_logs / "automatizacion.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8"
    )
    archivo.setFormatter(formato)
    handlers: list[logging.Handler] = [archivo]
    if sys.stderr:
        consola = logging.StreamHandler()
        consola.setFormatter(formato)
        handlers.append(consola)

    log = logging.getLogger("holyrics")
    log.setLevel(logging.INFO)
    log.handlers[:] = handlers
    return log


def mover_a_holyrics(archivo: Path, carpeta_destino: Path, base: str) -> Path:
    """Copia con extensión temporal y renombra al final para que Holyrics nunca vea un archivo a medias."""
    carpeta_destino.mkdir(parents=True, exist_ok=True)
    final = nombre_disponible(carpeta_destino, base, archivo.suffix)
    parcial = final.with_name(final.name + ".parcial")
    shutil.copy2(archivo, parcial)
    os.replace(parcial, final)
    archivo.unlink(missing_ok=True)
    return final
