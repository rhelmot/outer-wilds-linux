set(HLSLCC_LIBRARY_SHARED OFF CACHE BOOL "" FORCE)
add_subdirectory("${HLSLCC_DIR}" hlslcc EXCLUDE_FROM_ALL)

add_executable(unify-shaderc compiler.cpp "${SMOLV_DIR}/source/smolv.cpp")
target_include_directories(unify-shaderc PRIVATE "${SMOLV_DIR}/source")
target_link_libraries(unify-shaderc PRIVATE hlslcc)
target_compile_features(unify-shaderc PRIVATE cxx_std_17)
target_compile_options(unify-shaderc PRIVATE -Wall -Wextra)
install(TARGETS unify-shaderc)
