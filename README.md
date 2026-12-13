# NixOS for the Gigaset Rephone

```sh
nix build .#packages.aarch64-linux.minimal
nix build .#packages.aarch64-linux.experimental
```

Pass a local `hardwareBundle` to [`lib.mkExperimental`](flake.nix) to enable
[hardware services](modules/experimental.nix). For FM, set `fmDriver` to
`rephone_fm.ko`, provision MT6631 firmware locally and use wired headphones
as the antenna.
