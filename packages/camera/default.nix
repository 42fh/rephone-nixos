{ pkgs }:
let
  inherit (pkgs) lib;
  libcamera = import ./libcamera.nix { inherit pkgs; };
in {
  inherit libcamera;
  snapshot = (pkgs.snapshot.override {
    inherit libcamera;
  }).overrideAttrs (old: {
    patches = (old.patches or []) ++ [ ./rephone-selfie.mbox ];
    env = (old.env or {}) // {
      CARGO_PROFILE_RELEASE_LTO = "false";
    };
  });
  spa-libcamera = (pkgs.pipewire.override { inherit libcamera; }).overrideAttrs (old: {
    pname = "rephone-spa-libcamera";
    outputs = [ "out" ];
    mesonFlags = builtins.filter (flag:
      !(lib.hasPrefix "-Dinstalled_test" flag || lib.hasPrefix "-Dlibjack-path=" flag
        || lib.hasPrefix "-Ddocs=" flag)
    ) old.mesonFlags ++ [ "-Dinstalled_tests=disabled" "-Ddocs=disabled" "-Dcpp_std=c++20" ];
    doCheck = false;
    doInstallCheck = false;
    buildPhase = ''
      runHook preBuild
      ninja -j "$NIX_BUILD_CORES" spa/plugins/libcamera/libspa-libcamera.so
      runHook postBuild
    '';
    installPhase = ''
      runHook preInstall
      install -Dm755 spa/plugins/libcamera/libspa-libcamera.so \
        "$out/libspa-libcamera.so"
      runHook postInstall
    '';
    postInstall = "";
  });
}
