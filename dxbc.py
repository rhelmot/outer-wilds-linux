from __future__ import annotations

from typing import ClassVar, Self
from dataclasses import dataclass, field
import logging
import copy
from enum import IntEnum, IntFlag

from UnityPy.classes.generated import ConstantBuffer, MatrixParameter, VectorParameter, StructParameter
from UnityPy.streams import EndianBinaryReader, EndianBinaryWriter
from UnityPy.classes import BufferBinding, Shader, SerializedSubProgram, SerializedProgram
# from UnityPy.export.ShaderConverter import ShaderSubProgram, parse_shader_programs
from attrs import fields

log = logging.getLogger(__name__)

class D3DShaderVariableClass(IntEnum):
    D3D_SVC_SCALAR = 0
    D3D_SVC_VECTOR = 1
    D3D_SVC_MATRIX_ROWS = 2
    D3D_SVC_MATRIX_COLUMNS = 3
    D3D_SVC_OBJECT = 4
    D3D_SVC_STRUCT = 5
    D3D_SVC_INTERFACE_CLASS = 6
    D3D_SVC_INTERFACE_POINTER = 7

class D3DShaderVariableType(IntEnum):
    D3D_SVT_VOID = 0
    D3D_SVT_BOOL = 1
    D3D_SVT_INT = 2
    D3D_SVT_FLOAT = 3
    D3D_SVT_STRING = 4
    D3D_SVT_TEXTURE = 5
    D3D_SVT_TEXTURE1D = 6
    D3D_SVT_TEXTURE2D = 7
    D3D_SVT_TEXTURE3D = 8
    D3D_SVT_TEXTURECUBE = 9
    D3D_SVT_SAMPLER = 10
    D3D_SVT_SAMPLER1D = 11
    D3D_SVT_SAMPLER2D = 12
    D3D_SVT_SAMPLER3D = 13
    D3D_SVT_SAMPLERCUBE = 14
    D3D_SVT_PIXELSHADER = 15
    D3D_SVT_VERTEXSHADER = 16
    D3D_SVT_PIXELFRAGMENT = 17
    D3D_SVT_VERTEXFRAGMENT = 18
    D3D_SVT_UINT = 19
    D3D_SVT_UINT8 = 20
    D3D_SVT_GEOMETRYSHADER = 21
    D3D_SVT_RASTERIZER = 22
    D3D_SVT_DEPTHSTENCIL = 23
    D3D_SVT_BLEND = 24
    D3D_SVT_BUFFER = 25
    D3D_SVT_CBUFFER = 26
    D3D_SVT_TBUFFER = 27
    D3D_SVT_TEXTURE1DARRAY = 28
    D3D_SVT_TEXTURE2DARRAY = 29
    D3D_SVT_RENDERTARGETVIEW = 30
    D3D_SVT_DEPTHSTENCILVIEW = 31
    D3D_SVT_TEXTURE2DMS = 32
    D3D_SVT_TEXTURE2DMSARRAY = 33
    D3D_SVT_TEXTURECUBEARRAY = 34
    D3D_SVT_HULLSHADER = 35
    D3D_SVT_DOMAINSHADER = 36
    D3D_SVT_INTERFACE_POINTER = 37
    D3D_SVT_COMPUTESHADER = 38
    D3D_SVT_DOUBLE = 39
    D3D_SVT_RWTEXTURE1D = 40
    D3D_SVT_RWTEXTURE1DARRAY = 41
    D3D_SVT_RWTEXTURE2D = 42
    D3D_SVT_RWTEXTURE2DARRAY = 43
    D3D_SVT_RWTEXTURE3D = 44
    D3D_SVT_RWBUFFER = 45
    D3D_SVT_BYTEADDRESS_BUFFER = 46
    D3D_SVT_RWBYTEADDRESS_BUFFER = 47
    D3D_SVT_STRUCTURED_BUFFER = 48
    D3D_SVT_RWSTRUCTURED_BUFFER = 49
    D3D_SVT_APPEND_STRUCTURED_BUFFER = 50
    D3D_SVT_CONSUME_STRUCTURED_BUFFER = 51
    D3D_SVT_MIN8FLOAT = 52
    D3D_SVT_MIN10FLOAT = 53
    D3D_SVT_MIN16FLOAT = 54
    D3D_SVT_MIN12INT = 55
    D3D_SVT_MIN16INT = 56
    D3D_SVT_MIN16UINT = 57
    D3D_SVT_INT16 = 58
    D3D_SVT_UINT16 = 59
    D3D_SVT_FLOAT16 = 60
    D3D_SVT_INT64 = 61
    D3D_SVT_UINT64 = 62

class D3DShaderVariableFlags(IntFlag):
    D3D_SVF_USERPACKED = 1
    D3D_SVF_USED = 2
    D3D_SVF_INTERFACE_POINTER = 4
    D3D_SVF_INTERFACE_PARAMETER = 8

class D3DShaderCbufferFlags(IntFlag):
    D3D_CBF_USERPACKED = 1

class D3DCbufferType(IntEnum):
    D3D11_CT_CBUFFER = 1
    D3D11_CT_TBUFFER = 2
    D3D11_CT_INTERFACE_POINTERS = 3
    D3D11_CT_RESOURCE_BIND_INFO = 4

@dataclass
class DXBC:
    magic: bytes
    digest: bytes
    version: tuple[int, int]
    bytes_size: int
    parts: list[DxPart]

    @classmethod
    def from_reader(cls, reader: EndianBinaryReader):
        start_pos = reader.Position
        magic = reader.read(4)
        if magic != b'DXBC':
            raise ValueError("Probably not actually DXBC")

        digest = reader.read(16)
        maj, min = reader.read_u_short_array(2)
        size = reader.read_u_int()
        part_offsets = reader.read_u_int_array()
        parts = []
        for poff in part_offsets:
            reader.Position = start_pos + poff
            pname = reader.read(4)
            psize = reader.read_u_int()
            pcls = DX_PARTS.get(pname, DxPartUnknown)
            parts.append(pcls.from_reader(reader, psize))
            parts[-1].name = pname

        if start_pos + size != reader.Position:
            log.warning("DXBC size is wrong: claims %s, actually %s", size, reader.Position - start_pos)

        return cls(magic, digest, (maj, min), size, parts)

@dataclass
class DxPart:
    NAME: ClassVar[bytes] = b''

    @classmethod
    def __init_subclass__(cls) -> None:
        if cls.NAME:
            DX_PARTS[cls.NAME] = cls

    @classmethod
    def from_reader(cls, reader: EndianBinaryReader, size: int):
        raise NotImplementedError

DX_PARTS: dict[bytes, type[DxPart]] = {}

@dataclass
class DxPartUnknown(DxPart):
    data: bytes = field(repr=False)
    name: bytes = b''

    @classmethod
    def from_reader(cls, reader: EndianBinaryReader, size: int):
        return cls(reader.read(size))

@dataclass
class DxPartRDEF(DxPart):
    NAME = b'RDEF'

    constant_buffers: list[DxRdefConstantBuffer]
    resource_bindings: list[DxRdefResourceBinding]
    version: tuple[int, int]
    program_type: int
    flags: int
    creator: bytes

    name: bytes = field(repr=False, default=b'')

    @classmethod
    def from_reader(cls, reader: EndianBinaryReader, size: int):
        start_pos = reader.Position

        const_count = reader.read_u_int()
        const_offset = reader.read_u_int()
        rsrc_count = reader.read_u_int()
        rsrc_offset = reader.read_u_int()
        minor_version, major_version = reader.read_u_byte_array(2)
        program_ty = reader.read_u_short()
        flags = reader.read_u_int()
        creator_offset = reader.read_u_int()
        breakpoint()

@dataclass
class DxRdefConstantBuffer:
    name: str
    size: int
    variables: list[DxRdefVariable]
    flags: int
    buffer_type: int

    @classmethod
    def from_unity(cls, buf: ConstantBuffer, names: dict[int, str]) -> Self:
        return cls(
            name=names[buf.m_NameIndex],
            size=buf.m_Size,
            variables=[
                DxRdefVariable.from_unity(var, names) for var in buf.m_VectorParams + buf.m_MatrixParams + (buf.m_StructParams or [])
            ],
            flags=D3DShaderCbufferFlags(0),
            buffer_type=D3DCbufferType.D3D11_CT_CBUFFER,
        )

@dataclass
class DxRdefVariable:
    name: str
    offset: int
    size: int
    flags: int
    type: DxRdefVariableType
    default: bytes | None

    @classmethod
    def from_unity(cls, var: MatrixParameter | VectorParameter | StructParameter, names: dict[int, str]) -> Self:
        assert var.m_OffsetInConstantBuffer is not None
        match var:
            case MatrixParameter():
                ty = DxRdefVariableType(
                    D3DShaderVariableClass.D3D_SVC_MATRIX_COLUMNS,  # ?? rows?
                    D3DShaderVariableType(var.m_Type),
                    matrix_rows=var.m_RowCount,
                    matrix_columns=...,
                )
            case VectorParameter():
                ty = DxRdefVariableType(
                    D3DShaderVariableClass.D3D_SVC_VECTOR,
                    D3DShaderVariableType(var.m_Type),
                    array_elements=var.m_ArraySize,
                )
            case StructParameter():
                raise NotImplementedError("I don't know if we need struct parameters")
        return cls(
            names[var.m_NameIndex],
            offset=var.m_OffsetInConstantBuffer,
            size=var.m_ArraySize,
            flags=D3DShaderVariableFlags.D3D_SVF_USED,
            type=ty,
            default=None if ... else ...,
        )

@dataclass
class DxRdefVariableType:
    variable_class: int
    variable_type: int
    matrix_rows: int = 0
    matrix_columns: int = 0
    array_elements: int = 0
    # struct_members: list[DxRdefStructMember] = field(default_factory=list)

@dataclass
class DxRdefResourceBinding:
    name: str
    input_type: int
    return_type: int
    view_dimension: int
    sample: int
    bind_point: int
    bind_count: int
    input_flags: int

    @classmethod
    def from_unity(cls, buf: BufferBinding, names: dict[int, str]) -> Self:
        return cls(
            name=names[buf.m_NameIndex],
            input_type=...,
            return_type=...,
            view_dimension=...,
            sample=...,
            bind_point=...,
            bind_count=...,
            input_flags=...,
        )


# def shader_to_dxbcs(shader: Shader) -> list[DXBC]:
#     programs = parse_shader_programs(shader)
#     if 4 not in programs:
#         raise ValueError("Not a D3D unity shader")
#     program = programs[4]

#     dxbc_subprograms = []
#     for subprogram in program.m_SubPrograms:
#         offset = subprogram.m_ProgramCode.index(b'DXBC')
#         parsed = DXBC.from_reader(EndianBinaryReader(subprogram.m_ProgramCode[offset:], '<'))
#         dxbc_subprograms.append(parsed)

#     assert shader.m_ParsedForm is not None
#     for subshader in shader.m_ParsedForm.m_SubShaders:
#         for pass_ in subshader.m_Passes:
#             pass

#     return dxbc_subprograms

def add_resources_part(dx: DXBC, subprogram: SerializedSubProgram, program: SerializedProgram, names: dict[int, str]):
    buffers = []
    resources = []
    if subprogram.m_ConstantBuffers is not None:
        if program.m_ParameterBlobIndices:
            breakpoint()
            print("Found extant parameter blob indices")
        buffers.extend(DxRdefConstantBuffer.from_unity(buf, names) for buf in subprogram.m_ConstantBuffers)
    if subprogram.m_ConstantBufferBindings is not None:
        for buf in subprogram.m_ConstantBufferBindings:
            resources.append(DxRdefResourceBinding.from_unity(buf, names))
    dx.parts.append(DxPartRDEF(
        constant_buffers=constants,
        resource_bindings=bindings,
        version=...,
        program_type=...,
        flags=...,
        creator=b'UnityPy extractor',
    ))

def add_hlsl_shader(shader: Shader, programs):
    encoded = serialize_shader_programs(programs)
    shader_params = fields(shader)
    shader_params.update(
        compressedBlob=encoded,
        compressedLengths=...,
        decompressedLengths=...,
        decompressedSize=...,
    )
    return Shader(**shader_params)
