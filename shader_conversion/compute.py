from __future__ import annotations

import copy
from typing import TypedDict

from . import dxbc
from .compiler import Compiler
from .spirv import interface


class Resource(TypedDict):
    name: str
    generatedName: str
    bindPoint: int
    samplerBindPoint: int
    texDimension: int


class Kernel(TypedDict):
    name: str
    cbs: list[Resource]
    textures: list[Resource]
    inBuffers: list[Resource]
    outBuffers: list[Resource]
    builtinSamplers: list[Resource]
    threadGroupSize: list[int]
    code: list[int]


class ConstantBuffer(TypedDict):
    name: str
    byteSize: int


class Variant(TypedDict):
    targetRenderer: int
    constantBuffers: list[ConstantBuffer]
    kernels: list[Kernel]


class ComputeShader(TypedDict):
    m_Name: str
    variants: list[Variant]


def convert(tree: ComputeShader, compiler: Compiler) -> int:
    variants = tree["variants"]
    if any(v["targetRenderer"] == 21 for v in variants):
        return 0
    original = next((v for v in variants if v["targetRenderer"] == 2), None)
    if original is None:
        return 0
    native = copy.deepcopy(original)
    native["targetRenderer"] = 21
    kernels = native["kernels"]
    for kernel in kernels:
        if kernel["builtinSamplers"]:
            raise NotImplementedError("Compute sampler metadata")
        code = bytes(kernel["code"])
        sizes = [(b["name"], b["byteSize"]) for b in native["constantBuffers"]]
        resources = [dxbc.Resource(r["name"], 0, r["bindPoint"]) for r in kernel["cbs"]]
        for texture in kernel["textures"]:
            assert texture["texDimension"] == 2 and texture["samplerBindPoint"] == -1
            resources.append(dxbc.Resource(texture["name"], 2, texture["bindPoint"], 4, 5))
        for group, kind in ((kernel["inBuffers"], 5), (kernel["outBuffers"], 6)):
            resources.extend(dxbc.Resource(r["name"], kind, r["bindPoint"], 1, 4) for r in group)
        source = compiler.translate({"comp": dxbc.restore(code, sizes, resources)})[0]
        binaries, _ = compiler.compile({"comp": source})
        result = binaries[0]
        layout = interface(result)
        assert layout.workgroup == tuple(kernel["threadGroupSize"])
        expected: set[tuple[int, int]] = set()
        expected_strides = {}
        strides = dxbc.storage_strides(code)
        for group, kind in (
            (kernel["cbs"], 0),
            (kernel["textures"], 2),
            (kernel["inBuffers"], 5),
            (kernel["outBuffers"], 6),
        ):
            for resource in group:
                candidates = [
                    name
                    for name in layout.descriptors
                    if name == resource["name"] or name.startswith(resource["name"] + "_origX")
                ]
                assert len(candidates) == 1, (resource["name"], candidates)
                name = candidates[0]
                binding = layout.descriptors[name]
                expected.add(binding)
                if kind in (5, 6):
                    expected_strides[binding] = strides[kind, resource["bindPoint"]]
                resource["bindPoint"] = (
                    binding[0] << 16 | binding[1] | (1 << 25 if kind == 6 else 0)
                )
                if name != resource["name"]:
                    resource["generatedName"] = name
        assert expected == set(layout.descriptors.values()) and layout.storage == expected_strides
        kernel["code"] = list(result)
    variants.append(native)
    return len(kernels)
