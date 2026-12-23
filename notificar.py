import logging
import os
import subprocess
from datetime import datetime
from pathlib import Path

log = logging.getLogger("holyrics")
_SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_SCRIPT_TOAST = r"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$titulo = [System.Security.SecurityElement]::Escape($env:TOAST_TITULO)
$texto = [System.Security.SecurityElement]::Escape($env:TOAST_TEXTO)
$xml.LoadXml("<toast><visual><binding template='ToastGeneric'><text>$titulo</text><text>$texto</text></binding></visual></toast>")
$toast = New-Object Windows.UI.Notifications.ToastNotification $xml
$appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)
"""


def notificar(titulo: str, texto: str) -> None:
    """Muestra un aviso de Windows. Nunca interrumpe el procesamiento si falla."""
    try:
        entorno = {**os.environ, "TOAST_TITULO": titulo, "TOAST_TEXTO": texto}
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _SCRIPT_TOAST],
            env=entorno, creationflags=_SIN_VENTANA,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except OSError as e:
        log.warning("No se pudo mostrar el aviso de Windows: %s", e)


def escribir_estado(archivo: Path, lineas: list[str]) -> None:
    """Deja un archivo chico con lo último que hizo la automatización, fácil de abrir y leer."""
    try:
        archivo.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    except OSError:
        pass


def ahora() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
