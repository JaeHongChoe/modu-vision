# One hosted Windows machine becomes the owner's arrangement: a Linux system (WSL2, Ubuntu 22.04) runs the team server,
# and Windows reaches it by name through the port. Used by .github/workflows/windows-client.yml. CPU engine only.
param([string]$Distro = 'team', [string]$Name = 'vision.example.internal', [int]$Port = 8443)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$env:WSL_UTF8 = '1'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$work = Join-Path $env:RUNNER_TEMP 'linux-server'
New-Item -ItemType Directory -Force -Path $work | Out-Null
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed with $LASTEXITCODE" } }
function Inside($path) { '/mnt/' + $path.Substring(0, 1).ToLower() + ($path.Substring(2) -replace '\\', '/') }

$system = Get-CimInstance Win32_OperatingSystem
"$($system.Caption) $($system.Version)"
$image = Join-Path $work 'ubuntu.tar.gz'
Invoke-WebRequest -Uri 'https://cloud-images.ubuntu.com/wsl/releases/22.04/current/ubuntu-jammy-wsl-amd64-wsl.rootfs.tar.gz' -OutFile $image
wsl.exe --import $Distro (Join-Path $work 'disk') $image --version 2
Check 'wsl --import'
$here = Inside $PSScriptRoot
$repo = Inside (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
foreach ($file in 'linux_root.sh', 'linux_server.sh', 'linux_screens.sh', 'linux_forged.sh') {
  # The checkout on Windows may carry CRLF line ends.
  wsl.exe -d $Distro -u root -- bash -c "tr -d '\r' < '$here/$file' > /opt/$file && chmod 755 /opt/$file"
  Check "copying $file"
}
wsl.exe -d $Distro -u root -- bash /opt/linux_root.sh $Name
Check 'preparing Ubuntu'
wsl.exe --terminate $Distro
Start-Sleep 3
# WSL stops a distribution nobody uses, services included. A real Linux machine does not: hold it for the whole job.
Start-Process -FilePath wsl.exe -ArgumentList "-d $Distro -u root --exec sleep infinity" -WindowStyle Hidden
Start-Sleep 5
wsl.exe -d $Distro -u inspector -- bash /opt/linux_server.sh $repo $Name $Port
Check 'the server'

# The name of the server, and a name that was given neither to the server nor to its certificate.
$guest = (wsl.exe -d $Distro -u root -- hostname -I).Trim().Split(' ')[0]
Add-Content -Path "$env:SystemRoot\System32\drivers\etc\hosts" -Value "`r`n$guest $Name`r`n$guest other.example.internal"
$certificate = Join-Path $work 'server.crt'
wsl.exe -d $Distro -u inspector -- cat /home/inspector/.local/share/modu-team/tls/server.crt | Set-Content -Encoding ascii $certificate
$word = (wsl.exe -d $Distro -u inspector -- cat /home/inspector/first-word).Trim()
"::add-mask::$word"
"::add-mask::$guest"
@("MV_TEAM_URL=https://${Name}:$Port", "MV_TEAM_TEST_PASSWORD=$word", "MV_WINCLIENT_CERT=$certificate",
  "MV_WINCLIENT_ADDRESS=$guest", "MV_WINCLIENT_OUT=$(Join-Path $env:RUNNER_TEMP 'windows-client')") |
  Add-Content -Path $env:GITHUB_ENV
