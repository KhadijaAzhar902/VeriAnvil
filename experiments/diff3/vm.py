"""Disposable QEMU VM for running reviewed third-party benchmark tasks. Host side only; runs nothing from a task.

    python vm.py create            new disk overlay, one-off SSH key and cloud-init seed (in a folder that has none yet)
    python vm.py start prep        boot with outbound internet, for installing tools and building images
    python vm.py start sealed      boot with no outbound network at all (QEMU restrict=on); only host->guest SSH
    python vm.py ssh CMD | put SRC DST | get SRC DST | stop

No folder is shared, no device or socket is passed through and no credential enters the guest.
VERIANVIL_VM (default D:/verianvil-vm) holds dl/noble-server-cloudimg-amd64.img and qemu/.
"""
import io
import os
import subprocess
import sys
import time
from pathlib import Path

HOME = Path(os.environ.get("VERIANVIL_VM", "D:/verianvil-vm"))
QEMU = HOME / "qemu" / "qemu-system-x86_64.exe"
DISK, SEED, KEY, PID = HOME / "disk.qcow2", HOME / "seed.iso", HOME / "id_ed25519", HOME / "qemu.pid"
PORT = 2222
SSH_OPTS = ["-i", str(KEY), "-o", "StrictHostKeyChecking=no", "-o", f"UserKnownHostsFile={os.devnull}",
            "-o", "LogLevel=ERROR", "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
            "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4"]
READY_DEADLINE_S, READY_ATTEMPT_S = 600, 45
# Guest firewall: while the VM has internet, neither it nor its containers may reach the host, the LAN or metadata addresses.
USER_DATA = """#cloud-config
users:
  - name: runner
    sudo: ALL=(ALL) NOPASSWD:ALL
    shell: /bin/bash
    ssh_authorized_keys: ["{key}"]
ssh_pwauth: false
write_files:
  - path: /usr/local/sbin/vm-firewall
    permissions: "0755"
    content: |
      #!/bin/sh
      for chain in OUTPUT DOCKER-USER; do
        iptables -N $chain 2>/dev/null
        for net in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 100.64.0.0/10; do
          iptables -C $chain -d $net -m conntrack --ctstate NEW -j DROP 2>/dev/null ||
            iptables -I $chain -d $net -m conntrack --ctstate NEW -j DROP
        done
        # traffic to the guest's own containers stays inside the guest
        for bridge in docker0 br-+; do
          iptables -C $chain -o $bridge -j ACCEPT 2>/dev/null || iptables -I $chain -o $bridge -j ACCEPT
        done
        iptables -C $chain -d 10.0.2.3 -p udp --dport 53 -j ACCEPT 2>/dev/null ||
          iptables -I $chain -d 10.0.2.3 -p udp --dport 53 -j ACCEPT
      done
  - path: /etc/systemd/system/vm-firewall.service
    content: |
      [Unit]
      After=docker.service
      [Service]
      Type=oneshot
      ExecStart=/usr/local/sbin/vm-firewall
      [Install]
      WantedBy=multi-user.target
runcmd:
  - systemctl enable vm-firewall
  - systemctl start vm-firewall
"""


def create() -> None:
    import pycdlib

    if SEED.exists():
        sys.exit(f"{DISK} already exists; remove that VM folder's disk yourself or point VERIANVIL_VM elsewhere")
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "verianvil-vm", "-f", str(KEY)], check=True)
    subprocess.run([str(QEMU.with_name("qemu-img.exe")), "create", "-q", "-f", "qcow2", "-b",
                    str(HOME / "dl" / "noble-server-cloudimg-amd64.img"), "-F", "qcow2", str(DISK), "60G"], check=True)
    iso = pycdlib.PyCdlib()
    iso.new(interchange_level=4, joliet=3, rock_ridge="1.09", vol_ident="cidata")
    for name, text in (("user-data", USER_DATA.replace("{key}", KEY.with_suffix(".pub").read_text().strip())),
                       ("meta-data", "instance-id: verianvil-vm\nlocal-hostname: verianvil-vm\n")):
        data = text.encode()
        iso.add_fp(io.BytesIO(data), len(data), "/" + name.upper().replace("-", "_") + ".;1", rr_name=name, joliet_path="/" + name)
    iso.write(str(SEED))
    iso.close()


def ssh(command: str, **kw) -> subprocess.CompletedProcess:
    kw.setdefault("stdin", subprocess.DEVNULL)
    return subprocess.run(["ssh", *SSH_OPTS, "-p", str(PORT), "runner@127.0.0.1", command], **kw)


def wait_ready(proc) -> None:
    """Poll until cloud-init has finished, within one overall deadline. Every attempt is logged to ready.log."""
    deadline = time.monotonic() + READY_DEADLINE_S
    log = HOME / "ready.log"
    log.write_text("")
    attempt = 0
    while time.monotonic() < deadline:
        attempt += 1
        if proc.poll() is not None:
            sys.exit(f"QEMU exited: {(HOME / 'qemu.err').read_text()[-800:]}")
        try:
            r = ssh("cloud-init status", capture_output=True, text=True, timeout=READY_ATTEMPT_S)
            note, done = f"rc={r.returncode} {(r.stdout + r.stderr).strip()[-200:]}", "status: done" in r.stdout
        except subprocess.TimeoutExpired:
            note, done = f"no answer in {READY_ATTEMPT_S}s", False
        with log.open("a") as fh:
            fh.write(f"{time.strftime('%H:%M:%S')} attempt {attempt}: {note}\n")
        if done:
            return
        time.sleep(5)
    sys.exit(f"guest not ready after {READY_DEADLINE_S}s; see {log} and {HOME / 'serial.log'}. Last: {note}")


def start(mode: str) -> None:
    if mode not in ("prep", "sealed"):
        sys.exit("start prep|sealed")
    nic = f"user,model=virtio-net-pci,ipv6=off,hostfwd=tcp:127.0.0.1:{PORT}-:22" + (",restrict=on" if mode == "sealed" else "")
    args = [str(QEMU), "-accel", "whpx,kernel-irqchip=off", "-accel", "tcg", "-machine", "q35", "-smp", "4", "-m", os.environ.get("VERIANVIL_VM_MEM", "4096"),
            "-drive", f"file={DISK},if=virtio", "-drive", f"file={SEED},media=cdrom", "-nic", nic, "-display", "none",
            "-serial", f"file:{HOME / 'serial.log'}"]
    flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0  # detached, own process group
    with (HOME / "qemu.err").open("w") as err:
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err, creationflags=flags)
    PID.write_text(str(proc.pid))
    wait_ready(proc)
    print(f"up ({mode})")


def stop() -> None:
    ssh("sudo poweroff", capture_output=True, timeout=60)
    pid = PID.read_text().strip() if PID.exists() else ""
    for _ in range(30):
        time.sleep(2)
        if not pid or f" {pid} " not in subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout:
            break
    else:
        subprocess.run(["taskkill", "/F", "/PID", pid], capture_output=True)
    PID.unlink(missing_ok=True)


def main() -> None:
    cmd, *rest = sys.argv[1:]
    if cmd == "create":
        create()
    elif cmd == "start":
        start(rest[0])
    elif cmd == "stop":
        stop()
    elif cmd == "ssh":
        sys.exit(ssh(" ".join(rest), timeout=int(os.environ.get("VERIANVIL_SSH_TIMEOUT", "600"))).returncode)
    elif cmd in ("put", "get"):
        src, dst = rest
        src, dst = (src, f"runner@127.0.0.1:{dst}") if cmd == "put" else (f"runner@127.0.0.1:{src}", dst)
        sys.exit(subprocess.run(["scp", *SSH_OPTS, "-P", str(PORT), "-r", "-q", src, dst], stdin=subprocess.DEVNULL, timeout=900).returncode)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
