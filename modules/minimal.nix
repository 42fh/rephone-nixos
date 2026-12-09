{ config, lib, modulesPath, pkgs, ... }:
{
  imports = [ (modulesPath + "/profiles/minimal.nix") ];

  options.rephone = {
    rootUuid = lib.mkOption {
      type = lib.types.nullOr (lib.types.strMatching "[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}");
      default = null;
      description = "UUID of the handset's ext4 userdata filesystem.";
    };
    authorizedKeys = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [];
      description = "Public SSH keys for the recovery user.";
    };
    uartSshIdentity = lib.mkEnableOption "printing the public SSH host key on UART";
  };

  config = {
    nixpkgs.hostPlatform = "aarch64-linux";
    system.stateVersion = "25.11";

    boot.kernel.enable = false;
    boot.initrd.enable = false;
    boot.loader.grub.enable = false;
    boot.enableContainers = false;

    fileSystems."/" = {
      device = if config.rephone.rootUuid == null
        then "/dev/disk/by-partlabel/userdata"
        else "/dev/disk/by-uuid/${config.rephone.rootUuid}";
      fsType = "ext4";
    };

    networking.hostName = "rephone-nixos";
    networking.useDHCP = false;
    networking.useNetworkd = true;
    networking.interfaces.usb0.ipv4.addresses = [
      { address = "172.16.42.1"; prefixLength = 24; }
    ];
    networking.firewall.enable = false;

    users.users.user = {
      isNormalUser = true;
      extraGroups = [ "wheel" ];
      openssh.authorizedKeys.keys = config.rephone.authorizedKeys;
    };
    security.sudo.wheelNeedsPassword = false;

    services.openssh = {
      enable = true;
      openFirewall = false;
      listenAddresses = [ { addr = "172.16.42.1"; port = 22; } ];
      settings = {
        PasswordAuthentication = false;
        KbdInteractiveAuthentication = false;
        PermitRootLogin = "no";
      };
    };
    systemd.services.sshd = {
      after = [ "rephone-usb.service" "network-online.target" ];
      wants = [ "rephone-usb.service" "network-online.target" ];
    };

    systemd.services.rephone-usb = {
      description = "Set up Rephone USB Ethernet";
      wantedBy = [ "multi-user.target" ];
      after = [ "sys-kernel-config.mount" ];
      wants = [ "sys-kernel-config.mount" ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        TimeoutStartSec = "35s";
      };
      path = [ pkgs.coreutils ];
      script = builtins.readFile ./usb-gadget.sh;
    };

    systemd.services.rephone-ssh-identity = lib.mkIf config.rephone.uartSshIdentity {
      description = "Print the public SSH host key on the handset UART";
      wantedBy = [ "multi-user.target" ];
      after = [ "sshd-keygen.service" ];
      wants = [ "sshd-keygen.service" ];
      serviceConfig.Type = "oneshot";
      script = ''
        read -r type key _comment < /etc/ssh/ssh_host_ed25519_key.pub
        printf 'REPHONE_SSH_HOST_KEY %s %s\n' "''${type}" "''${key}" > /dev/ttyS0
      '';
    };
  };
}
