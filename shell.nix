{
  pkgs ? import <nixpkgs> { },
}:

pkgs.mkShell {
  packages = [
    (pkgs.python3.withPackages (
      ps: with ps; [
        markdown
      ]
    ))
  ];

  shellHook = ''
    alias python=python3
  '';
}
