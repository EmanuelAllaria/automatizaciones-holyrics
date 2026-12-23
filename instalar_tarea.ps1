# Registra la automatizacion para que arranque sola al iniciar sesion en Windows.
# Uso: clic derecho > "Ejecutar con PowerShell", o desde una terminal: .\instalar_tarea.ps1

$ErrorActionPreference = "Stop"
$nombreTarea = "Holyrics - Multimedia desde Gmail"
$carpeta = $PSScriptRoot

$pythonw = $null
foreach ($python in Get-Command python.exe -All -ErrorAction SilentlyContinue) {
    $candidato = Join-Path (Split-Path $python.Source) "pythonw.exe"
    if (-not (Test-Path $candidato)) { continue }
    & $python.Source -c "import dotenv, PIL" 2>$null
    if ($LASTEXITCODE -eq 0) { $pythonw = $candidato; break }
}
if (-not $pythonw) {
    throw "No se encontro un Python con las dependencias. Corre: python -m pip install -r requirements.txt"
}
Write-Host "Usando $pythonw"
if (-not (Test-Path (Join-Path $carpeta ".env"))) {
    throw "Falta el archivo .env. Copia .env.example a .env y completalo antes de instalar la tarea."
}

$accion = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$carpeta\main.py`"" -WorkingDirectory $carpeta
$disparador = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$ajustes = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $nombreTarea -Action $accion -Trigger $disparador -Settings $ajustes -Force | Out-Null
Start-ScheduledTask -TaskName $nombreTarea

Write-Host "Tarea '$nombreTarea' instalada y en ejecucion."
Write-Host "Los registros quedan en $carpeta\logs\automatizacion.log"
Write-Host "Para quitarla: Unregister-ScheduledTask -TaskName '$nombreTarea' -Confirm:`$false"
