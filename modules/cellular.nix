{ config, lib, pkgs, ... }:
let
  bundle = config.rephone.experimental.bundle;
  md1 = if bundle == null then null else bundle.md1;
  cellular = import ../packages/cellular { inherit pkgs; };
  # ModemManager loads private plugins from its own directory. Keep the
  # standard plugins available in the service's mount namespace.
  plugins = pkgs.runCommand "rephone-mm-plugins" {} ''
    mkdir -p "$out"
    cp -R ${pkgs.modemmanager}/lib/ModemManager/. "$out/"
    cp ${cellular}/lib/ModemManager/libmm-plugin-rephone.so "$out/"
  '';
in {
  config = lib.mkIf (md1 != null) {
    services.udev.extraRules = ''
      DRIVERS=="rephone-md1", ENV{ID_MM_DEVICE_PROCESS}="1"
      SUBSYSTEM=="wwan", DRIVERS=="rephone-md1", ENV{ID_MM_PORT_TYPE_AT_PRIMARY}="1", MODE="0600", GROUP="root"
    '';
    systemd.services.ModemManager.serviceConfig = {
      BindReadOnlyPaths = [ "${plugins}:${pkgs.modemmanager}/lib/ModemManager" ];
      ExecStart = lib.mkForce [
        ""
        "${pkgs.modemmanager}/sbin/ModemManager --test-quick-suspend-resume"
      ];
    };
    systemd.services.md1-at = {
      description = "Rephone MD1 SIM inventory and WWAN handoff";
      wantedBy = [ "multi-user.target" ];
      after = [ "rephone-sensorhub.service" "rephone-radio.service"
                "NetworkManager.service" "ModemManager.service" ];
      requires = [ "rephone-sensorhub.service" ];
      bindsTo = [ "rephone-radio.service" ];
      wants = [ "ModemManager.service" ];
      path = [ md1.helpers pkgs.python3 pkgs.kmod pkgs.util-linux pkgs.iproute2
               pkgs.gnugrep pkgs.gnused pkgs.findutils pkgs.systemd pkgs.networkmanager ];
      environment = {
        MD1 = "${cellular}";
        DRIVER = "${md1.driver}";
        MD1_WWAN = "1";
      } // lib.optionalAttrs (md1.lteProfile != null) {
        MD1_LTE_PROFILE = md1.lteProfile;
      };
      serviceConfig = {
        Type = "notify";
        NotifyAccess = "all";
        LoadCredential = "serial:/etc/rephone/md1-serial";
        ExecStartPre = pkgs.writeShellScript "check-md1-enrollment" ''
          set -eu
          serial=$(cat "$CREDENTIALS_DIRECTORY/serial")
          test -n "$serial"
          test "$(tr -d '\000' </sys/firmware/devicetree/base/serial-number)" = "$serial"
        '';
        ExecStart = toString md1.launcher;
        ExecStop = [
          "-${pkgs.networkmanager}/bin/nmcli --wait 18 device disconnect wwan0at0"
          "${lib.getExe pkgs.python3} ${cellular}/lib/wwan.py exit"
        ];
        ExecStopPost = [
          "-${pkgs.kmod}/bin/rmmod rephone_md1"
          "-${pkgs.kmod}/bin/rmmod wwan"
        ];
        RuntimeDirectory = [ "md1-at" "md1-fs" ];
        RuntimeDirectoryMode = "0700";
        PrivateMounts = true;
        TemporaryFileSystem = "/mnt";
        TimeoutStartSec = 180;
        TimeoutStopSec = 60;
        LimitCORE = 0;
      };
    };
  };
}
