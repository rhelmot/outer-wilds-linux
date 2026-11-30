{ nixpkgs ? <nixpkgs> }@args: let
    default = import ./default.nix args;
    pkgs = import nixpkgs {};
    result = pkgs.runCommand "dist.tar.xz" {} ''
      export XZ_OPTS="-9 -e -T $NIX_BUILD_CORES"
      tar -cJf $out -C ${default} bundle
    '';
in result
