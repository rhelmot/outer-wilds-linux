{
    nixpkgs ? <nixpkgs>,
}:
let
    pkgs = import nixpkgs {};
    lib = pkgs.lib;
    src = lib.sources.cleanSourceWith {
        src = ./.;
        filter = fullname: type: let
                basename = lib.filesystem.baseNameOf fullname;
                # name = lib.path.removePrefix ./. /${fullname};
            in  basename != ".git"
                && basename != ".venv"
                && basename != ".ruff_cache"
                && basename != "build"
                && basename != "__pycache__"
                && basename != "out"
                && basename != "shell.nix"
                && basename != "default.nix"
                && basename != "dist"
                ;
    };
    native = pkgs.callPackage ({
        lib,
        stdenv,
        cmake,
    }: stdenv.mkDerivation {
        pname = "ow-shader-fab";
        version = "0.1.0";
        src = lib.sources.cleanSourceWith {
            inherit src;
            filter = fullname: type:
                   (lib.path.hasPrefix ./CMakeLists.txt /${fullname})
                || (lib.path.hasPrefix ./shader_compiler /${fullname})
                || (lib.path.hasPrefix ./preload_modules /${fullname})
                || (/${fullname} == ./deps)
                || (lib.path.hasPrefix ./deps/HLSLcc /${fullname})
                || (lib.path.hasPrefix ./deps/smol-v /${fullname})
                ;
        };

        nativeBuildInputs = [
            cmake
        ];
        # env.NIX_DEBUG = 1;
    }) {};
    unitypy = pkgs.python3Packages.callPackage ({
        buildPythonPackage,
        setuptools,
    }: buildPythonPackage {
        pname = "unitypy";
        version = "vendored";
        src = lib.sources.cleanSourceWith {
            inherit src;
            filter = fullname: type:
                (lib.path.hasPrefix ./deps/UnityPy /${fullname})
                || (/${fullname} == ./deps)
                ;
        };
        sourceRoot = "${src.name or "source"}/deps/UnityPy";

        build-system = [ setuptools ];
        format = "pyproject";

        dontCheckRuntimeDeps = true;
    }) {};
    final = pkgs.callPackage ({
        lib,
        runCommand,
        unitypy,
        native,
        spirv-tools,
        glslang,
        patchelf,
    }: runCommand "ow-linux" {
        passthru = {
            inherit unitypy native;
        };
    } ''
        mkdir -p $out/bundle/deps
        cp ${src}/convert.sh $out/bundle
        cp -r ${src}/shader_conversion $out/bundle/deps
        cp -L ${src}/launch.sh $out/bundle/deps
        cp -L ${native}/{bin/unify-shaderc,lib/libpreload.so} $out/bundle/deps
        cp -L ${lib.getBin spirv-tools}/bin/spirv-val $out/bundle/deps
        cp -L ${lib.getBin glslang}/bin/glslangValidator $out/bundle/deps
        cp -L ${lib.getLib glslang}/lib/{libglslang.so.16,libglslang-default-resource-limits.so.16} $out/bundle/deps
        cp -L ${unitypy.dist}/*.whl $out/bundle/deps

        chmod -R +w $out
        ${lib.getExe patchelf} --remove-rpath $out/bundle/deps/{unify-shaderc,libpreload.so,spirv-val,glslangValidator,libglslang.so.16,libglslang-default-resource-limits.so.16}
        ${lib.getExe patchelf} --set-interpreter /lib64/ld-linux-x86-64.so.2 $out/bundle/deps/{unify-shaderc,spirv-val,glslangValidator}
    '') { inherit unitypy native; };
in final
