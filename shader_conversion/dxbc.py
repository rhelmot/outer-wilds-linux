"""Restore resource reflection omitted from Unity's DXBC containers."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Sequence


def chunks(code: bytes) -> list[tuple[bytes, bytes]]:
    if code[:4] != b"DXBC" or struct.unpack_from("<I", code, 24)[0] != len(code):
        raise ValueError("Invalid DXBC container")
    result = []
    for index in range(struct.unpack_from("<I", code, 28)[0]):
        offset = struct.unpack_from("<I", code, 32 + index * 4)[0]
        size = struct.unpack_from("<I", code, offset + 4)[0]
        result.append((code[offset : offset + 4], code[offset + 8 : offset + 8 + size]))
    return result


def storage_strides(code: bytes) -> dict[tuple[int, int], int]:
    tokens = next(data for name, data in chunks(code) if name in (b"SHDR", b"SHEX"))
    words = struct.unpack(f"<{len(tokens) // 4}I", tokens)
    position = 2
    strides = {}
    while position < len(words):
        opcode = words[position] & 2047
        length = words[position + 1] if opcode == 53 else (words[position] >> 24) & 127
        if length == 0 or position + length > len(words):
            raise ValueError("Invalid DXBC instruction length")
        if opcode in (158, 162):
            assert length == 4
            strides[(6 if opcode == 158 else 5, words[position + 2])] = words[position + 3]
        position += length
    return strides


@dataclass(frozen=True)
class Resource:
    name: str
    kind: int
    binding: int
    dimension: int = 0
    returns: int = 0


def restore(
    code: bytes, buffers: Sequence[tuple[str, int]], resources: Sequence[Resource]
) -> bytes:
    container = chunks(code)
    if any(name == b"RDEF" for name, _ in container):
        return code
    instructions = next(data for name, data in container if name in (b"SHDR", b"SHEX"))
    major = (struct.unpack_from("<I", instructions)[0] >> 4) & 15
    assert major in (4, 5)
    strides = storage_strides(code)
    records = [(name, size, False) for name, size in buffers]
    records += [(r.name, strides[r.kind, r.binding], True) for r in resources if r.kind in (5, 6)]
    resource_table = 28 + 24 * len(records)
    reflection = bytearray(resource_table + 32 * len(resources))

    def append(data: bytes) -> int:
        offset = len(reflection)
        reflection.extend(data)
        reflection.extend(bytes(-len(reflection) % 4))
        return offset

    for index, (name, size, structured) in enumerate(records):
        assert size > 0 and size % (4 if structured else 16) == 0
        name_offset = append(name.encode() + b"\0")
        variable_name = append(b"$Element\0" if structured else b"_raw_data\0")
        element = append(
            struct.pack(
                "<6HI",
                0 if structured else 1,
                19 if structured else 3,
                1,
                1 if structured else 4,
                size // (4 if structured else 16),
                0,
                0,
            )
        )
        variable = struct.pack("<6I", variable_name, 0, size, 2, element, 0)
        if major == 5:
            variable += bytes(16)
        variables = append(variable)
        struct.pack_into(
            "<6I",
            reflection,
            28 + index * 24,
            name_offset,
            1,
            variables,
            size,
            0,
            3 if structured else 0,
        )
    for index, resource in enumerate(resources):
        name = append(resource.name.encode() + b"\0")
        struct.pack_into(
            "<8I",
            reflection,
            resource_table + index * 32,
            name,
            resource.kind,
            resource.returns,
            resource.dimension,
            0xFFFFFFFF,
            resource.binding,
            1,
            0,
        )
    creator = append(b"unify\0")
    struct.pack_into(
        "<7I",
        reflection,
        0,
        len(records),
        28,
        len(resources),
        resource_table,
        major << 8,
        0,
        creator,
    )
    container.append((b"RDEF", bytes(reflection)))
    output = bytearray(
        b"DXBC" + bytes(16) + struct.pack("<3I", 1, 0, len(container)) + bytes(4 * len(container))
    )
    for index, (name, data) in enumerate(container):
        struct.pack_into("<I", output, 32 + index * 4, len(output))
        output.extend(name + struct.pack("<I", len(data)) + data)
    struct.pack_into("<I", output, 24, len(output))
    return bytes(output)
