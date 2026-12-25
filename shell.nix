{
  nixpkgs ? <nixpkgs>,
}:
let
  pkgs = import nixpkgs {};
in
pkgs.mkShell {
  shell = "ow-linux";

  buildInputs = [];
  nativeBuildInputs = with pkgs; [
    cmake
    spirv-tools
    glslang
    patchelf
  ];
}
