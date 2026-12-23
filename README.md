# Multimedia desde Gmail a Holyrics

Revisa cada minuto un Gmail dedicado a multimedia. Cuando llega un mail de un remitente autorizado con imágenes o videos adjuntos:

- **Imágenes** (jpg, png, webp, heic, bmp, gif...): se validan por contenido, se corrige la rotación y se encajan completas en **1920x1080** con bandas negras. Quedan en `.png` si el original era PNG y en `.jpg` en el resto de los casos.
- **Videos** (mov, avi, mkv, wmv, webm, mp4...): se validan con `ffprobe` y quedan siempre en **`.mp4` H.264 + AAC**. Si los codecs ya sirven solo se cambia el contenedor, sin perder calidad.
- **Nombres**: sin tildes, sin espacios ni caracteres raros, en minúsculas. Si ya existe uno igual se agrega `-2`, `-3`, etc.
- Se copian a las carpetas de imágenes y videos de Holyrics.

En Gmail cada mail queda etiquetado como `Procesados`, `Con errores` (algún archivo falló o no tenía multimedia) o `Rechazados` (remitente no autorizado). Todo queda registrado en `logs/automatizacion.log`.

## Puesta en marcha

1. Instalar [Python 3](https://www.python.org/downloads/) marcando "Add python.exe to PATH".
2. Instalar ffmpeg: `winget install Gyan.FFmpeg` (o descargarlo y poner la ruta de `ffmpeg.exe` y `ffprobe.exe` en el `.env`).
3. En la cuenta de Gmail de multimedia:
   - Activar la [verificación en 2 pasos](https://myaccount.google.com/signinoptions/two-step-verification).
   - Crear una [contraseña de aplicación](https://myaccount.google.com/apppasswords).
   - En Gmail, Configuración > Reenvío y correo POP/IMAP > Habilitar IMAP.
4. Copiar `.env.example` a `.env` y completarlo. Confirmar en esa PC dónde guarda Holyrics sus imágenes y videos (en la instalación típica, `C:\Holyrics\Holyrics\files\media\image` y `...\media\video`).
5. Instalar dependencias y probar:

   ```powershell
   python -m pip install -r requirements.txt
   python main.py --probar "C:\ruta\anuncio.jpeg" "C:\ruta\video.mov"
   python main.py --una-vez
   ```

6. Dejarlo corriendo siempre: ejecutar `.\instalar_tarea.ps1`. Arranca solo al iniciar sesión y se reinicia si se corta.

## Cómo saber qué está haciendo

- **Avisos de Windows**: aparecen al arrancar, al recibir un mail ("procesando..."), al terminar ("Listo en Holyrics" con los nombres de los archivos), si un mail se rechaza y si falla la conexión con Gmail (una sola vez por problema).
- **`estado.txt`**: se actualiza en cada revisión (cada 15 s) con la hora de la última revisión y el último mail procesado. Si la hora es vieja, la automatización no está corriendo.
- **`logs/automatizacion.log`**: detalle completo. Para verlo en vivo: `Get-Content logs\automatizacion.log -Wait -Tail 20`.

## Uso

Mandar un mail a la cuenta de multimedia, desde un remitente autorizado, con las imágenes o videos adjuntos. En uno o dos minutos aparecen en Holyrics.

## A tener en cuenta

- Gmail limita los adjuntos a 25 MB. Los videos más pesados llegan como link de Google Drive: quedan anotados en el log pero hay que bajarlos a mano.
- Las imágenes cuyo lado más largo mide menos de 400 px se ignoran para no importar logos de firmas (`LADO_MINIMO_IMAGEN_PX` en el `.env`).
- Para reprocesar un mail: quitarle la etiqueta en Gmail y marcarlo como no leído.
- El filtro de remitentes se basa en el campo "De" del mail; usar una cuenta de multimedia que no se publique.
