from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import cast

import UnityPy
from UnityPy.classes import Shader
from UnityPy.files import SerializedFile
from UnityPy.helpers.ShaderProgram import read_programs

from . import compute, graphics
from .compiler import Compiler


def audit(source: Path) -> int:
    count = 0
    for path in sorted(source.rglob("*")):
        if not path.is_file() or not (
            path.name.startswith("level") or "StreamingAssets" in path.parts
        ):
            continue
        with path.open("rb") as stream:
            signature = stream.read(8)
        if path.parent != source and not signature.startswith(
            (b"UnityFS", b"UnityRaw", b"UnityWeb")
        ):
            continue
        environment = UnityPy.load(str(path))
        additional = [
            obj for obj in environment.objects if obj.type.name in ("Shader", "ComputeShader")
        ]
        if additional:
            raise NotImplementedError(f"Additional shaders in bundle/scene: {path}")
        count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Original Unity *_Data directory")
    parser.add_argument("output", type=Path, help="Destination *_Data directory")
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument(
        "--shader", action="append", help="Restrict this diagnostic run to shader names"
    )
    args = parser.parse_args()
    source, output = (
        cast(Path, args.source).resolve(),
        cast(Path, args.output).resolve(),
    )
    if source == output or source in output.parents or output in source.parents:
        parser.error("Source and output directories must be separate")
    compiler = Compiler(args.compiler, args.cache)
    stages = kernels = geometries = shaders = fallback = 0
    assets: dict[str, object] = {}
    for path in [
        source / "Resources/unity_builtin_extra",
        *sorted(source.glob("*.assets")),
    ]:
        environment = UnityPy.load(str(path))
        originals = {obj.path_id: obj.get_raw_data() for obj in environment.objects}
        changed: set[int] = set()
        expected_compute: dict[int, compute.ComputeShader] = {}
        for obj in environment.objects:
            if obj.type.name == "Shader":
                shader = cast(Shader, obj.read())
                assert shader.m_ParsedForm is not None
                name = shader.m_ParsedForm.m_Name
                if args.shader and name not in args.shader:
                    continue
                if not shader.platforms or 4 not in shader.platforms or 18 in shader.platforms:
                    continue
                original = read_programs(shader, 4)
                print(f"Converting {path.name}:{obj.path_id} {name}", flush=True)
                count, geometry = graphics.convert(shader, compiler)
                if count == 0:
                    fallback += 1
                    continue
                assert read_programs(shader, 4) == original
                shader.save()
                shaders += 1
                stages += count
                geometries += geometry
                print(f"{path.name}:{obj.path_id} {name}: {count} stages", flush=True)
            elif obj.type.name == "ComputeShader" and not args.shader:
                tree = cast(compute.ComputeShader, obj.read_typetree())
                count = compute.convert(tree, compiler)
                if count == 0:
                    continue
                obj.save_typetree(cast(dict[str, object], tree))
                expected_compute[obj.path_id] = tree
                kernels += count
                print(
                    f"{path.name}:{obj.path_id} {tree['m_Name']}: {count} kernels",
                    flush=True,
                )
            else:
                continue
            changed.add(obj.path_id)
        if changed:
            assert isinstance(environment.file, SerializedFile)
            destination = output / path.relative_to(source)
            destination.parent.mkdir(parents=True, exist_ok=True)
            serialized = environment.file.save()
            restored = {obj.path_id: obj for obj in UnityPy.load(serialized).objects}
            assert restored.keys() == originals.keys()
            assert {
                ident for ident, data in originals.items() if restored[ident].get_raw_data() != data
            } == changed
            for ident in changed:
                if restored[ident].type.name == "Shader":
                    programs = read_programs(cast(Shader, restored[ident].read()), 18)
                    assert programs
                    graphics.validate(cast(Shader, restored[ident].read()), compiler)
                else:
                    assert restored[ident].read_typetree() == expected_compute[ident]
            temporary = destination.with_name(destination.name + ".tmp")
            temporary.write_bytes(serialized)
            temporary.replace(destination)
            assets[str(path.relative_to(source))] = dict(
                changed_objects=sorted(changed),
                source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                output_sha256=hashlib.sha256(destination.read_bytes()).hexdigest(),
            )
    report = dict(
        graphics_shaders=shaders,
        graphics_stages=stages,
        geometry_stages=geometries,
        compute_kernels=kernels,
        fallback_only=fallback,
        audited_bundles_and_scenes=audit(source),
        assets=assets,
    )
    output.mkdir(parents=True, exist_ok=True)
    (output / "shader-conversion.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
