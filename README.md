# NixOS for the Gigaset Rephone

```sh
nix build .#packages.aarch64-linux.minimal
nix build .#packages.aarch64-linux.experimental
```

Pass a local `hardwareBundle` to [`lib.mkExperimental`](flake.nix) to enable
[hardware services](modules/experimental.nix). For FM, set `fmDriver` to
`rephone_fm.ko`, provision MT6631 firmware locally and use wired headphones
as the antenna.

## Native Arm64 package builds

[CI](.github/workflows/arm64.yml) builds camera, cellular and telephony packages on
`experimental`. For optional Cachix uploads, restrict the `cachix` GitHub
environment to that branch and set variables `CACHIX_CACHE_NAME` and
`CACHIX_PUBLIC_KEY` plus the secret `CACHIX_AUTH_TOKEN`.

## Experimental dual SIM

```sh
nix build '.#packages.aarch64-linux.cellular'
```

The Arm64 package builds the Rephone ModemManager plugin against the
pinned daemon headers and runs synthetic SIM and WWAN tests. The
experimental profile enables it only when the local hardware bundle
includes an `md1` attribute set. Keep the matched kernel modules, firmware,
bootloader staging, enrollment and modem filesystem data local.

- Set `md1.driver` to the directory containing the matching `wwan.ko` and
  `rephone_md1.ko`, and `md1.helpers` to the package providing `md1-fs`
  and `read_staged_payload`.
- Set `md1.launcher` to the enrolled executable that verifies staged firmware,
  prepares the private modem filesystem, starts the filesystem helper and
  `python3 "$MD1/lib/modem.py"`, loads the drivers from `$DRIVER` after
  both sockets are listening, then signals systemd readiness and supervises
  the workers. The service supplies `MD1_WWAN=1`.
- Provision the enrolled handset serial in root-only `/etc/rephone/md1-serial`
  on the device. Both the service and bootstrap check it against the live
  device tree. Use an existing local NetworkManager profile. Leave
  `md1.lteProfile` unset for normal operator selection. Only supply the
  RedteaGO profile UUID for the tested O2 Germany LTE roaming configuration.
  The bootstrap also checks the primary SIM identity, APN and roaming setting.

The modem enables both radios only after confirming two distinct ready
SIMs and matching slot 1 independently. ModemManager exposes both slots
and manages slot 1. Registration was verified on LTE for the primary and
EDGE for the secondary in the handset experiment. Secondary call, SMS and
data routing remain unverified. Daily operation uses plain AT.
