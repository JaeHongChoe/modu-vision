#Requires -RunAsAdministrator
$ErrorActionPreference = 'Stop'
foreach ($name in 'ModuLine','ModuCollector') {
    $service = Get-Service -Name $name -ErrorAction SilentlyContinue
    if (!$service) { continue }
    if ($service.Status -ne 'Stopped') {
        $service.Stop()
        $service.WaitForStatus('Stopped', [TimeSpan]::FromMinutes(10))
    }
    $service.Dispose()
    & sc.exe delete $name
    if ($LASTEXITCODE) { throw "$name 서비스 등록을 해제하지 못했습니다." }
}
# Keep program files, configuration, logs and frames for review or upgrade.
