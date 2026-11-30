add_library(preload SHARED
	particle_fences.c
	particle_fences.S
)
set_property(TARGET preload PROPERTY POSITION_INDEPENDENT_CODE ON)
target_link_libraries(preload PRIVATE dl)
install(TARGETS preload)
