{ config, lib, pkgs, ... }:
let
  bundle = config.rephone.experimental.bundle;
  python = lib.getExe pkgs.python3;
  prepare = "${python} ${bundle.mediaPrepare} ${bundle.mediaPayload}";
  radio = "${python} ${bundle.mediaPayload}/wlan.py";
  sleepGuard = pkgs.writeShellApplication {
    name = "rephone-sleep-guard";
    runtimeInputs = [ pkgs.gnugrep pkgs.systemd ];
    text = builtins.readFile ./sleep-guard.sh;
  };
  mediaService = {
    wantedBy = [ "multi-user.target" ];
    path = [ pkgs.kmod pkgs.alsa-utils ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
    };
  };
  mediaClient = lib.recursiveUpdate mediaService {
    after = [ "rephone-media-prepare.service" ];
    requires = [ "rephone-media-prepare.service" ];
  };
in {
  imports = [ ./phosh.nix ./cellular.nix ];

  options.rephone.experimental.bundle = lib.mkOption {
    default = null;
    type = lib.types.nullOr (lib.types.submodule {
      options = {
        mediaPayload = lib.mkOption { type = lib.types.path; description = "Matched radio, audio and UCM payload."; };
        mediaPrepare = lib.mkOption { type = lib.types.path; description = "Radio enrollment and audio bootstrap script."; };
        scpLoader = lib.mkOption { type = lib.types.path; description = "SCP firmware loader script."; };
        scpManifest = lib.mkOption { type = lib.types.path; description = "Checksums for the SCP firmware members."; };
        libcamera = lib.mkOption { type = lib.types.package; description = "Rephone libcamera build."; };
        cameraGst = lib.mkOption { type = lib.types.package; description = "GStreamer launcher for the camera build."; };
        spaPlugins = lib.mkOption { type = lib.types.path; description = "PipeWire SPA plugin directory."; };
        snapshot = lib.mkOption { type = lib.types.package; description = "Rephone Snapshot build."; };
        md1 = lib.mkOption {
          default = null;
          description = "Optional enrolled MD1 WWAN transport for dual SIM.";
          type = lib.types.nullOr (lib.types.submodule {
            options = {
              driver = lib.mkOption { type = lib.types.path; description = "Matched wwan.ko and rephone_md1.ko directory."; };
              helpers = lib.mkOption { type = lib.types.package; description = "Enrolled md1-fs and read_staged_payload tools."; };
              launcher = lib.mkOption { type = lib.types.path; description = "Verified MD1 transport startup executable."; };
              lteProfile = lib.mkOption {
                type = lib.types.nullOr (lib.types.strMatching "[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}");
                default = null;
                description = "Local NetworkManager UUID for the enrolled slot 1 RedteaGO roaming recipe.";
              };
            };
          });
        };
        fmDriver = lib.mkOption {
          type = lib.types.nullOr lib.types.path;
          default = null;
          description = "MT6631 V4L2 module matching the FM-capable WMT and audio bundle.";
        };
        nfcReader = lib.mkOption { type = lib.types.package; description = "Rephone NFC reader."; };
      };
    });
  };

  config = lib.mkMerge [
    {
      networking.networkmanager = {
        enable = true;
        unmanaged = [ "interface-name:usb0" "interface-name:swlan0" "interface-name:p2p0" ];
      };
      users.users.user.extraGroups = [ "networkmanager" ];
      hardware.bluetooth.enable = true;
      hardware.bluetooth.powerOnBoot = true;
      services.pipewire = { enable = true; alsa.enable = true; pulse.enable = true; };
      security.rtkit.enable = true;
      environment.systemPackages = [ pkgs.alsa-utils pkgs.bluez pkgs.iw pkgs.iputils ];
    }
    (lib.mkIf (bundle != null && bundle.fmDriver != null) {
      environment.systemPackages = [ (import ./fm/app.nix { inherit pkgs; }) ];
      boot.blacklistedKernelModules = [ "snd_soc_mt6768_afe" "mt6768_mt6358" ];
      services.udev.extraRules = ''
        SUBSYSTEM=="video4linux", KERNEL=="radio[0-9]*", ATTR{name}=="MT6631 FM", TAG+="uaccess"
      '';
      systemd.services.rephone-fm = lib.recursiveUpdate mediaService {
        description = "Rephone FM receiver";
        requires = [ "rephone-radio.service" "rephone-audio.service" ];
        after = [ "rephone-radio.service" "rephone-audio.service" ];
        serviceConfig = {
          ExecStart = "${pkgs.kmod}/bin/insmod ${toString bundle.fmDriver}";
          ExecStop = "${pkgs.kmod}/bin/rmmod rephone_fm";
        };
      };
    })
    (lib.mkIf (bundle != null) {
      environment.systemPackages = [ bundle.libcamera bundle.cameraGst bundle.snapshot bundle.nfcReader pkgs.neard ];
      environment.sessionVariables.ALSA_CONFIG_UCM2 = "${bundle.mediaPayload}/ucm2";
      systemd.user.services.wireplumber.environment = {
        ALSA_CONFIG_UCM2 = "${bundle.mediaPayload}/ucm2";
        SPA_PLUGIN_DIR = toString bundle.spaPlugins;
      };
      systemd.user.services.pipewire.environment.SPA_PLUGIN_DIR = toString bundle.spaPlugins;
      hardware.sensor.iio.enable = true;
      boot.blacklistedKernelModules = [ "mt6768_scp" ];
      services.udev.extraRules = ''
        SUBSYSTEM=="dma_heap", KERNEL=="system", TAG+="seat", TAG+="uaccess"
      '';
      services.pipewire.wireplumber.extraConfig = {
        "60-rephone-physical-card"."monitor.alsa.rules" = [{
          matches = [{ "device.name" = "alsa_card.platform-snd_aloop.0"; }];
          actions.update-props."device.disabled" = true;
        }];
        "60-rephone-camera" = {
          "wireplumber.profiles".main."monitor.v4l2" = "disabled";
          "monitor.libcamera.rules" = [
            {
              matches = [{ "node.nick" = "ov64b40"; }];
              actions.update-props."node.description" = "Main Rear Camera";
            }
            {
              matches = [{ "node.nick" = "s5k4h7yx"; }];
              actions.update-props."node.description" = "Macro Rear Camera";
            }
          ];
        };
      };

      services.dbus.packages = [ pkgs.neard (pkgs.writeTextFile {
        name = "rephone-nfc-dbus";
        destination = "/share/dbus-1/system.d/org.rephone.Nfc.conf";
        text = builtins.readFile ./nfc-dbus.conf;
      }) ];
      systemd.packages = [ pkgs.neard ];
      systemd.sleep.settings.Sleep = {
        MemorySleepMode = "deep";
        AllowSuspendThenHibernate = false;
      };
      systemd.services.systemd-suspend.serviceConfig.ExecStartPre = lib.getExe sleepGuard;
      systemd.services = {
        rephone-media-prepare = lib.recursiveUpdate mediaService {
          description = "Verify handset enrollment and prepare radio and audio firmware";
          before = [ "NetworkManager.service" "rephone-radio.service" "rephone-audio.service" ];
          serviceConfig = {
            RuntimeDirectory = "rephone-unit";
            RuntimeDirectoryMode = "0700";
            ExecStart = "${prepare} prepare";
          };
        };
        rephone-radio = lib.recursiveUpdate mediaClient {
          description = "Start Rephone Wi-Fi and Bluetooth";
          serviceConfig = {
            TimeoutStartSec = "150s";
            TimeoutStopSec = "75s";
            ExecStart = [ "${radio} start" "${radio} bluetooth" ];
            ExecStop = "${radio} stop";
          };
        };
        bluetooth = {
          after = [ "rephone-radio.service" ];
          wants = [ "rephone-radio.service" ];
        };
        rephone-audio = lib.recursiveUpdate mediaClient {
          description = "Start Rephone audio";
          before = [ "greetd.service" ];
          serviceConfig = { TimeoutStartSec = "120s"; ExecStart = "${prepare} audio"; };
        };
        rephone-camera = {
          description = "Load Rephone camera media drivers";
          wantedBy = [ "multi-user.target" ];
          before = [ "greetd.service" ];
          serviceConfig = {
            Type = "oneshot";
            ExecStart = [
              "${lib.getExe' pkgs.kmod "modprobe"} phy_mtk_mt6768_csi"
              "${lib.getExe' pkgs.kmod "modprobe"} ov16a1q"
              "${lib.getExe' pkgs.kmod "modprobe"} rephone_rear_sensors"
              "${lib.getExe' pkgs.kmod "modprobe"} mt6768_camera"
            ];
          };
        };
        rephone-sensorhub = {
          description = "Load Rephone SCP firmware and sensor driver";
          wantedBy = [ "multi-user.target" ];
          before = [ "iio-sensor-proxy.service" ];
          after = [ "rephone-media-prepare.service" ];
          requires = [ "rephone-media-prepare.service" ];
          serviceConfig = {
            Type = "oneshot";
            ExecStart = [
              "${python} ${bundle.scpLoader} ${bundle.scpManifest}"
              "${lib.getExe' pkgs.kmod "modprobe"} mt6768_scp"
              "${pkgs.systemd}/bin/udevadm settle --timeout=10"
            ];
          };
        };
        iio-sensor-proxy = {
          wants = [ "rephone-sensorhub.service" ];
          after = [ "rephone-sensorhub.service" ];
        };
        neard = {
          wantedBy = [ "multi-user.target" ];
          unitConfig.ConditionPathExists = "/sys/class/nfc/nfc0";
        };
        rephone-qi = {
          description = "Load Rephone wireless charging support";
          wantedBy = [ "multi-user.target" ];
          unitConfig.ConditionPathExists = "/sys/firmware/devicetree/base/soc/i2c@1100f000/charger@2b";
          serviceConfig = {
            Type = "oneshot";
            RemainAfterExit = true;
          };
          path = [ pkgs.kmod ];
          script = ''
            online=/sys/class/power_supply/mt5725-wireless/online
            if [ ! -r "''${online}" ]; then
              modprobe mt5725_wireless
            fi
            test -r "''${online}"
          '';
        };
      };
    })
  ];
}
