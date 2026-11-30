"""Read the SPIR-V interface needed to verify Unity binding metadata."""

from __future__ import annotations

import struct
from dataclasses import dataclass


@dataclass
class Interface:
    descriptors: dict[str, tuple[int, int]]
    inputs: dict[str, int]
    storage: dict[tuple[int, int], int]
    offsets: dict[tuple[str, str], int]
    workgroup: tuple[int, int, int] | None


def interface(code: bytes) -> Interface:
    words = struct.unpack(f"<{len(code) // 4}I", code)
    assert words[0] == 0x07230203
    names: dict[int, str] = {}
    members: dict[tuple[int, int], str] = {}
    decorations: dict[tuple[int, int], int] = {}
    offsets: dict[tuple[int, int], int] = {}
    structures: dict[int, tuple[int, ...]] = {}
    pointers: dict[int, int] = {}
    variables: dict[int, tuple[int, int]] = {}
    workgroup = None
    position = 5

    def string(data: tuple[int, ...]) -> str:
        return struct.pack(f"<{len(data)}I", *data).split(b"\0", 1)[0].decode()

    while position < len(words):
        length, opcode = words[position] >> 16, words[position] & 65535
        assert length > 0 and position + length <= len(words)
        data = words[position + 1 : position + length]
        if opcode == 5:
            names[data[0]] = string(data[1:])
        elif opcode == 6:
            members[data[0], data[1]] = string(data[2:])
        elif opcode == 16 and data[1] == 17:
            workgroup = data[2], data[3], data[4]
        elif opcode == 30:
            structures[data[0]] = data[1:]
        elif opcode == 32:
            pointers[data[0]] = data[2]
        elif opcode == 59:
            variables[data[1]] = data[0], data[2]
        elif opcode == 71:
            assert len(data) >= 2
            decorations[data[0], data[1]] = data[2] if len(data) > 2 else 0
        elif opcode == 72 and data[2] == 35:
            offsets[data[0], data[1]] = data[3]
        position += length
    descriptors = {}
    storage = {}
    inputs = {}
    for ident, (pointer, kind) in variables.items():
        if (ident, 33) in decorations:
            binding = decorations[ident, 34], decorations[ident, 33]
            structure = pointers[pointer]
            descriptors[names[structure] if structure in structures else names[ident]] = binding
            if (structure, 3) in decorations:
                element = structures[structure][0]
                storage[binding] = decorations[element, 6]
        if kind == 1 and (ident, 30) in decorations:
            inputs[names[ident]] = decorations[ident, 30]
    return Interface(
        descriptors,
        inputs,
        storage,
        {(names[ident], members[ident, index]): value for (ident, index), value in offsets.items()},
        workgroup,
    )
