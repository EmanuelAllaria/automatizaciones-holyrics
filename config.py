import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Config:
    gmail_usuario: str
    gmail_contrasena_app: str
    remitentes_autorizados: frozenset[str]
    carpeta_imagenes: Path
    carpeta_videos: Path
    intervalo_segundos: int
    ffmpeg: str
    ffprobe: str
    lado_minimo_imagen_px: int
    carpeta_trabajo: Path


def _resolver_exe(configurado: str, nombre: str) -> str:
    """Si el ejecutable no está en el PATH de este proceso, lo busca donde winget instala ffmpeg."""
    if shutil.which(configurado):
        return configurado
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet"
    candidatos = [
        *(base / "Links").glob(f"{nombre}.exe"),
        *(base / "Packages").glob(f"*FFmpeg*/**/bin/{nombre}.exe"),
        *Path("C:/ffmpeg/bin").glob(f"{nombre}.exe"),
    ]
    return str(candidatos[0]) if candidatos else configurado


def _requerida(nombre: str) -> str:
    valor = os.getenv(nombre, "").strip()
    if not valor:
        raise SystemExit(f"Falta la variable {nombre} en el archivo .env")
    return valor


def cargar_config(requiere_gmail: bool = True) -> Config:
    load_dotenv(RAIZ / ".env")

    remitentes = frozenset(
        r.strip().lower()
        for r in os.getenv("REMITENTES_AUTORIZADOS", "").split(",")
        if r.strip()
    )
    if requiere_gmail and not remitentes:
        raise SystemExit("REMITENTES_AUTORIZADOS está vacío en el archivo .env")

    return Config(
        gmail_usuario=_requerida("GMAIL_USUARIO") if requiere_gmail else os.getenv("GMAIL_USUARIO", ""),
        gmail_contrasena_app=(
            _requerida("GMAIL_CONTRASENA_APP").replace(" ", "")
            if requiere_gmail
            else os.getenv("GMAIL_CONTRASENA_APP", "")
        ),
        remitentes_autorizados=remitentes,
        carpeta_imagenes=Path(_requerida("CARPETA_IMAGENES_HOLYRICS")),
        carpeta_videos=Path(_requerida("CARPETA_VIDEOS_HOLYRICS")),
        intervalo_segundos=int(os.getenv("INTERVALO_SEGUNDOS", "15")),
        ffmpeg=_resolver_exe(os.getenv("FFMPEG_PATH", "ffmpeg").strip() or "ffmpeg", "ffmpeg"),
        ffprobe=_resolver_exe(os.getenv("FFPROBE_PATH", "ffprobe").strip() or "ffprobe", "ffprobe"),
        lado_minimo_imagen_px=int(os.getenv("LADO_MINIMO_IMAGEN_PX", "400")),
        carpeta_trabajo=RAIZ / "trabajo",
    )
