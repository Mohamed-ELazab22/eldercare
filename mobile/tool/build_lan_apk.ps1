# Builds the release APK for the demo on the local network (M9, ADR-032).
#
#   .\tool\build_lan_apk.ps1 -ServerIp 192.168.137.1 -TlsDir D:\ElderCare-Data\tls
#
# The app will call https://<ServerIp>:<Port>/api/v1 and trust only the certificate
# authority in <TlsDir>\ca.crt (made by `python -m app.lan_cert ca` in backend/).
# Only the public ca.crt is read; the private keys stay where they are.
# Output: build\app\outputs\flutter-apk\app-release.apk
param(
    [Parameter(Mandatory = $true)][string]$ServerIp,
    [Parameter(Mandatory = $true)][string]$TlsDir,
    [int]$Port = 8443
)
$ErrorActionPreference = 'Stop'

$parsed = $null
if (-not [System.Net.IPAddress]::TryParse($ServerIp, [ref]$parsed)) {
    throw "$ServerIp is not an IP address."
}
$caPath = Join-Path $TlsDir 'ca.crt'
if (-not (Test-Path $caPath)) {
    throw "No ca.crt in $TlsDir; run 'python -m app.lan_cert ca --dir $TlsDir' in backend first."
}
$ca = [Convert]::ToBase64String([IO.File]::ReadAllBytes($caPath))
$baseUrl = "https://${ServerIp}:${Port}/api/v1"

Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    flutter gen-l10n
    if ($LASTEXITCODE -ne 0) { throw 'flutter gen-l10n failed.' }
    flutter build apk --release "--dart-define=API_BASE_URL=$baseUrl" "--dart-define=API_CA_CERT=$ca"
    if ($LASTEXITCODE -ne 0) { throw 'flutter build apk failed.' }
    Write-Output "Built for $baseUrl : build\app\outputs\flutter-apk\app-release.apk"
}
finally {
    Pop-Location
}
