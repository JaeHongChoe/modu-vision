#Requires -RunAsAdministrator
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Python,
    [Parameter(Mandatory)][string]$Wheels,
    [string]$Destination = (Join-Path $env:ProgramFiles 'Modu Line'),
    # Without this, an existing configuration or key file is always kept.
    [switch]$ReplaceConfiguration
)
$ErrorActionPreference = 'Stop'
$source = Split-Path -Parent $PSScriptRoot
$cfg = Join-Path $env:ProgramData 'modu-line'
$state = Join-Path $cfg 'state'
if (Get-Service -Name ModuLine,ModuCollector -ErrorAction SilentlyContinue) {
    throw '업그레이드 전에 기존 서비스 등록을 해제하십시오.'
}
if (Test-Path -LiteralPath $Destination) { throw '새 설치 폴더를 지정하십시오.' }

# Resolve service identities by SID before the services have been registered.
function Get-LineSid([string]$Name) {
    $sha = [Security.Cryptography.SHA1]::Create()
    try { $hash = $sha.ComputeHash([Text.Encoding]::Unicode.GetBytes($Name.ToUpperInvariant())) }
    finally { $sha.Dispose() }
    $parts = foreach ($i in 0..4) { [BitConverter]::ToUInt32($hash, 4 * $i) }
    return [Security.Principal.SecurityIdentifier]::new('S-1-5-80-' + ($parts -join '-'))
}

$admin = [Security.Principal.SecurityIdentifier]::new('S-1-5-32-544')
$system = [Security.Principal.SecurityIdentifier]::new('S-1-5-18')
$gateway = Get-LineSid 'ModuLine'
$collector = Get-LineSid 'ModuCollector'
$trusted = @($admin.Value, $system.Value, $gateway.Value, $collector.Value)

# The same rule as _safe() in gateway/line_platform.py; test_windows_scripts.py compares the two.
# -Ancestor: a folder above the item. -Installed: the base Python, which an all-users installer
# puts below Program Files. Windows hands its servicing account full control there, as it does on
# Program Files itself. What this script creates never gets that exception.
function Assert-LineItem([string]$Path, [switch]$Ancestor, [switch]$Shallow, [switch]$Installed) {
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "연결 지점은 사용할 수 없습니다. $Path" }
    $acl = Get-Acl -LiteralPath $Path
    $sd = [Security.AccessControl.RawSecurityDescriptor]::new($acl.GetSecurityDescriptorBinaryForm(), 0)
    $allowed = $trusted
    if ($Ancestor -or $Installed) { $allowed = $trusted + (Get-LineSid 'TrustedInstaller').Value }
    if ($sd.Owner.Value -notin $allowed -or $null -eq $sd.DiscretionaryAcl) {
        throw "기존 경로의 소유자와 접근 권한을 확인하십시오. $Path"
    }
    $mask = if ($Ancestor) { 0xD0040 } else { 0xD0156 }
    foreach ($ace in $sd.DiscretionaryAcl) {
        # Windows PowerShell 5.1 has no -band for two enums on a byte.
        if ([int]$ace.AceFlags -band [int][Security.AccessControl.AceFlags]::InheritOnly) {
            # Applies to future children, not to this item. CREATOR OWNER is whoever creates the
            # child, and the other entries let only allowed accounts create one here.
            if ($Ancestor -or ($Installed -and $ace.SecurityIdentifier.Value -eq 'S-1-3-0')) { continue }
        }
        if ($ace.AceType.ToString() -ne 'AccessAllowed' -or
            ($ace.SecurityIdentifier.Value -notin $allowed -and
             (($ace.AccessMask -band $mask) -or ($ace.AccessMask -band 0x10000000) -or
              (!$Ancestor -and ($ace.AccessMask -band 0x40000000))))) {
            throw "다른 계정($($ace.SecurityIdentifier))이 경로를 변경할 수 있습니다. $Path"
        }
    }
    if ($item.PSIsContainer -and !$Ancestor -and !$Shallow) {
        foreach ($child in (Get-ChildItem -LiteralPath $Path -Force)) { Assert-LineItem $child.FullName }
    }
}

function Set-LineAccess([string]$Path, [array]$Readers, [string]$Rights, [switch]$File) {
    if ($File) {
        $acl = [Security.AccessControl.FileSecurity]::new()
        $inherit = 'None'
    } else {
        $acl = [Security.AccessControl.DirectorySecurity]::new()
        $inherit = 'ContainerInherit,ObjectInherit'
    }
    $acl.SetAccessRuleProtection($true, $false)
    $acl.SetOwner($admin)
    foreach ($sid in $admin,$system) {
        $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($sid, 'FullControl', $inherit, 'None', 'Allow'))
    }
    foreach ($sid in $Readers) {
        $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($sid, $Rights, $inherit, 'None', 'Allow'))
    }
    if (!$File) {
        # Windows PowerShell 5.1 creates the directory with its protected DACL.
        # A racing creator may have won the name, so check ownership before Set-Acl.
        if (!(Test-Path -LiteralPath $Path)) { [IO.DirectoryInfo]::new($Path).Create($acl) }
        Assert-LineItem $Path
    }
    Set-Acl -LiteralPath $Path -AclObject $acl
}

function Assert-LineParents([string]$root) {
    if ($root -notmatch '^[A-Za-z]:[\\/]' -or $root -match '(^|[\\/])\.\.([\\/]|$)') {
        throw '로컬 절대 경로를 지정하십시오.'
    }
    $parent = [IO.Directory]::GetParent($root)
    while ($parent) {
        Assert-LineItem $parent.FullName -Ancestor
        $parent = $parent.Parent
    }
}
# Check the installation before running even the version probe as administrator.
Assert-LineParents $Python
if ([IO.Path]::GetFileName($Python) -ine 'python.exe') { throw '기본 Python 설치의 python.exe를 지정하십시오.' }
$base = [IO.Path]::GetDirectoryName($Python)
Assert-LineItem $base -Shallow -Installed
Assert-LineItem $Python -Installed
foreach ($dir in $base,([IO.Directory]::GetParent($base).FullName)) {
    if (Test-Path -LiteralPath (Join-Path $dir 'pyvenv.cfg')) { throw '가상 환경 대신 기본 Python 설치를 지정하십시오.' }
}
foreach ($name in 'Lib','DLLs','python313.dll') { Assert-LineItem (Join-Path $base $name) -Shallow -Installed }
& $Python -I -S -c "import os, sys, sysconfig; sys.exit(0 if sys.version_info[:2] == (3, 13) and sysconfig.get_platform() == 'win-amd64' and not sysconfig.get_config_var('Py_GIL_DISABLED') and os.path.samefile(sys.base_prefix, sys.argv[1]) else 1)" $base
if ($LASTEXITCODE) { throw '기본 위치에 설치한 일반 CPython 3.13 x64를 지정하십시오.' }

Assert-LineParents $Destination
Assert-LineParents $cfg
if (Test-Path -LiteralPath $cfg) { Assert-LineItem $cfg }
$both = @($gateway, $collector)
Set-LineAccess $Destination $both 'ReadAndExecute'
Set-LineAccess $cfg $both 'ReadAndExecute'
Set-LineAccess (Join-Path $cfg 'certs') $both 'ReadAndExecute'
Set-LineAccess (Join-Path $cfg 'camera') @($collector) 'ReadAndExecute'
Set-LineAccess (Join-Path $cfg 'opcua') @($gateway) 'ReadAndExecute'
Set-LineAccess (Join-Path $cfg 'opcua\trusted') @($gateway) 'ReadAndExecute'
foreach ($name in 'state','state\spool','state\spool\inspected','state\spool\discarded') {
    Set-LineAccess (Join-Path $cfg $name) $both 'Modify,DeleteSubdirectoriesAndFiles'
}
$venv = Join-Path $Destination 'venv'
& $Python -I -m venv $venv
if ($LASTEXITCODE) { throw 'Python 가상 환경을 만들지 못했습니다.' }
$exe = Join-Path $venv 'Scripts\python.exe'
$venvConfig = Join-Path $venv 'pyvenv.cfg'
Assert-LineParents $exe
Assert-LineItem $exe
Assert-LineItem $venv -Shallow
Assert-LineItem (Split-Path -Parent $exe) -Shallow
Assert-LineItem $venvConfig
$homes = @(foreach ($line in [IO.File]::ReadAllLines($venvConfig, [Text.Encoding]::UTF8)) {
    if ($line -match '^\s*home\s*=\s*(.+)$') { $Matches[1].Trim() }
})
if ($homes.Count -ne 1 -or $homes[0] -ine $base) { throw 'pyvenv.cfg의 home이 기본 Python 경로와 다릅니다.' }
Assert-LineParents $homes[0]
Assert-LineItem $homes[0] -Shallow -Installed
$lock = Join-Path $source 'gateway\constraints-windows-py313.txt'
& $exe -I -m pip install --no-index --find-links $Wheels --only-binary=:all: --require-hashes -r $lock
if ($LASTEXITCODE) { throw '휠을 설치하지 못했습니다.' }
foreach ($role in 'gateway','collector') {
    Copy-Item -LiteralPath (Join-Path $source $role) -Destination $Destination -Recurse
}
Copy-Item -LiteralPath (Join-Path $source 'python\modu_line') -Destination (Join-Path $Destination 'gateway') -Recurse
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
# Returns whether the file has to be written. An existing one stays, or is moved aside on request.
function Test-LineConfigurationNeeded([string]$Path) {
    if (!(Test-Path -LiteralPath $Path)) { return $true }
    Assert-LineItem $Path
    if (!$ReplaceConfiguration) {
        Write-Host "기존 설정을 그대로 둡니다. $Path"
        return $false
    }
    $old = "$Path.before-$stamp"
    for ($n = 2; Test-Path -LiteralPath $old; $n++) { $old = "$Path.before-$stamp-$n" }
    Move-Item -LiteralPath $Path -Destination $old
    # The moved file may hold a key. No service reads it any more.
    Set-LineAccess $old @() 'Read' -File
    Write-Host "기존 설정을 옮겼습니다. $old"
    return $true
}
foreach ($file in 'site.toml','camera.toml') {
    $target = Join-Path $cfg $file
    if (Test-LineConfigurationNeeded $target) {
        $role = if ($file -eq 'site.toml') { 'gateway' } else { 'collector' }
        $sample = [IO.File]::ReadAllText((Join-Path $source "$role\example.toml"), [Text.Encoding]::UTF8)
        $sample = $sample.Replace('/home/LINE_USER/.local/state/modu-line', $state.Replace('\','/'))
        $sample = $sample.Replace('/home/LINE_USER/.config/modu-line', $cfg.Replace('\','/'))
        $sample = $sample.Replace('/etc/modu', $cfg.Replace('\','/') + '/certs')
        $sample = $sample.Replace('/opt/aravis/lib/x86_64-linux-gnu/gentlproducer/ProducerAravis-0.10.cti', $cfg.Replace('\','/') + '/camera/producer.cti')
        $sample = $sample.Replace('/usr/bin/ffmpeg', $cfg.Replace('\','/') + '/camera/ffmpeg.exe')
        $sample = $sample.Replace('/srv/camera/parts', $state.Replace('\','/') + '/parts')
        $sample = $sample.Replace('/home/LINE_USER/watched/line-1', $state.Replace('\','/') + '/watched')
        [IO.File]::WriteAllText($target, $sample, [Text.UTF8Encoding]::new($false))
    }
    Set-LineAccess $target $both 'Read' -File
}
foreach ($file in 'key.env','camera.env') {
    $target = Join-Path $cfg $file
    if (Test-LineConfigurationNeeded $target) { New-Item -ItemType File -Path $target | Out-Null }
    $reader = if ($file -eq 'key.env') { $gateway } else { $collector }
    Set-LineAccess $target @($reader) 'Read' -File
}
& $exe -I -X utf8 (Join-Path $Destination 'gateway\windows_service.py') --install
if ($LASTEXITCODE) { throw '서비스를 등록하지 못했습니다. uninstall.ps1을 실행한 뒤 다시 시도하십시오.' }
