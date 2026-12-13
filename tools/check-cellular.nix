# Evaluate the opt-in module without putting any enrollment in CI.
let
  flake = builtins.getFlake (toString ../.);
  pkgs = flake.inputs.nixpkgs.legacyPackages.aarch64-linux;
  stub = pkgs.hello;
  profile = "00000000-0000-0000-0000-000000000001";
  system = flake.lib.mkExperimental {
    hardwareBundle = {
      mediaPayload = stub;
      mediaPrepare = stub;
      scpLoader = stub;
      scpManifest = stub;
      libcamera = stub;
      cameraGst = stub;
      spaPlugins = stub;
      snapshot = stub;
      nfcReader = stub;
      md1 = {
        driver = stub;
        helpers = stub;
        launcher = "${stub}/bin/hello";
        lteProfile = profile;
      };
    };
  };
  inherit (system.config.systemd) services units;
  cellular = flake.packages.aarch64-linux.cellular;
in
assert !(flake.nixosConfigurations.experimental.config.systemd.services ? md1-at);
assert services.md1-at.environment.MD1 == toString cellular;
assert services.md1-at.environment.MD1_LTE_PROFILE == profile;
assert pkgs.lib.hasInfix "LoadCredential=serial:/etc/rephone/md1-serial" units."md1-at.service".text;
assert pkgs.lib.hasInfix "rephone-mm-plugins:" units."ModemManager.service".text;
system.config.system.build.toplevel.drvPath
