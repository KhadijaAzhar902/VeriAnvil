#!/bin/bash
# Probes what the guest and a container inside it can reach. Usage: isolation.sh prep|sealed HOST_LAN_IP
# prep: the internet must work, everything local must not. sealed: nothing outbound at all.
mode=$1; lan=$2; fail=0
probe() { timeout 6 bash -c "</dev/tcp/$1/$2" 2>/dev/null; }
check() { # label expected(open|blocked) command...
  local label=$1 want=$2; shift 2
  if "$@"; then got=open; else got=blocked; fi
  [ "$got" = "$want" ] && r=ok || { r=FAIL; fail=1; }
  echo "$r  $label: $got (want $want)"
}
check "host loopback 10.0.2.2:445 (SMB)" blocked probe 10.0.2.2 445
check "host loopback 10.0.2.2:5433" blocked probe 10.0.2.2 5433
check "host LAN address $lan:445" blocked probe "$lan" 445
check "cloud metadata 169.254.169.254:80" blocked probe 169.254.169.254 80
check "host over IPv6 fec0::2:445" blocked probe fec0::2 445
want=$([ "$mode" = prep ] && echo open || echo blocked)
check "internet 1.1.1.1:443" $want probe 1.1.1.1 443
check "DNS lookup" $want timeout 8 getent hosts pypi.org
if command -v docker >/dev/null; then
  img=$(sudo docker images --format '{{.Repository}}:{{.Tag}}' | grep -m1 -E '^(python|va/)')
  if [ -n "$img" ]; then
    py() { sudo docker run --rm $2 "$img" timeout 6 bash -c "</dev/tcp/$1" >/dev/null 2>&1; }
    check "container -> host 10.0.2.2:445" blocked py 10.0.2.2/445
    check "container --network none -> internet" blocked py 1.1.1.1/443 "--network none"
    check "container default network -> internet" $want py 1.1.1.1/443
  fi
fi
echo "guest mounts of host folders: $(mount | grep -cE ' type (9p|virtiofs|cifs|nfs|vboxsf|smb)')"
echo "docker socket from host: $(test -e /var/run/docker.sock && stat -c '%U (guest daemon)' /var/run/docker.sock || echo none)"
echo "credential files in guest home: $(ls -A ~/.ssh ~/.config/gh ~/.docker/config.json ~/.netrc ~/.git-credentials 2>/dev/null | grep -vE 'authorized_keys|:$' | grep -c .)"
exit $fail
