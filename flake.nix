{
  description = "NixOS for the Gigaset Rephone";
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/ff8c1669a92f2e940794464130164ea73ed8c9a6";

  outputs = { nixpkgs, ... }: let
    mkSystem = modules: { rootUuid ? null, authorizedKeys ? [], uartSshIdentity ? false }:
      nixpkgs.lib.nixosSystem {
        modules = [
          ./modules/minimal.nix
          { rephone = { inherit rootUuid authorizedKeys uartSshIdentity; }; }
        ] ++ modules;
      };
    mkMinimal = mkSystem [];
    mkExperimental = { hardwareBundle ? null, ... } @ settings:
      mkSystem [
        ./modules/experimental.nix
        { rephone.experimental.bundle = hardwareBundle; }
      ] (builtins.removeAttrs settings [ "hardwareBundle" ]);
    minimal = mkMinimal {};
    experimental = mkExperimental {};
  in {
    lib = { inherit mkMinimal mkExperimental; };
    nixosModules = {
      minimal = import ./modules/minimal.nix;
      experimental = { imports = [ ./modules/minimal.nix ./modules/experimental.nix ]; };
    };
    nixosConfigurations = { inherit minimal experimental; };
    packages.aarch64-linux = (import ./packages/camera {
      pkgs = nixpkgs.legacyPackages.aarch64-linux;
    }) // (import ./packages/telephony {
      inherit nixpkgs;
      system = "aarch64-linux";
    }) // {
      cellular = import ./packages/cellular { pkgs = nixpkgs.legacyPackages.aarch64-linux; };
      fm-radio = import ./modules/fm/app.nix { pkgs = nixpkgs.legacyPackages.aarch64-linux; };
      minimal = minimal.config.system.build.toplevel;
      experimental = experimental.config.system.build.toplevel;
    };
  };
}
