#!/usr/bin/env bash
# A web server at another name whose certificate is signed with the key of the team server, as someone who had that key
# could make one. Trusting the team server's certificate must not make a browser believe it. Runs as root, because it
# opens a second port of the firewall for itself. $1: the other name, $2: port.
set -euo pipefail
name=$1 port=$2 tls=/home/inspector/.local/share/modu-team/tls
work=/run/forged
mkdir -p -m 700 $work && cd $work
openssl req -newkey rsa:2048 -nodes -subj "/CN=$name" -keyout key -out request 2>/dev/null
printf 'basicConstraints=CA:FALSE\nextendedKeyUsage=serverAuth\nsubjectAltName=DNS:%s\n' "$name" > names
openssl x509 -req -in request -CA $tls/server.crt -CAkey $tls/server.key -set_serial 7 -days 30 -sha256 \
    -extfile names -out certificate 2>/dev/null
ufw allow "$port/tcp" >/dev/null
systemd-run --quiet --unit=forged-site --working-directory=$work \
    openssl s_server -accept "$port" -cert certificate -key key -cert_chain $tls/server.crt -www -quiet
for _ in $(seq 20); do
    # The listener itself works: a client that does not look at the certificate gets a page.
    if curl -skf --resolve "$name:$port:127.0.0.1" "https://$name:$port/" >/dev/null; then
        echo "a site with a certificate signed by the server's key answers as $name:$port"
        exit 0
    fi
    sleep 1
done
systemctl status forged-site --no-pager | tail -5
exit 1
