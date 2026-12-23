# The step of docs/manual/windows-clients.md that takes a former certificate back from a PC: the page's two commands in
# Windows PowerShell 5.1, with the name and the thumbprint as the server states them. Runs last.
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$env:WSL_UTF8 = '1'
$subject = 'CN=' + ([Uri]$env:MV_TEAM_URL).Host
$listed = powershell.exe -NoProfile -Command "(Get-ChildItem Cert:\LocalMachine\Root | Where-Object Subject -eq '$subject').Thumbprint"
$server = (wsl.exe -d team -u inspector -- openssl x509 -in /home/inspector/.local/share/modu-team/tls/server.crt -noout -fingerprint -sha1)
$thumbprint = ($server -replace '^.*=' -replace ':').Trim()
if ("$listed".Trim() -ne $thumbprint) { throw "Windows lists '$listed', the server's certificate is $thumbprint" }
powershell.exe -NoProfile -Command "Remove-Item Cert:\LocalMachine\Root\$thumbprint"
curl.exe --ssl-no-revoke -sS -o NUL "$env:MV_TEAM_URL/health"
"curl.exe of Windows after the removal: exit $LASTEXITCODE"
if ($LASTEXITCODE -ne 60) { throw 'the certificate is still trusted' }
exit 0
