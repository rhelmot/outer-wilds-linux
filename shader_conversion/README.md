# DXBC to Vulkan

This package converts Unity 2019.4 graphics and compute shader programs to Unity's native Vulkan
representation. It discovers Shader and ComputeShader objects without a game-specific shader list.
Duplicate names are handled through asset paths and object IDs.

Build the helper against HLSLcc and Unity-compatible SMOL-V sources:

```sh
cmake -S shader_conversion -B build -G Ninja \
  -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
  -DHLSLCC_DIR=/path/to/HLSLcc -DSMOLV_DIR=/path/to/smol-v
cmake --build build
pip install -e /path/to/patched/UnityPy -e .
unify-shaders /original/Game_Data /output/Game_Data \
  --compiler build/unify-shaderc --cache /path/to/compiler-cache
```

The current integration requires the accompanying UnityPy ShaderProgram API addition and HLSLcc
patches. The tested SMOL-V revision is `439c16608367b4301a06999466ea3b57aa9ebe9f`; newer encoders
can produce a format this Unity player cannot decode. glslangValidator and spirv-val must be on PATH.

The pipeline:

1. Read compressed subprograms through UnityPy and recover stripped DXBC reflection from Unity metadata.
2. Translate related stages together with HLSLcc, then reconcile stage interfaces and resource bindings.
3. Adapt Unity's Vulkan vertex origin and pack frame constant buffers where its eight-buffer limit requires it.
4. Compile and link GLSL, validate SPIR-V, and verify SMOL-V encoding by decoding it again.
5. Append Vulkan platform records while preserving original Direct3D records. Compute kernels use raw SPIR-V.
6. Reload serialized assets and check binding records, vertex locations, and unchanged objects before publishing
   each output asset. Storage strides, packed-buffer offsets and compute workgroups are checked during conversion.
7. Audit streamed bundles and scenes, rejecting additional shaders that this command does not yet rewrite.

Tessellation, graphics UAVs and compute sampler metadata are currently unsupported and fail explicitly.
Other Unity versions require their shader-record layouts and Vulkan conventions to be verified first.
`--shader NAME` restricts a diagnostic run; a full conversion needs no selection arguments.

Shader-blob layouts were informed by UnityPy's shader exporter and AssetRipper's ShaderSubProgram and
ShaderSubProgramBlob format implementations. DXBC and SPIR-V handling follows their binary container
and instruction layouts. Shader translation, GLSL compilation, SPIR-V validation and compression remain
the responsibility of HLSLcc, glslang, SPIRV-Tools and SMOL-V respectively.

The UnityPy record tests can use an existing unmodified asset without storing game files in the repository:

```sh
UNITY_SHADER_ASSET=/original/Game_Data/Resources/unity_builtin_extra \
  python -m unittest discover -s /path/to/UnityPy/tests -p test_shader_program.py -v
```

The optional `unity2019-particle-fences` library is a separate runtime compatibility module, specific to
the Linux Mono nondevelopment player with build ID `5afc429c58c290e76499eeca0d6824c646d117ea`.
It does not participate in shader conversion.
