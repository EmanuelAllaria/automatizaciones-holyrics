import re
import unicodedata
from datetime import datetime
from pathlib import Path


def limpiar_base(nombre_original: str) -> str:
    """Devuelve el nombre sin extensión, sin tildes, en minúsculas y solo con a-z 0-9 - _."""
    base = Path(nombre_original or "").stem
    base = unicodedata.normalize("NFKD", base)
    base = "".join(c for c in base if not unicodedata.combining(c))
    base = base.lower()
    base = re.sub(r"\s+", "-", base)
    base = re.sub(r"[^a-z0-9_-]", "-", base)
    base = re.sub(r"-{2,}", "-", base).strip("-_")
    return base or f"archivo-{datetime.now():%Y%m%d-%H%M%S}"


def nombre_disponible(carpeta: Path, base: str, extension: str) -> Path:
    """Arma carpeta/base.ext y si ya existe agrega -2, -3, etc."""
    extension = "." + extension.lower().lstrip(".")
    candidato = carpeta / f"{base}{extension}"
    n = 2
    while candidato.exists():
        candidato = carpeta / f"{base}-{n}{extension}"
        n += 1
    return candidato
