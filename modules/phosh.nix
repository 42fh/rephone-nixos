{ lib, pkgs, ... }:
let
  sessionData = lib.concatStringsSep ":" [
    "/run/current-system/sw/share"
    "${pkgs.phosh}/share"
    "${pkgs.gnome-settings-daemon}/share"
    "${pkgs.stevia}/share"
  ];
  mobileSettings = pkgs.symlinkJoin {
    name = "rephone-phosh-mobile-settings";
    paths = [ pkgs.phosh-mobile-settings ];
    nativeBuildInputs = [ pkgs.makeWrapper ];
    postBuild = ''
      wrapProgram "''${out}/bin/phosh-mobile-settings" \
        --prefix XDG_DATA_DIRS : "${pkgs.stevia}/share/gsettings-schemas/${pkgs.stevia.name}" \
        --set-default MS_FORCE_OSK pos \
        --set-default MS_OSK_LAYOUTS "${pkgs.stevia}/share/phosh-osk-stevia/layouts.json"

      service=share/dbus-1/services/mobi.phosh.MobileSettings.service
      rm "''${out}/''${service}"
      substitute "${pkgs.phosh-mobile-settings}/''${service}" "''${out}/''${service}" \
        --replace-fail "${pkgs.phosh-mobile-settings}/bin/phosh-mobile-settings" "''${out}/bin/phosh-mobile-settings"
    '';
  };
  session = pkgs.writeShellScript "rephone-phosh-session" ''
    set -eu
    for connector in /sys/class/drm/card*-DSI-1; do
      if [ -r "''${connector}/status" ]; then
        status=$(cat "''${connector}/status")
        [ "''${status}" = connected ] || continue
        card=''${connector##*/}
        export WLR_DRM_DEVICES="/dev/dri/''${card%-DSI-1}"
        break
      fi
    done
    : "''${WLR_DRM_DEVICES:?No connected Rephone DSI panel}"
    export WLR_RENDER_DRM_DEVICE=/dev/dri/by-path/platform-13040000.gpu-render
    test -c "''${WLR_RENDER_DRM_DEVICE}"
    export WLR_RENDERER=gles2
    export XDG_CURRENT_DESKTOP=Phosh:GNOME
    export XDG_SESSION_DESKTOP=phosh
    export XDG_SESSION_TYPE=wayland
    export G_RESOURCE_OVERLAYS="/org/gnome/gmobile/devices/display-panels=${./display-panels}"
    ${pkgs.xdg-user-dirs}/bin/xdg-user-dirs-update
    export XDG_DATA_DIRS=${sessionData}
    export PHOSH_SESSION_BIN=${pkgs.gnome-session}/bin/gnome-session
    exec ${pkgs.phosh}/bin/phosh-session
  '';
in {
  hardware.graphics.enable = true;
  services.desktopManager.phosh = {
    enable = true;
    user = "user";
    group = "users";
    phocConfig.outputs.DSI-1.scale = 2;
  };

  systemd.services.phosh.enable = false;
  services.gnome.core-shell.enable = lib.mkForce false;
  services.gnome.core-os-services.enable = lib.mkForce false;
  services.gnome.gnome-settings-daemon.enable = true;
  services.upower.enable = true;
  security.polkit.enable = true;
  programs.dconf.enable = true;
  systemd.packages = [ pkgs.gnome-session ];
  systemd.user.services."gnome-session-manager@".environment.XDG_DATA_DIRS = sessionData;
  services.greetd = {
    enable = true;
    settings = {
      terminal.vt = 1;
      initial_session = { command = toString session; user = "user"; };
      default_session = {
        command = "${lib.getExe pkgs.tuigreet} --cmd ${session}";
        user = "greeter";
      };
    };
  };

  services.logind.settings.Login.HandlePowerKey = "ignore";
  fonts.packages = [ pkgs.adwaita-fonts ];

  environment.systemPackages = with pkgs; [
    wlr-randr
    libinput
    mesa-demos
    adwaita-icon-theme
    gnome-control-center
    gnome-console
    mobileSettings
    portfolio-filemanager
    loupe
    epiphany
    gnome-text-editor
  ];
}
