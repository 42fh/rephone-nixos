{ ... }:
let
  applyControls = ''
    patch -d subprojects/libcall-ui -p1 --fuzz=0 < ${./call-state.patch}
    cp ${./call-state.h} subprojects/libcall-ui/src/call-state.h
    cat ${./call-state.css} >> subprojects/libcall-ui/src/style.css
  '';
in {
  nixpkgs.overlays = [
    (_: prev: {
      calls = prev.calls.overrideAttrs (old: {
        postPatch = (old.postPatch or "") + applyControls + ''
          cat >> plugins/provider/tests/test-sip.c <<'EOF'

          const gchar *
          g_get_host_name (void)
          {
            return "127.0.0.1";
          }
          EOF
        '';
        checkPhase = ''
          runHook preCheck
          export HOME=$(mktemp -d)
          xvfb-run -s '-screen 0 800x600x24' \
            meson test --no-rebuild --print-errorlogs --timeout-multiplier 6
          runHook postCheck
        '';
      });
      phosh = prev.phosh.overrideAttrs (old: {
        postPatch = old.postPatch + ''
          mv subprojects/libcall-ui subprojects/libcall-ui-pinned
          cp -RL subprojects/libcall-ui-pinned subprojects/libcall-ui
          chmod -R u+w subprojects/libcall-ui
        '' + applyControls;
      });
    })
  ];
}
