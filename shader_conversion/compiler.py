from __future__ import annotations

import hashlib
import subprocess
import tempfile
from pathlib import Path


def run(arguments: list[str]) -> bytes:
    result = subprocess.run(arguments, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f"{' '.join(arguments)}\n{result.stdout.decode(errors='replace')}")
    return result.stdout


class Compiler:
    def __init__(self, executable: Path, cache: Path) -> None:
        self.executable = str(executable.resolve())
        self.cache = cache
        cache.mkdir(parents=True, exist_ok=True)
        self.signature = hashlib.sha256(
            executable.read_bytes() + run(["glslangValidator", "--version"])
        ).digest()
        self.links: set[tuple[str, ...]] = set()
        self.decoded: dict[bytes, bytes] = {}

    def decode(self, data: bytes) -> bytes:
        if data not in self.decoded:
            source = self.cache / "code.smolv"
            destination = self.cache / "code.spv"
            source.write_bytes(data)
            run([self.executable, "decode", str(source), str(destination)])
            self.decoded[data] = destination.read_bytes()
        return self.decoded[data]

    def translate(self, stages: dict[str, bytes]) -> list[str]:
        arguments = [self.executable, "translate"]
        for extension, data in stages.items():
            source, output = (
                self.cache / f"shader.{extension}.dxbc",
                self.cache / f"shader.{extension}",
            )
            source.write_bytes(data)
            arguments.extend([str(source), str(output)])
        run(arguments)
        return [(self.cache / f"shader.{extension}").read_text() for extension in stages]

    def compile(self, stages: dict[str, str]) -> tuple[list[bytes], list[bytes]]:
        spirv, encoded = [], []
        files = []
        for extension, source in stages.items():
            path = self.cache / f"shader.{extension}"
            path.write_text(source)
            files.append(str(path))
            key = hashlib.sha256(
                self.signature + extension.encode() + source.encode()
            ).hexdigest()
            binary, compressed = (
                self.cache / f"{key}.spv",
                self.cache / f"{key}.smolv",
            )
            if not binary.exists() or not compressed.exists():
                (self.cache / f"{key}.{extension}").write_text(source)
                candidate = path.with_suffix(".spv")
                run(
                    [
                        "glslangValidator",
                        "-V",
                        "--target-env",
                        "vulkan1.0",
                        str(path),
                        "-o",
                        str(candidate),
                    ]
                )
                run(["spirv-val", "--target-env", "vulkan1.1", str(candidate)])
                encoded_path = path.with_suffix(".smolv")
                run([self.executable, "encode", str(candidate), str(encoded_path)])
                decoded = path.with_suffix(".decoded.spv")
                run([self.executable, "decode", str(encoded_path), str(decoded)])
                assert candidate.read_bytes() == decoded.read_bytes()
                binary.write_bytes(candidate.read_bytes())
                compressed.write_bytes(encoded_path.read_bytes())
            spirv.append(binary.read_bytes())
            encoded.append(compressed.read_bytes())
            self.decoded[encoded[-1]] = spirv[-1]
        link_key = tuple(stages.values())
        if len(stages) > 1 and link_key not in self.links:
            linked = self.cache / "linked.spv"
            run(
                [
                    "glslangValidator",
                    "-V",
                    "--target-env",
                    "vulkan1.0",
                    "-l",
                    *files,
                    "-o",
                    str(linked),
                ]
            )
            self.links.add(link_key)
        return spirv, encoded
