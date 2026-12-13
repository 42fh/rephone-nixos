{ pkgs }:

(pkgs.libcamera.override { withTracing = false; }).overrideAttrs (old: {
  postPatch = ''
    patch -p1 --fuzz=0 < ${./rephone.mbox}
    ${old.postPatch}
  '';
  mesonFlags = old.mesonFlags ++ [
    "-Dtracing=disabled"
    "-Dpipelines=simple"
    "-Dipas=softisp"
    "-Dcam=enabled"
    "-Dtest=false"
    "-Dauto_features=auto"
    "-Dpycamera=disabled"
    "-Dsoftisp-gpu=disabled"
    "-Dgstreamer=enabled"
  ];
  meta = old.meta // {
    changelog = "https://git.libcamera.org/libcamera/libcamera.git/tag/?h=v0.8.0";
  };
})
