{ pkgs }:
let
  mm = pkgs.modemmanager;
  # Use the daemon's exact headers, feature macros and internal ABI.
  headers = mm.overrideAttrs (_: {
    pname = "rephone-mm-headers";
    buildPhase = ":";
    installPhase = ''
      mkdir -p "$out"
      cp config.h "$out/"
      cp -r ../src "$out/"
    '';
    doCheck = false;
    doInstallCheck = false;
    postInstall = "";
    postFixup = "";
  });
in assert mm.version == "1.24.2";
pkgs.stdenv.mkDerivation {
  pname = "rephone-mm-plugin";
  version = mm.version;
  dontUnpack = true;
  nativeBuildInputs = [ pkgs.pkg-config ];
  buildInputs = [ mm pkgs.glib pkgs.libmbim pkgs.libqmi pkgs.libgudev ];
  buildPhase = ''
    inc=${headers}
    $CC -fPIC -shared -Wall -Werror=implicit-function-declaration -DMM_MODULE_NAME='"rephone"' \
      -I${mm.src}/libmm-glib -I"$inc" -I"$inc/src" -I"$inc/src/kerneldevice" -I"$inc/src/plugins" \
      ${./mm-plugin-rephone.c} -o libmm-plugin-rephone.so \
      $(pkg-config --cflags --libs mm-glib gmodule-2.0 mbim-glib qmi-glib gudev-1.0)
  '';
  installPhase = ''
    install -Dm755 libmm-plugin-rephone.so "$out/lib/ModemManager/libmm-plugin-rephone.so"
  '';
}
