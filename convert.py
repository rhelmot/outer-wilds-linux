#!/usr/bin/env python3

from dataclasses import dataclass

from UnityPy.classes import Shader
from UnityPy.streams import EndianBinaryReader, EndianBinaryWriter
from UnityPy.helpers import CompressionHelper
from UnityPy.export.ShaderConverter import ShaderConverter

@dataclass(frozen=True)
class ProgramBinding:
    name: str
    kind: int
    index: int
    sampler: int
    dimension: int | None = None

def shader_decompress(shader: Shader) -> dict[int, ShaderProgram]:
    pass
