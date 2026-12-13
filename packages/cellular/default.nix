{ pkgs }:
let
  plugin = import ./plugin.nix { inherit pkgs; };
in pkgs.runCommand "rephone-cellular" {
  nativeBuildInputs = [ pkgs.python3 ];
} ''
  mkdir -p "$out/lib/ModemManager"
  cp ${./modem.py} "$out/lib/modem.py"
  cp ${./wwan.py} "$out/lib/wwan.py"
  cp ${plugin}/lib/ModemManager/libmm-plugin-rephone.so "$out/lib/ModemManager/"
  cp ${./test_slots.py} test_slots.py
  cp ${./test_modem.py} test_modem.py
  cp ${./test_wwan.py} test_wwan.py
  PYTHONPATH="$out/lib" python3 -B -m unittest discover -v
''
