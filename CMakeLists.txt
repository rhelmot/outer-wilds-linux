cmake_minimum_required(VERSION 3.10)
project(ow-shader-fab C CXX ASM)

set(SMOLV_DIR "${CMAKE_CURRENT_SOURCE_DIR}/deps/smol-v")
set(HLSLCC_DIR "${CMAKE_CURRENT_SOURCE_DIR}/deps/HLSLcc")

add_subdirectory(preload_modules)
add_subdirectory(shader_compiler)
