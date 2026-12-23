# Trial instrument: can this Windows machine run WSL2, and does the Linux team server, installed there with its own
# installer, serve a browser on the Windows side? CPU engine only (hosted machines have no GPU). No product change.
param([string]$Name = 'trial')
$ErrorActionPreference = 'Continue'
$env:WSL_UTF8 = '1'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$work = Join-Path $env:RUNNER_TEMP 'wsl-trial'
New-Item -ItemType Directory -Force -Path $work | Out-Null
function Head($text) { ''; "==== $text" }
function Answers($address, $port = 8443) {
  $clock = [Diagnostics.Stopwatch]::StartNew()
  try {
    $page = Invoke-WebRequest -Uri "https://${address}:$port/" -SkipCertificateCheck -TimeoutSec 8
    "answer $($page.StatusCode) after $($clock.ElapsedMilliseconds) ms"
  } catch { "no answer: $($_.Exception.Message)" }
}
function Bash($user, $script, [string[]]$more = @()) {
  & wsl.exe -d $Name -u $user -- bash $script @more 2>&1 | ForEach-Object { "   | $_" }
  "   -> exit $LASTEXITCODE"
}

Head 'the machine and its WSL'
$system = Get-CimInstance Win32_OperatingSystem
"$($system.Caption) $($system.Version)"
Get-CimInstance Win32_Processor | ForEach-Object { "$($_.Name); $($_.NumberOfLogicalProcessors) processors" }
"hypervisor present: $((Get-CimInstance Win32_ComputerSystem).HypervisorPresent)"
wsl.exe --version
"exit $LASTEXITCODE"
wsl.exe --status
"exit $LASTEXITCODE"

Head 'a distribution as WSL2'
$image = Join-Path $work 'ubuntu.tar.gz'
Invoke-WebRequest -Uri 'https://cloud-images.ubuntu.com/wsl/releases/22.04/current/ubuntu-jammy-wsl-amd64-wsl.rootfs.tar.gz' -OutFile $image
"image $([math]::Round((Get-Item $image).Length / 1MB)) MB"
wsl.exe --import $Name (Join-Path $work 'disk') $image --version 2
"import as version 2: exit $LASTEXITCODE"
wsl.exe --list --verbose
wsl.exe -d $Name -u root -- uname -a
if ($LASTEXITCODE -ne 0) { 'WSL2 does not start on this machine; the trial ends here.'; exit 0 }

$here = (Resolve-Path $PSScriptRoot).Path
$drive = $here.Substring(0, 1).ToLower()
$inside = '/mnt/' + $drive + ($here.Substring(2) -replace '\\', '/')
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
$repoInside = '/mnt/' + $repo.Substring(0, 1).ToLower() + ($repo.Substring(2) -replace '\\', '/')
# The checkout on Windows may carry CRLF line ends: a script is copied without them before it runs.
foreach ($file in 'wsl_root.sh', 'wsl_install.sh', 'wsl_unit.sh', 'wsl_after.sh') {
  wsl.exe -d $Name -u root -- bash -c "tr -d '\r' < '$inside/$file' > /opt/$file && chmod 755 /opt/$file"
}
Head 'preparing Ubuntu (systemd, a service account, tools)'
Bash root /opt/wsl_root.sh
wsl.exe --terminate $Name
Start-Sleep 3
Head 'the installer of the product, as the service account'
Bash inspector /opt/wsl_install.sh @($repoInside)

Head 'the service unit under this systemd: which setting it refuses, and the server without it'
Bash inspector /opt/wsl_unit.sh

Head 'from the Windows side'
"localhost: $(Answers 'localhost')"
$route = Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Sort-Object { $_.RouteMetric + $_.InterfaceMetric } | Select-Object -First 1
$own = (Get-NetIPAddress -AddressFamily IPv4 -InterfaceIndex $route.InterfaceIndex | Select-Object -First 1).IPAddress
"this machine's own network address (what another PC would use), before any forwarding: $(Answers $own)"
$guest = (wsl.exe -d $Name -u root -- hostname -I).Trim().Split(' ')[0]
netsh interface portproxy add v4tov4 listenaddress=$own listenport=8443 connectaddress=$guest connectport=8443 | Out-Null
"the same address after netsh portproxy: $(Answers $own)"

Head 'first use from a browser on Windows against the server in WSL2'
$env:MV_TEAM_URL = 'https://localhost:8443'
$env:MV_TEAM_TEST_PASSWORD = (wsl.exe -d $Name -u inspector -- cat /home/inspector/trial-word).Trim()
Push-Location web
node node_modules/@playwright/test/cli.js test -c playwright.team.config.ts e2e-team/team.spec.ts --reporter=line
"playwright exit $LASTEXITCODE"
Pop-Location

Head 'nobody holds a WSL window: is the server still there?'
foreach ($wait in 20, 40, 60) {
  Start-Sleep $wait
  "after another $wait s: $(Answers 'localhost'); $((wsl.exe --list --running --quiet) -join ' ')"
}
Head 'after wsl --shutdown (as a restart of Windows would leave it)'
wsl.exe --shutdown
Start-Sleep 5
"nothing started WSL: $(Answers 'localhost')"
$clock = [Diagnostics.Stopwatch]::StartNew()
wsl.exe -d $Name -u root -- true
for ($n = 0; $n -lt 25 -and (Answers 'localhost') -notlike 'answer 200*'; $n++) { Start-Sleep 2 }
"one wsl command started the distribution; server: $(Answers 'localhost') ($([math]::Round($clock.Elapsed.TotalSeconds)) s)"
Head 'a scheduled task that needs no signed-in session starts the distribution and holds it'
wsl.exe --shutdown
Start-Sleep 5
$action = New-ScheduledTaskAction -Execute 'C:\Program Files\WSL\wsl.exe' -Argument "-d $Name -u root --exec sleep infinity"
$who = New-ScheduledTaskPrincipal -UserId "$env:COMPUTERNAME\$env:USERNAME" -LogonType S4U -RunLevel Highest
Register-ScheduledTask -TaskName modu-trial -Action $action -Principal $who | Out-Null
Start-ScheduledTask -TaskName modu-trial
for ($n = 0; $n -lt 20 -and (Answers 'localhost') -notlike 'answer 200*'; $n++) { Start-Sleep 2 }
"started by the task (not signed in): $(Answers 'localhost')"
Start-Sleep 60
"60 s later: $(Answers 'localhost'); task: $((Get-ScheduledTask modu-trial).State), last result $((Get-ScheduledTaskInfo modu-trial).LastTaskResult)"

Head 'service, backup, stop during a training, restore'
Bash inspector /opt/wsl_after.sh

Head 'mirrored networking instead of forwarding'
Stop-ScheduledTask -TaskName modu-trial; Unregister-ScheduledTask -TaskName modu-trial -Confirm:$false
netsh interface portproxy delete v4tov4 listenaddress=$own listenport=8443 | Out-Null
"[wsl2]`nnetworkingMode=mirrored`n" | Set-Content (Join-Path $env:USERPROFILE '.wslconfig')
wsl.exe --shutdown
Start-Sleep 9
New-NetFirewallHyperVRule -Name ModuTrial -DisplayName ModuTrial -Direction Inbound -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Protocol TCP -LocalPorts 8443 | Out-Null
$hold = Start-Process wsl.exe -ArgumentList '-d', $Name, '-u', 'root', '--exec', 'sleep', '300' -PassThru -WindowStyle Hidden
"mode in use: $(wsl.exe -d $Name -u root -- wslinfo --networking-mode)"
for ($n = 0; $n -lt 20 -and (Answers 'localhost') -notlike 'answer 200*'; $n++) { Start-Sleep 2 }
"localhost: $(Answers 'localhost'); own network address: $(Answers $own)"
Stop-Process -Id $hold.Id
exit 0
