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

[CI](.github/workflows/arm64.yml) builds camera and telephony packages on
`experimental`. For optional Cachix uploads, restrict the `cachix` GitHub
environment to that branch and set variables `CACHIX_CACHE_NAME` and
`CACHIX_PUBLIC_KEY` plus the secret `CACHIX_AUTH_TOKEN`.
