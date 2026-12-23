#Requires -RunAsAdministrator
# Only for an empty, disposable Windows runner. Never overwrite an installation.
param([Parameter(Mandatory)][string]$Python, [Parameter(Mandatory)][string]$Wheels)
$ErrorActionPreference = 'Stop'
$windows = Join-Path (Split-Path -Parent $PSScriptRoot) 'windows'
$cfg = Join-Path $env:ProgramData 'modu-line'
# Keep this script ASCII for Windows PowerShell 5.1.
$dest = Join-Path $env:ProgramFiles ("Modu " + [char]0xC2DC + [char]0xD5D8)
if (!$env:GITHUB_ACTIONS -or (Test-Path -LiteralPath $cfg) -or (Test-Path -LiteralPath $dest) -or
    (Get-Service ModuLine,ModuCollector -ErrorAction SilentlyContinue)) { throw 'Expected an empty CI runner.' }
# A writable interpreter folder must be rejected before the first Python probe.
$unsafe = Join-Path $env:ProgramFiles 'Line ACL Fixture'
if (Test-Path -LiteralPath $unsafe) { throw 'Expected an unused ACL fixture folder.' }
New-Item -ItemType Directory -Path $unsafe | Out-Null
$probe = Join-Path $unsafe 'python.exe'
New-Item -ItemType File -Path $probe | Out-Null
& icacls.exe $unsafe /grant '*S-1-5-11:W'
if ($LASTEXITCODE) { throw 'Cannot configure the ACL fixture.' }
try {
    & "$windows\install.ps1" -Python $probe -Wheels $Wheels -Destination $dest
    throw 'Accepted an unprotected interpreter.'
} catch {
    if (!$_.Exception.Message.EndsWith($unsafe) -or $_.ScriptStackTrace -notmatch "Assert-LineItem") { throw }
} finally {
    Remove-Item -LiteralPath $probe
    Remove-Item -LiteralPath $unsafe
}

# Use a clean all-users location instead of granting trust to the hosted tool cache.
$base = Join-Path $env:ProgramFiles 'Line Test Python'
if (Test-Path -LiteralPath $base) { throw 'Expected an unused Python folder.' }
Copy-Item -LiteralPath (Split-Path -Parent $Python) -Destination $base -Recurse -Force
& icacls.exe $base /setowner '*S-1-5-32-544' /T /Q
if ($LASTEXITCODE) { throw 'Cannot protect the test interpreter.' }
$Python = Join-Path $base 'python.exe'
[IO.File]::AppendAllText($env:GITHUB_PATH, $base + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))

# CI only. The following pytest step also needs the same cold-start policy.
$power = 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power'
New-ItemProperty -LiteralPath $power -Name HiberbootEnabled -PropertyType DWord -Value 0 -Force | Out-Null
try {
    & "$windows\install.ps1" -Python $Python -Wheels $Wheels -Destination $dest
    $utf8 = [Text.UTF8Encoding]::new($false)
    [IO.File]::WriteAllText("$cfg\key.env", 'MODU_LINE_KEY=fixture', $utf8)
    $site = [IO.File]::ReadAllText("$cfg\site.toml", $utf8)
    $site = $site -replace '(?m)^certificate = .*$', ''
    $site = $site -replace '(?m)^inference_url = .*$', 'inference_url = "https://localhost:1/infer"'
    [IO.File]::WriteAllText("$cfg\site.toml", $site, $utf8)
    # Exercise the permission preflight without a vendor runtime or physical camera.
    [IO.File]::WriteAllBytes("$cfg\camera\producer.cti", [byte[]]@())
    foreach ($name in 'ModuLine','ModuCollector') {
        $svc = Get-CimInstance Win32_Service -Filter "Name='$name'"
        if ($svc.StartName -ne "NT SERVICE\$name") { throw "Wrong identity for $name" }
    }
    Start-Service ModuCollector
    Start-Service ModuLine
    foreach ($file in 'gateway-status.json','collector.log') {
        $path = "$cfg\state\$file"
        $until = [DateTime]::UtcNow.AddSeconds(45)
        while (!(Test-Path -LiteralPath $path)) {
            if ([DateTime]::UtcNow -gt $until) { throw "Missing $file" }
            Start-Sleep -Milliseconds 250
        }
    }
    foreach ($service in (Get-Service ModuLine,ModuCollector)) {
        if ($service.Status -ne 'Running' -or $service.StartType -ne 'Automatic') { throw $service.Name }
        $service.Dispose()
    }
    Stop-Service ModuLine
    Stop-Service ModuCollector
    $status = Get-Content -LiteralPath "$cfg\state\collector-status.json" -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($status.camera -ne 'down') { throw 'Collector shutdown did not flush status.' }
    # Installing again keeps the configuration and the key, and says so. Replacing them needs the switch.
    $kept = @{}
    foreach ($file in 'site.toml','camera.toml','key.env','camera.env') { $kept[$file] = [IO.File]::ReadAllText("$cfg\$file", $utf8) }
    foreach ($round in 'keep','replace') {
        & "$windows\uninstall.ps1"
        $again = "$dest $round"
        if (Test-Path -LiteralPath $again) { throw 'Expected an unused installation folder.' }
        $said = & "$windows\install.ps1" -Python $Python -Wheels $Wheels -Destination $again `
            -ReplaceConfiguration:($round -eq 'replace') 6>&1 | Out-String
        foreach ($file in $kept.Keys) {
            $same = [IO.File]::ReadAllText("$cfg\$file", $utf8) -ceq $kept[$file]
            if ($round -eq 'keep' -and (!$same -or !$said.Contains("$cfg\$file"))) { throw "Did not keep $file" }
            if ($round -eq 'replace') {
                $old = @(Get-ChildItem -LiteralPath $cfg -Filter "$file.before-*")
                if ($old.Count -ne 1 -or [IO.File]::ReadAllText($old[0].FullName, $utf8) -cne $kept[$file]) {
                    throw "Lost the previous $file"
                }
                if (@((Get-Acl -LiteralPath $old[0].FullName).Access).Count -ne 2) { throw "Others can read the previous $file" }
            }
        }
        if ($round -eq 'replace' -and (Get-Item -LiteralPath "$cfg\key.env").Length) { throw 'Did not replace key.env' }
    }
} finally {
    & "$windows\uninstall.ps1"
}
if (Get-Service ModuLine,ModuCollector -ErrorAction SilentlyContinue) { throw 'Service removal failed.' }
