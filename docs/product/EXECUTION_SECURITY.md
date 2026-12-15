# Execution security for third-party benchmark tasks

Date: 2026-12-14. Applies to Experiment 3 (`experiments/diff3/`). It does not change the rules for the VeriAnvil product:
uploaded packages are still never executed.

## Boundary

A disposable QEMU virtual machine (Ubuntu 24.04 cloud image, checksum verified) using the already-enabled Windows
Hypervisor Platform. QEMU 11.1.0 was unpacked, not installed, with no administrator rights and no change to Windows
security settings. The image and installer come from their official sources.

| Requirement | How |
|---|---|
| No shared folders, host Docker socket or devices | none configured; guest has no 9p, virtiofs or SMB mounts |
| No personal files or credentials | only task files and two scripts are copied in; a one-off SSH key generated for this VM stays on the host |
| Two phases | **prep** (internet, builds images, runs no solution) and **sealed** (runs solutions and verifiers) |
| No outbound network during execution | QEMU `restrict=on`, enforced outside the guest; containers also run `--network none` |
| Host and LAN unreachable during prep | guest firewall drops private and link-local ranges; IPv6 disabled on the virtual NIC |
| Resource limits | VM: 4 vCPU, 4 GB, 60 GB disk. Containers: 2 CPU, 4 GB, 512 processes, time limits |
| Evidence export | JSON results copied out by SCP; they are parsed as data and never executed |

The only path between host and guest is SSH to `127.0.0.1:2222`, opened by the host.

## Verification

`experiments/diff3/guest/isolation.sh` probes from the guest and from a container. Results of both phases are recorded in
[`experiments/diff3/results/`](../../experiments/diff3/results/).

### Measured results (2026-12-15)

| Probe | Prep | Sealed (run 1 and run 2) |
|---|---|---|
| host loopback 10.0.2.2:445 and :5433 | blocked | blocked |
| host LAN address :445 (host really listens) | blocked | blocked |
| cloud metadata 169.254.169.254:80 | blocked | blocked |
| host over IPv6 | blocked | blocked |
| internet 1.1.1.1:443 and DNS | open (needed for builds) | blocked |
| container to host | blocked | blocked |
| container `--network none` and default network to internet | not part of the prep probe set | blocked |
| host folders mounted in guest, credential files in guest home | 0, 0 | 0, 0 |

Sealed: 10 of 10 blocked both times (`results/isolation-sealed.txt`, `results/isolation-sealed-2.txt`). All Harbor and verifier runs happened sealed. The guest-visible "docker socket" line is the guest's own daemon.

Operational notes: a first VM start hung because the readiness loop had no deadline (now bounded at 600 s); IPv6 and 172.16/12 gaps were found by the probes and closed; the QEMU process died once mid-batch (host side, cause not determined), the disk stayed intact and the run resumed. Sealed mode also means solutions that install packages at run time fail (see EXPERIMENT_3.md).

## Limits, honestly

* During **prep** the guest firewall is enforced inside the guest. A Dockerfile that escaped its build container and
  gained guest root could remove it and reach the host or LAN. The Dockerfiles were reviewed first (official base images,
  lockfile-pinned installs, no `ADD` from URLs), but this is weaker than the sealed phase.
* During prep, package installs run third-party code from PyPI, npm or Debian inside build containers.
* A hypervisor or QEMU escape is not defended against beyond keeping the VM disposable.
* The host runs QEMU as the normal user account, not a separate low-privilege one.
* The VM disk persists until someone deletes `D:\verianvil-vm\disk.qcow2`; it is shut down after the experiment.

This is suitable for reviewed public tasks. It is **not** a design for running unknown customer code as a service.
