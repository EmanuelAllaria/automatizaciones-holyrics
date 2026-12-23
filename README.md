# Multimedia desde Gmail a Holyrics

Revisa cada 15 segundos un Gmail dedicado a multimedia. Cuando llega un mail de un remitente autorizado con imágenes o videos adjuntos:

- **Imágenes** (jpg, png, webp, heic, bmp, gif...): se validan por contenido, se corrige la rotación y se encajan completas en **1920x1080** con bandas negras. Quedan en `.png` si el original era PNG y en `.jpg` en el resto de los casos.
- **Videos** (mov, avi, mkv, wmv, webm, mp4...): se validan con `ffprobe` y quedan siempre en **`.mp4` H.264 + AAC**. Si los codecs ya sirven solo se cambia el contenedor, sin perder calidad.
- **Nombres**: sin tildes, sin espacios ni caracteres raros, en minúsculas. Si ya existe uno igual se agrega `-2`, `-3`, etc.
- Se copian a las carpetas de imágenes y videos de Holyrics.

En Gmail cada mail queda etiquetado como `Procesados`, `Con errores` (algún archivo falló o no tenía multimedia) o `Rechazados` (remitente no autorizado). Todo queda registrado en `logs/automatizacion.log`.

## Puesta en marcha

Doble clic en **`instalar.bat`** (o `.\instalar_tarea.ps1` desde PowerShell). El script:

1. Busca Python 3.10 o mayor y, si no hay, instala Python 3.13 con winget.
2. Instala las dependencias de `requirements.txt`.
3. Instala ffmpeg con winget si no está.
4. Si falta el `.env` o sigue con los valores de ejemplo, lo crea, lo abre en el Bloc de notas junto con las páginas de Google y se detiene. Hay que hacer a mano (Google no permite automatizarlo):
   - Activar la [verificación en 2 pasos](https://myaccount.google.com/signinoptions/two-step-verification) en la cuenta de multimedia.
   - Crear una [contraseña de aplicación](https://myaccount.google.com/apppasswords) y pegarla en `GMAIL_CONTRASENA_APP`.
   - En Gmail, Configuración > Reenvío y correo POP/IMAP > Habilitar IMAP.
   - Completar remitentes y carpetas de Holyrics (en la instalación típica, `C:\Holyrics\Holyrics\files\media\image` y `...\media\video`), guardar y volver a correr `instalar.bat`.
5. Prueba la conexión con Gmail, registra la tarea programada y la arranca. Desde ahí arranca sola al iniciar sesión y se reinicia si se corta.

Se puede volver a correr las veces que haga falta: lo que ya está instalado no se reinstala.

Para probar archivos sueltos sin mail: `python main.py --probar "C:\ruta\anuncio.jpeg" "C:\ruta\video.mov"`.

## Cómo saber qué está haciendo

- **Avisos de Windows**: aparecen al arrancar, al recibir un mail ("procesando..."), al terminar ("Listo en Holyrics" con los nombres de los archivos), si un mail se rechaza y si falla la conexión con Gmail (una sola vez por problema).
- **`estado.txt`**: se actualiza en cada revisión (cada 15 s) con la hora de la última revisión y el último mail procesado. Si la hora es vieja, la automatización no está corriendo.
- **`logs/automatizacion.log`**: detalle completo. Para verlo en vivo: `Get-Content logs\automatizacion.log -Wait -Tail 20`.

## Uso

Mandar un mail a la cuenta de multimedia, desde un remitente autorizado, con las imágenes o videos adjuntos. En menos de un minuto aparecen en Holyrics (los videos que hay que recodificar pueden tardar más).

## A tener en cuenta

- Gmail limita los adjuntos a 25 MB. Los videos más pesados llegan como link de Google Drive: quedan anotados en el log pero hay que bajarlos a mano.
- Las imágenes cuyo lado más largo mide menos de 400 px se ignoran para no importar logos de firmas (`LADO_MINIMO_IMAGEN_PX` en el `.env`).
- Para reprocesar un mail: quitarle la etiqueta en Gmail y marcarlo como no leído.
- El filtro de remitentes se basa en el campo "De" del mail; usar una cuenta de multimedia que no se publique.
