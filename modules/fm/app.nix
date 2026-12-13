{ pkgs }:
let
  inherit (pkgs) lib python3;
  gi = with pkgs; [ glib.out gtk4 libadwaita pango.out gdk-pixbuf graphene harfbuzz gobject-introspection ];
in pkgs.runCommand "rephone-fm-radio" {} ''
  mkdir -p "$out"/{bin,libexec,share/applications,share/icons/hicolor/scalable/apps}
  cp ${./radio.py} "$out/libexec/radio.py"
  cp ${./app.py} "$out/libexec/app.py"
  cp ${./org.rephone.FM.svg} "$out/share/icons/hicolor/scalable/apps/org.rephone.FM.svg"
  cat > "$out/bin/rephone-radio" <<SCRIPT
  #!${pkgs.runtimeShell}
  export PATH=${lib.makeBinPath [ pkgs.alsa-utils pkgs.pipewire ]}:\$PATH
  export GI_TYPELIB_PATH=${lib.makeSearchPath "lib/girepository-1.0" gi}
  export PYTHONPATH=${python3.pkgs.makePythonPath [ python3.pkgs.pygobject3 ]}
  exec ${python3}/bin/python3 "$out/libexec/app.py" "\$@"
  SCRIPT
  chmod +x "$out/bin/rephone-radio"
  cat > "$out/share/applications/org.rephone.FM.desktop" <<DESKTOP
  [Desktop Entry]
  Type=Application
  Name=FM Radio
  Comment=Listen to local FM broadcasts with wired headphones
  Exec=$out/bin/rephone-radio
  Icon=org.rephone.FM
  Categories=AudioVideo;Audio;Tuner;
  Keywords=FM;Radio;Broadcast;
  X-Purism-FormFactor=Workstation;Mobile;
  DESKTOP
''
