# The step of docs/manual/windows-clients.md that makes Windows trust the server's certificate, and its check.
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$env:WSL_UTF8 = '1'
# Windows PowerShell 5.1 is what a Windows PC has: the manual's two commands run there.
$shown = powershell.exe -NoProfile -Command "(Get-PfxCertificate '$env:MV_WINCLIENT_CERT').GetCertHashString('SHA256')"
$server = (wsl.exe -d team -u inspector -- openssl x509 -in /home/inspector/.local/share/modu-team/tls/server.crt -noout -fingerprint -sha256)
if ($shown.Trim() -ne ($server -replace '^.*=' -replace ':').Trim()) { throw 'the fingerprints differ' }
'the fingerprint Windows shows is the one the server shows'
powershell.exe -NoProfile -Command "Import-Certificate -FilePath '$env:MV_WINCLIENT_CERT' -CertStoreLocation Cert:\LocalMachine\Root | Select-Object Subject, NotAfter | Format-List"
if ($LASTEXITCODE -ne 0) { throw 'the certificate was not imported' }
# A program of Windows that uses the same store reaches the server without any switch.
curl.exe --ssl-no-revoke -sS -o NUL -w 'curl.exe of Windows: %{http_code}\n' "$env:MV_TEAM_URL/health"
if ($LASTEXITCODE -ne 0) { throw 'Windows does not trust the certificate' }
