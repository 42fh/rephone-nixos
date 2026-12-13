{ nixpkgs, system }:
let
  pkgs = import nixpkgs {
    inherit system;
    overlays = (import ./call-state.nix {}).nixpkgs.overlays;
  };
  appPkgs = import pkgs.path {
    system = pkgs.stdenv.hostPlatform.system;
    config.permittedInsecurePackages = [ "olm-3.2.16" ];
  };
  chatty = appPkgs.chatty.overrideAttrs (old: {
    patches = (old.patches or []) ++ [ ./chatty-sms.patch ];
    mesonFlags = (old.mesonFlags or []) ++ [ "-Dpurple=disabled" ];
  });
  callaudio = pkgs.callaudiod.overrideAttrs (old: {
    patches = (old.patches or []) ++ [ ./callaudiod.patch ];
  });
in {
  inherit (pkgs) calls phosh phosh-mobile-settings;
  inherit chatty;
  callaudiod = callaudio;
}
