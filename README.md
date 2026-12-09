# NixOS for the Gigaset Rephone

```sh
nix build .#packages.aarch64-linux.minimal
nix build .#packages.aarch64-linux.experimental
```

Pass a local `hardwareBundle` to [`lib.mkExperimental`](flake.nix) to enable
[hardware services](modules/experimental.nix).
