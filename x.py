#!/usr/bin/env python3
# coding: utf-8
from __future__ import annotations
import pprint
from attrs import asdict
import UnityPy
from UnityPy.export.ShaderConverter import *
from UnityPy.classes.generated import Shader
import sys
sys.path.append("/home/audrey/outer-wilds-linux")
import dxbc
env = UnityPy.load("/home/audrey/.steam/steam/steamapps/common/Outer Wilds/OuterWilds_Data")
# env = UnityPy.load("/home/audrey/.steam/steam/steamapps/common/Outer Wilds/OuterWilds_Data/resources.assets")
shader_files = [x for x in env.objects if x.type.name == "Shader"]

compiler_platform_lookup = {
    ShaderGpuProgramType.kShaderGpuProgramDX11VertexSM40: ShaderCompilerPlatform.kShaderCompPlatformD3D11,
    ShaderGpuProgramType.kShaderGpuProgramDX11VertexSM50: ShaderCompilerPlatform.kShaderCompPlatformD3D11,
    ShaderGpuProgramType.kShaderGpuProgramDX11PixelSM40: ShaderCompilerPlatform.kShaderCompPlatformD3D11,
    ShaderGpuProgramType.kShaderGpuProgramDX11PixelSM50: ShaderCompilerPlatform.kShaderCompPlatformD3D11,
    ShaderGpuProgramType.kShaderGpuProgramDX11GeometrySM40: ShaderCompilerPlatform.kShaderCompPlatformD3D11,
    ShaderGpuProgramType.kShaderGpuProgramDX11GeometrySM50: ShaderCompilerPlatform.kShaderCompPlatformD3D11,
    ShaderGpuProgramType.kShaderGpuProgramDX11HullSM50: ShaderCompilerPlatform.kShaderCompPlatformD3D11,
    ShaderGpuProgramType.kShaderGpuProgramDX11DomainSM50: ShaderCompilerPlatform.kShaderCompPlatformD3D11,
}

def crawl(names, x):
    idx = getattr(x, "m_NameIndex", None)
    if isinstance(idx, int):
        setattr(x, "m_NameIndex", names[idx])
    idxs = getattr(x, "m_GlobalKeywordIndices", [])
    for i, idx in enumerate(idxs):
        if isinstance(idx, int):
            idxs[i] = names[idx]
    match x:
        case int() | str() | bool() | None:
            pass
        case list() | tuple():
            for y in x:
                crawl(names, y)
        case dict():
            for y in x.values():
                crawl(names, y)
        case _:
            for name in x.__slots__:
                if name == '__weakref__':
                    continue
                crawl(names, getattr(x, name))

for shader_file in shader_files:
    shader: Shader = shader_file.read()
    if shader.m_ParsedForm is None:
        continue
    blobPrograms = parse_shader_programs(shader)
    for subshader in shader.m_ParsedForm.m_SubShaders:
        for pass_idx, pass_ in enumerate(subshader.m_Passes):
            names = {y: x for x, y in pass_.m_NameIndices}
            pieces = []
            subprogram_indices = {}
            crawl(names, pass_)

            for program in [pass_.progDomain, pass_.progFragment, pass_.progGeometry, pass_.progHull, pass_.progVertex]:
                for subprogram in program.m_SubPrograms:
                    # assert "'m_NameIndex': 0" not in pprint.pformat(asdict(program))
                    shader_compiler = compiler_platform_lookup[ShaderGpuProgramType(subprogram.m_GpuProgramType)]
                    idx = subprogram.m_BlobIndex
                    if (shader_compiler, idx) in subprogram_indices:
                        continue

                    blob_program = blobPrograms[shader_compiler].m_SubPrograms[idx]
                    bloboff = blob_program.m_ProgramCode.find(b"DXBC")
                    assert bloboff == 38, "..."
                    dx = dxbc.DXBC.from_reader(EndianBinaryReader(blob_program.m_ProgramCode[bloboff:], '<'))
                    dxbc.add_resources_part(dx, subprogram, program, names)
                    subprogram_indices[shader_compiler, idx] = len(pieces)
                    pieces.append(dx)
