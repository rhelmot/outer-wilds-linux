from __future__ import annotations

import copy
import struct
from collections.abc import Mapping
from itertools import chain

from UnityPy.classes import SerializedSubProgram, Shader
from UnityPy.helpers.ShaderProgram import (
    ShaderProgram,
    append_platform,
    read_programs,
    serialize_parameters,
)

from . import bindings, dxbc
from .compiler import Compiler
from .spirv import interface


def key(program: SerializedSubProgram) -> tuple[tuple[int, ...], tuple[int, ...]]:
    return tuple(program.m_GlobalKeywordIndices or []), tuple(program.m_LocalKeywordIndices or [])


def match(
    program: SerializedSubProgram, candidates: list[SerializedSubProgram]
) -> SerializedSubProgram:
    indexed = {key(candidate): candidate for candidate in candidates}
    global_domain = set(chain.from_iterable(k[0] for k in indexed))
    local_domain = set(chain.from_iterable(k[1] for k in indexed))
    global_keys, local_keys = key(program)
    return indexed[
        tuple(k for k in global_keys if k in global_domain),
        tuple(k for k in local_keys if k in local_domain),
    ]


def reflected(code: bytes, program: SerializedSubProgram, names: Mapping[int, str]) -> bytes:
    start = code.index(b"DXBC")
    code = code[start : start + struct.unpack_from("<I", code, start + 24)[0]]
    resources = [
        dxbc.Resource(names[b.m_NameIndex], 0, b.m_Index)
        for b in program.m_ConstantBufferBindings or []
    ]
    samplers: set[int] = set()
    for texture in program.m_TextureParams or []:
        assert texture.m_Index is not None and texture.m_SamplerIndex is not None
        dimension = {1: 2, 2: 4, 3: 8, 4: 9, 5: 5, 6: 10}[texture.m_Dim]
        if texture.m_MultiSampled:
            dimension = {4: 6, 5: 7}[dimension]
        name = names[texture.m_NameIndex]
        resources.append(dxbc.Resource(name, 2, texture.m_Index, dimension, 5))
        if texture.m_SamplerIndex >= 0 and texture.m_SamplerIndex not in samplers:
            samplers.add(texture.m_SamplerIndex)
            resources.append(dxbc.Resource("sampler" + name, 3, texture.m_SamplerIndex))
    resources.extend(
        dxbc.Resource(names[b.m_NameIndex], 5, b.m_Index, 1, 6)
        for b in program.m_BufferParams or []
    )
    for sampler in program.m_Samplers or []:
        assert sampler.bindPoint is not None
        resources.append(dxbc.Resource(f"sampler_Inline{sampler.sampler}", 3, sampler.bindPoint))
    return dxbc.restore(
        code,
        [(names[b.m_NameIndex], b.m_Size) for b in program.m_ConstantBuffers or []],
        resources,
    )


def shader_set(stages: list[bytes]) -> bytes:
    header = bytearray(52)
    position = len(header)
    for index, code in enumerate(stages):
        struct.pack_into("<II", header, 4 + index * 8, position, len(code))
        position += len(code)
    return bytes(header) + b"".join(stages)


def validate(shader: Shader, compiler: Compiler) -> None:
    for program in read_programs(shader, 18):
        if not program.code:
            continue
        channels, resources = program.bindings()
        slots = [resource.index for resource in resources]
        slots += [
            resource.sampler
            for resource in resources
            if resource.kind == 0 and resource.sampler >= 0
        ]
        for stage in range(6):
            offset, size = struct.unpack_from("<II", program.code, 4 + stage * 8)
            if not size:
                continue
            assert offset >= 52 and offset + size <= len(program.code)
            encoded = program.code[offset : offset + size]
            assert encoded[:4] == b"LOMS" and struct.unpack_from("<I", encoded, 4)[0] == 0x10000
            actual = interface(compiler.decode(encoded))
            expected = {
                ((slot >> 16) & 127, slot & 65535) for slot in slots if slot & (1 << (26 + stage))
            }
            assert expected == set(actual.descriptors.values())
            if stage == 0:
                assert {target - 13 for _, target in channels} == set(actual.inputs.values())


def verify(
    program: SerializedSubProgram,
    names: Mapping[int, str],
    stages: list[bytes],
    originals: list[tuple[SerializedSubProgram, bytes]],
    frame: dict[str, int],
) -> None:
    textures = program.m_TextureParams or []
    slots = [
        b.m_Index
        for b in [
            *(program.m_ConstantBufferBindings or []),
            *(program.m_BufferParams or []),
        ]
    ]
    slots += [t.m_Index for t in textures if t.m_Index is not None]
    slots += [
        t.m_SamplerIndex for t in textures if t.m_SamplerIndex is not None and t.m_SamplerIndex >= 0
    ]
    slots += [s.bindPoint for s in program.m_Samplers or [] if s.bindPoint is not None]
    for index, code in enumerate(stages):
        actual = interface(code)
        expected = {
            ((slot >> 16) & 127, slot & 65535) for slot in slots if slot & (1 << (26 + index))
        }
        assert set(actual.descriptors.values()) == expected
        if index == 0:
            assert set(actual.inputs.values()) == {
                c.target - 13 for c in program.m_Channels.m_Channels
            }
        original, dxbc_code = originals[index]
        original_strides = dxbc.storage_strides(dxbc_code)
        storage = {}
        for resource in original.m_BufferParams or []:
            converted = next(
                b for b in program.m_BufferParams or [] if b.m_NameIndex == resource.m_NameIndex
            )
            storage[((converted.m_Index >> 16) & 127, converted.m_Index & 65535)] = (
                original_strides[5, resource.m_Index]
            )
        assert actual.storage == storage
        for name, offset in frame.items():
            if "UnifiedFrame" in actual.descriptors:
                assert actual.offsets["UnifiedFrame", "_" + name] == offset


def convert(shader: Shader, compiler: Compiler) -> tuple[int, int]:
    assert shader.m_ParsedForm is not None
    original_records = read_programs(shader, 4)
    native: list[ShaderProgram] = []
    pairs = geometry_count = 0
    for subshader in shader.m_ParsedForm.m_SubShaders:
        for shader_pass in subshader.m_Passes:
            assert (
                not shader_pass.progHull.m_SubPrograms and not shader_pass.progDomain.m_SubPrograms
            )
            vertices = list(shader_pass.progVertex.m_SubPrograms)
            fragments = list(shader_pass.progFragment.m_SubPrograms)
            geometries = list(shader_pass.progGeometry.m_SubPrograms)
            seen = set()
            for vertex in vertices:
                fragment = match(vertex, fragments)
                seen.add(key(fragment))
                programs = [vertex, fragment]
                extensions = ["vert", "frag"]
                if geometries:
                    programs.append(match(vertex, geometries))
                    extensions.append("geom")
                    geometry_count += 1
                names = {index: name for name, index in shader_pass.m_NameIndices}
                bytecode = [
                    reflected(original_records[p.m_BlobIndex].code, p, names) for p in programs
                ]
                # HLSLcc needs geometry declarations before fragment translation.
                order = [0, 2, 1] if geometries else [0, 1]
                translated = compiler.translate({extensions[i]: bytecode[i] for i in order})
                by_extension = dict(zip((extensions[i] for i in order), translated, strict=True))
                sources = [by_extension[extension] for extension in extensions]
                bindings.share_globals(programs, sources, names)
                sources[1] = bindings.varying_locations(
                    sources[2] if geometries else sources[0], sources[1]
                )
                combined = bindings.combine(shader_pass, programs, sources)
                frame = bindings.pack_frame(shader_pass, combined, sources)
                sources[0] = bindings.vertex_origin(sources[0])
                spirv, encoded = compiler.compile({extensions[i]: sources[i] for i in order})
                reordered = dict(
                    zip(
                        (extensions[i] for i in order),
                        zip(spirv, encoded, strict=True),
                        strict=True,
                    )
                )
                binaries = [reordered[extension][0] for extension in extensions]
                verify(
                    combined,
                    names,
                    binaries,
                    list(zip(programs, bytecode, strict=True)),
                    frame,
                )
                code = shader_set([reordered[extension][1] for extension in extensions])
                names = {index: name for name, index in shader_pass.m_NameIndices}
                template = original_records[vertex.m_BlobIndex]
                for index, stage in enumerate(
                    (
                        shader_pass.progVertex,
                        shader_pass.progFragment,
                        shader_pass.progGeometry,
                    )[: len(programs)]
                ):
                    metadata = copy.deepcopy(combined if index == 0 else programs[index])
                    metadata.m_GpuProgramType = 25
                    metadata.m_GlobalKeywordIndices = combined.m_GlobalKeywordIndices
                    metadata.m_LocalKeywordIndices = combined.m_LocalKeywordIndices
                    metadata.m_BlobIndex = len(native)
                    if index:
                        (
                            metadata.m_ConstantBuffers,
                            metadata.m_ConstantBufferBindings,
                        ) = [], []
                        (
                            metadata.m_TextureParams,
                            metadata.m_BufferParams,
                            metadata.m_Samplers,
                        ) = [], [], []
                    stage.m_SubPrograms.append(metadata)
                    native.append(
                        ShaderProgram(
                            25,
                            template.keywords,
                            template.local_keywords,
                            code if index == 0 else b"",
                            serialize_parameters(metadata, names),
                        )
                    )
                pairs += 1
            assert seen == {key(p) for p in fragments}
    if pairs:
        append_platform(shader, 18, native)
    return pairs * 2 + geometry_count, geometry_count
