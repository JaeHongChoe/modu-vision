# Which port the server's firewall opens: with Ubuntu's own firewall on, Windows reaches nothing; with the one rule for
# the port of the server it reaches the server.
param([string]$Distro = 'team', [string]$Name = 'vision.example.internal', [int]$Port = 8443)
$PSNativeCommandUseErrorActionPreference = $false
$env:WSL_UTF8 = '1'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
function Reaches {
  $socket = [Net.Sockets.TcpClient]::new()
  try { return $socket.ConnectAsync($Name, $Port).Wait(5000) } catch { return $false } finally { $socket.Dispose() }
}
if (-not (Reaches)) { throw 'the server cannot be reached before the firewall is on' }
wsl.exe -d $Distro -u root -- ufw --force enable
wsl.exe -d $Distro -u root -- ufw status verbose
$closed = Reaches
"firewall on, no rule: reached $closed"
wsl.exe -d $Distro -u root -- ufw allow "$Port/tcp"
$open = Reaches
"firewall on, port $Port/tcp allowed: reached $open"
if ($closed -or -not $open) { throw 'the one rule for the port does not decide whether Windows reaches the server' }
