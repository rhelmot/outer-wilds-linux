"""Reconcile per-stage DXBC metadata with Unity's Vulkan program bindings."""

from __future__ import annotations

import copy
import re
from collections.abc import Sequence

from UnityPy.classes import (
    BufferBinding,
    ConstantBuffer,
    MatrixParameter,
    SamplerParameter,
    SerializedPass,
    SerializedSubProgram,
    TextureParameter,
)


def descriptors(source: str) -> dict[str, tuple[int, int]]:
    declarations = re.findall(
        r"layout\(set = (\d+), binding = (\d+)(?:, std(?:140|430))?\) "
        r"(?:readonly |writeonly |coherent )*(?:uniform|buffer) ([^;{]+)[;{]",
        source,
    )
    return {
        declaration.split()[-1]: (int(descriptor_set), int(binding))
        for descriptor_set, binding, declaration in declarations
    }


def packed(binding: tuple[int, int], mask: int) -> int:
    descriptor_set, slot = binding
    assert descriptor_set < 4 and slot < 128 and 0 < mask < 64
    return slot | descriptor_set << 16 | mask << 26


def varying_locations(producer: str, consumer: str) -> str:
    locations = dict(
        re.findall(
            r"layout\(location = (\d+)\) [^;\n]*\bout\b [^;\n]*\b([vg]s_\w+)\s*;",
            producer,
        )
    )
    by_name = {name: location for location, name in locations.items()}

    def relocate(match: re.Match[str]) -> str:
        return f"layout(location = {by_name[match[2]]}){match[1]}"

    return re.sub(
        r"layout\(location = \d+\)([^;\n]*\bin\b [^;\n]*\b([vg]s_\w+)\s*;)",
        relocate,
        consumer,
    )


def vertex_origin(source: str) -> str:
    assert source.count("void main()") == 1
    if "gl_Layer" in source or "gl_ViewportIndex" in source:
        source = source.replace(
            "#version 440",
            "#version 440\n#extension GL_ARB_shader_viewport_layer_array : require",
            1,
        )
    return source.replace("void main()", "void dxbc_main()", 1) + (
        "\nvoid main() { dxbc_main(); gl_Position.y = -gl_Position.y; }\n"
    )


def share_globals(
    programs: Sequence[SerializedSubProgram], sources: list[str], names: dict[int, str]
) -> None:
    groups = [{names[b.m_NameIndex]: b for b in p.m_ConstantBuffers or []} for p in programs]
    if len(groups) != 2 or any("$Globals" not in group for group in groups):
        return
    if len(groups[0].keys() | groups[1].keys()) < 8:
        return
    left, right = (group["$Globals"] for group in groups)
    if left.m_Size != right.m_Size or left.m_StructParams or right.m_StructParams:
        return

    def occupied(buffer: ConstantBuffer) -> dict[int, tuple[int, int | None, int]]:
        result = {}
        for parameter in [*buffer.m_VectorParams, *buffer.m_MatrixParams]:
            assert parameter.m_Index is not None and parameter.m_ArraySize is not None
            elements = max(1, parameter.m_ArraySize)
            size = (
                parameter.m_RowCount * 16 * elements
                if isinstance(parameter, MatrixParameter)
                else (16 * elements if parameter.m_ArraySize else parameter.m_Dim * 4)
            )
            for offset in range(size):
                result[parameter.m_Index + offset] = (
                    parameter.m_NameIndex,
                    parameter.m_Type,
                    offset,
                )
        return result

    a, b = occupied(left), occupied(right)
    if any(a[offset] != b[offset] for offset in a.keys() & b.keys()):
        return
    descriptor_set, binding = descriptors(sources[0])["VGlobals"]
    sources[1], count = re.subn(
        r"layout\(set = \d+, binding = \d+, std140\) uniform PGlobals\b",
        f"layout(set = {descriptor_set}, binding = {binding}, std140) uniform VGlobals",
        sources[1],
    )
    assert count == 1
    sources[1] = re.sub(r"\b_PGlobals\b", "_VGlobals", sources[1])


def combine(
    shader_pass: SerializedPass,
    programs: Sequence[SerializedSubProgram],
    sources: list[str],
) -> SerializedSubProgram:
    result = copy.deepcopy(programs[0])
    names = {index: name for name, index in shader_pass.m_NameIndices}

    def intern(name: str) -> int:
        for index, existing in names.items():
            if existing == name:
                return index
        index = max(names, default=-1) + 1
        names[index] = name
        shader_pass.m_NameIndices.append((name, index))
        return index

    locations = {
        name: int(location)
        for location, name in re.findall(
            r"layout\(location = (\d+)\) in [^;]+\bin_(\w+)\s*;", sources[0]
        )
    }
    for channel in result.m_Channels.m_Channels:
        semantic = (
            f"TEXCOORD{channel.source - 4}"
            if 4 <= channel.source <= 11
            else ({0: "POSITION0", 1: "NORMAL0", 2: "TANGENT0", 3: "COLOR0"}[channel.source])
        )
        channel.target = 13 + locations[semantic]
    buffers: dict[str, ConstantBuffer] = {}
    bindings: dict[str, BufferBinding] = {}
    storage: dict[str, BufferBinding] = {}
    textures: dict[str, TextureParameter] = {}
    samplers: dict[int, SamplerParameter] = {}
    for index, (program, source) in enumerate(zip(programs, sources, strict=True)):
        mask = 1 << index
        slots = descriptors(source)
        assert not program.m_UAVParams and not program.m_VectorParams and not program.m_MatrixParams
        sampler_names: dict[int, str] = {}
        for texture in program.m_TextureParams or []:
            if texture.m_SamplerIndex is not None and texture.m_SamplerIndex >= 0:
                sampler_names.setdefault(
                    texture.m_SamplerIndex, "sampler" + names[texture.m_NameIndex]
                )
        for buffer in program.m_BufferParams or []:
            name = names[buffer.m_NameIndex]
            storage.setdefault(name, copy.deepcopy(buffer)).m_Index = (
                storage[name].m_Index if name in storage else 0
            ) | packed(slots[name], mask)
        for sampler in program.m_Samplers or []:
            binding = packed(slots[f"sampler_Inline{sampler.sampler}"], mask)
            if sampler.sampler not in samplers:
                samplers[sampler.sampler] = copy.deepcopy(sampler)
                samplers[sampler.sampler].bindPoint = 0
            previous = samplers[sampler.sampler].bindPoint
            assert previous is not None
            samplers[sampler.sampler].bindPoint = previous | binding
        for buffer in program.m_ConstantBuffers or []:
            name = names[buffer.m_NameIndex]
            block = "VPG"[index] + "Globals" if name == "$Globals" else name
            if block == "PGlobals" and block not in slots:
                block = "VGlobals"
            binding = packed(slots[block], mask)
            if block in buffers:
                assert buffers[block].m_Size == buffer.m_Size
                for field in ("m_VectorParams", "m_MatrixParams", "m_StructParams"):
                    target = getattr(buffers[block], field)
                    for parameter in getattr(buffer, field) or []:
                        if parameter not in target:
                            target.append(copy.deepcopy(parameter))
                bindings[block].m_Index |= binding
            else:
                buffers[block] = copy.deepcopy(buffer)
                buffers[block].m_NameIndex = intern(block)
                bindings[block] = copy.deepcopy(
                    next(
                        b
                        for b in program.m_ConstantBufferBindings or []
                        if b.m_NameIndex == buffer.m_NameIndex
                    )
                )
                bindings[block].m_NameIndex = intern(block)
                bindings[block].m_Index = binding
        for texture in program.m_TextureParams or []:
            name = names[texture.m_NameIndex]
            item = copy.deepcopy(texture)
            item.m_Index = packed(slots[name], mask)
            assert item.m_SamplerIndex is not None
            if item.m_SamplerIndex >= 0:
                item.m_SamplerIndex = packed(slots[sampler_names[item.m_SamplerIndex]], mask)
            if name not in textures:
                textures[name] = item
            else:
                previous = textures[name]
                assert previous.m_Index is not None and item.m_Index is not None
                previous.m_Index |= item.m_Index
                assert previous.m_SamplerIndex is not None
                if previous.m_SamplerIndex < 0:
                    previous.m_SamplerIndex = item.m_SamplerIndex
                elif item.m_SamplerIndex >= 0:
                    assert previous.m_SamplerIndex & 0x3FFFFFF == item.m_SamplerIndex & 0x3FFFFFF
                    previous.m_SamplerIndex |= item.m_SamplerIndex
    result.m_ConstantBuffers = list(buffers.values())
    result.m_ConstantBufferBindings = list(bindings.values())
    result.m_TextureParams = list(textures.values())
    result.m_BufferParams = list(storage.values())
    result.m_Samplers = list(samplers.values())
    result.m_GpuProgramType = 25
    return result


def pack_frame(
    shader_pass: SerializedPass, program: SerializedSubProgram, sources: list[str]
) -> dict[str, int]:
    buffers = program.m_ConstantBuffers or []
    if len(buffers) <= 8:
        return {}
    names = {index: name for name, index in shader_pass.m_NameIndices}
    frame_names = {
        "UnityPerCamera",
        "UnityPerFrame",
        "UnityLighting",
        "UnityShadows",
        "UnityProbeVolume",
    }
    parts = [b for b in buffers if names[b.m_NameIndex] in frame_names][: len(buffers) - 7]
    assert len(parts) >= len(buffers) - 7
    identifiers = {p.m_NameIndex for p in parts}
    offsets: dict[str, int] = {}
    merged = copy.deepcopy(parts[0])
    merged.m_NameIndex = next(
        (i for i, name in names.items() if name == "UnifiedFrame"), max(names) + 1
    )
    if merged.m_NameIndex not in names:
        shader_pass.m_NameIndices.append(("UnifiedFrame", merged.m_NameIndex))
    merged.m_Size = 0
    merged.m_VectorParams, merged.m_MatrixParams, merged.m_StructParams = [], [], []
    for part in parts:
        offsets[names[part.m_NameIndex]] = merged.m_Size
        for field in ("m_VectorParams", "m_MatrixParams", "m_StructParams"):
            for parameter in copy.deepcopy(getattr(part, field) or []):
                parameter.m_Index += merged.m_Size
                getattr(merged, field).append(parameter)
        merged.m_Size += part.m_Size
    assert merged.m_Size <= 16384
    bindings = program.m_ConstantBufferBindings or []
    selected = [b for b in bindings if b.m_NameIndex in identifiers]
    binding = copy.deepcopy(selected[0])
    binding.m_NameIndex = merged.m_NameIndex
    for other in selected[1:]:
        binding.m_Index |= other.m_Index & ~0x3FFFFFF
    descriptor_set, slot = (binding.m_Index >> 16) & 127, binding.m_Index & 65535
    bodies: dict[str, str] = {}
    used: list[bool] = []
    for index, source in enumerate(sources):
        used.append(False)
        for name in offsets:
            pattern = (
                rf"layout\(set = \d+, binding = \d+, std140\) uniform {name} "
                rf"\{{([^}}]+)\}} _{name};"
            )
            match = re.search(pattern, source)
            if match:
                used[index] = True
                if name in bodies:
                    assert bodies[name] == match[1]
                bodies[name] = match[1]
                source = source[: match.start()] + source[match.end() :]
                source = re.sub(rf"\b_{name}\b", f"_frame._{name}", source)
        sources[index] = source
    assert bodies.keys() == offsets.keys()
    declaration = "".join(
        f"struct FramePart{i} {{{bodies[name]}}};\n" for i, name in enumerate(offsets)
    )
    declaration += (
        f"layout(set = {descriptor_set}, binding = {slot}, std140) uniform UnifiedFrame {{\n"
    )
    declaration += (
        "".join(f"    FramePart{i} _{name};\n" for i, name in enumerate(offsets)) + "} _frame;\n"
    )
    for index, source in enumerate(sources):
        if used[index]:
            first_declaration = re.search(r"(?m)^layout\(", source)
            assert first_declaration is not None
            position = first_declaration.start()
            sources[index] = source[:position] + declaration + source[position:]
    program.m_ConstantBuffers = [b for b in buffers if b.m_NameIndex not in identifiers] + [merged]
    program.m_ConstantBufferBindings = [b for b in bindings if b.m_NameIndex not in identifiers] + [
        binding
    ]
    return offsets
