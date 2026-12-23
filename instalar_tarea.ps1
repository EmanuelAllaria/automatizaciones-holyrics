# Instala todo lo necesario (Python, dependencias y ffmpeg) y registra la automatizacion
# para que arranque sola al iniciar sesion en Windows. Se puede correr las veces que haga falta.
# Uso: clic derecho > "Ejecutar con PowerShell", o desde una terminal: .\instalar_tarea.ps1

# En Windows PowerShell 5.1 "Stop" corta el script cuando python/winget escriben en stderr,
# asi que los errores se manejan explicitamente con throw.
$ErrorActionPreference = "Continue"
$nombreTarea = "Holyrics - Multimedia desde Gmail"
$carpeta = $PSScriptRoot
$versionPython = "3.13"

function Pausa { Read-Host "`nPresiona Enter para cerrar" | Out-Null }

trap {
    Write-Host "`nERROR: $_" -ForegroundColor Red
    Pausa
    exit 1
}

function Paso($texto) { Write-Host "`n==> $texto" -ForegroundColor Cyan }

function Actualizar-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                [Environment]::GetEnvironmentVariable("Path", "User")
}

function Requiere-Winget {
    if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) {
        throw "No esta winget (Instalador de aplicaciones de Microsoft). Instalalo desde Microsoft Store y volve a correr este script."
    }
}

function Instalar-ConWinget($id) {
    Requiere-Winget
    winget install --id $id -e --silent --scope user --accept-source-agreements --accept-package-agreements
    if ($LASTEXITCODE -ne 0) {
        winget install --id $id -e --silent --accept-source-agreements --accept-package-agreements
    }
    Actualizar-Path
}

# Devuelve los python.exe reales (sin el atajo de Microsoft Store) con version 3.10 o mayor.
function Buscar-Pythons {
    $rutas = @()
    $rutas += Get-Command python.exe -All -ErrorAction SilentlyContinue | ForEach-Object { $_.Source }
    $rutas += Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe", "C:\Python3*\python.exe", "C:\Program Files\Python3*\python.exe" -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName }
    foreach ($ruta in $rutas | Select-Object -Unique) {
        if ($ruta -like "*\WindowsApps\*") { continue }
        if (-not (Test-Path (Join-Path (Split-Path $ruta) "pythonw.exe"))) { continue }
        & $ruta -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>$null
        if ($LASTEXITCODE -eq 0) { $ruta }
    }
}

function Tiene-Dependencias($python) {
    & $python -c "import dotenv, PIL, pillow_heif" 2>$null
    return $LASTEXITCODE -eq 0
}

# ---------------------------------------------------------------- Python
Paso "Buscando Python"
Actualizar-Path
$pythons = @(Buscar-Pythons)
$python = $pythons | Where-Object { Tiene-Dependencias $_ } | Select-Object -First 1
if (-not $python) { $python = $pythons | Select-Object -First 1 }

if (-not $python) {
    Write-Host "No hay Python instalado. Instalando Python $versionPython (puede tardar unos minutos)..."
    Instalar-ConWinget "Python.Python.$versionPython"
    $python = @(Buscar-Pythons) | Select-Object -First 1
    if (-not $python) { throw "Python se instalo pero no se encuentra. Cerra esta ventana y volve a correr el script." }
}
Write-Host "Usando $python"

# ---------------------------------------------------------------- Dependencias
Paso "Instalando dependencias de Python"
if (Tiene-Dependencias $python) {
    Write-Host "Ya estaban instaladas."
} else {
    & $python -m pip install --disable-pip-version-check -q -r (Join-Path $carpeta "requirements.txt")
    if (-not (Tiene-Dependencias $python)) { throw "No se pudieron instalar las dependencias de requirements.txt" }
    Write-Host "Listo."
}
$pythonw = Join-Path (Split-Path $python) "pythonw.exe"

# ---------------------------------------------------------------- ffmpeg
Paso "Buscando ffmpeg"
$ffmpegWinget = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\*FFmpeg*\*\bin\ffprobe.exe" -ErrorAction SilentlyContinue
if ((Get-Command ffprobe.exe -ErrorAction SilentlyContinue) -or $ffmpegWinget) {
    Write-Host "Ya estaba instalado."
} else {
    Write-Host "Instalando ffmpeg (puede tardar unos minutos)..."
    Instalar-ConWinget "Gyan.FFmpeg"
    Write-Host "Listo."
}

# ---------------------------------------------------------------- .env
Paso "Revisando la configuracion (.env)"
$env_ = Join-Path $carpeta ".env"
$sinCompletar = (-not (Test-Path $env_)) -or (Select-String -Path $env_ -Pattern "abcdabcdabcdabcd|multimedia\.iglesia@gmail\.com" -Quiet)
if ($sinCompletar) {
    if (-not (Test-Path $env_)) { Copy-Item (Join-Path $carpeta ".env.example") $env_ -ErrorAction Stop }
    Write-Host "Falta completar el .env con la cuenta de Gmail. Se abren el archivo y las paginas de Google:" -ForegroundColor Yellow
    Write-Host " 1. Activar la verificacion en 2 pasos de la cuenta de multimedia."
    Write-Host " 2. Crear una contrasena de aplicacion y pegarla en GMAIL_CONTRASENA_APP."
    Write-Host " 3. En Gmail: Configuracion > Reenvio y correo POP/IMAP > Habilitar IMAP."
    Write-Host " 4. Completar remitentes y carpetas de Holyrics, guardar y volver a correr este script."
    Start-Process "https://myaccount.google.com/signinoptions/two-step-verification"
    Start-Process "https://myaccount.google.com/apppasswords"
    Start-Process notepad.exe $env_
    Pausa
    exit 1
}
Write-Host "Completo."

# ---------------------------------------------------------------- Prueba de conexion
Paso "Probando la conexion con Gmail"
$tareaExistente = Get-ScheduledTask -TaskName $nombreTarea -ErrorAction SilentlyContinue
if ($tareaExistente) { Stop-ScheduledTask -TaskName $nombreTarea }
Push-Location $carpeta
& $python main.py --una-vez
Pop-Location
$ultimo = Get-Content (Join-Path $carpeta "estado.txt") -ErrorAction SilentlyContinue | Select-String "Estado:"
if ($ultimo -match "PROBLEMA") {
    Write-Host "Ojo: la prueba con Gmail fallo. Revisa usuario y contrasena de aplicacion en el .env. La tarea se instala igual." -ForegroundColor Yellow
}

# ---------------------------------------------------------------- Tarea programada
Paso "Registrando el arranque automatico"
$accion = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$carpeta\main.py`"" -WorkingDirectory $carpeta
$disparador = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$ajustes = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $nombreTarea -Action $accion -Trigger $disparador -Settings $ajustes -Force -ErrorAction Stop | Out-Null
Start-ScheduledTask -TaskName $nombreTarea -ErrorAction Stop

Write-Host "`nTarea '$nombreTarea' instalada y en ejecucion." -ForegroundColor Green
Write-Host "Estado:    $carpeta\estado.txt"
Write-Host "Registros: $carpeta\logs\automatizacion.log"
Write-Host "Apagar:    Stop-ScheduledTask -TaskName '$nombreTarea'"
Write-Host "Quitar:    Unregister-ScheduledTask -TaskName '$nombreTarea' -Confirm:`$false"
Pausa
