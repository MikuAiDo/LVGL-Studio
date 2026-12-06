cmake_minimum_required(VERSION 3.20)

project(lvgl_simulator LANGUAGES C CXX)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS ON)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

# ---------------------------------------------------------------------------
# User-configurable options
# ---------------------------------------------------------------------------
set(SIM_USER_DIR "${CMAKE_CURRENT_SOURCE_DIR}/user_app" CACHE PATH
    "Directory containing your portable LVGL UI sources (recursively compiled)")
set(SIM_APP_ENTRY "app_ui_init" CACHE STRING
    "Name of the void(void) function that builds the UI")
set(SIM_LVGL_DIR "${CMAKE_CURRENT_SOURCE_DIR}/third_party/lvgl" CACHE PATH
    "LVGL source directory (must be v9.2.x)")
set(SIM_LV_CONF_DIR "" CACHE PATH
    "Optional directory containing lv_conf.h; leave empty to use the simulator default")
set(SIM_BUILD_SAMPLE ON CACHE BOOL
    "Compile the sample UI in user_app/sample")
set(SIM_HAL_STUBS ON CACHE BOOL
    "Compile the HAL_GetTick/HAL_Delay stubs (turn off if your code provides them)")
set(SIM_EXTRA_DEFINES "" CACHE STRING
    "Extra preprocessor definitions (semicolon-separated)")
set(SIM_EXTRA_INCLUDE_DIRS "" CACHE STRING
    "Extra include directories (semicolon-separated)")
set(SIM_ASSET_DIR "${CMAKE_CURRENT_SOURCE_DIR}/assets" CACHE PATH
    "Directory containing images/ and fonts/ asset C files")
if(NOT SIM_ASSET_DIR)
    set(SIM_ASSET_DIR "${CMAKE_CURRENT_SOURCE_DIR}/assets" CACHE PATH
        "Directory containing images/ and fonts/ asset C files" FORCE)
endif()

# ---------------------------------------------------------------------------
# LVGL Studio generated configuration
# ---------------------------------------------------------------------------
set(STUDIO_COLOR_DEPTH 16 CACHE STRING "LVGL colour depth: 1 (I1), 8 (L8), 16 (RGB565), 24 (RGB888), 32 (XRGB8888)")
set(STUDIO_LV_MEM_KB 16384 CACHE STRING "LVGL internal heap in KB")
set(STUDIO_LOG_ENABLE ON CACHE BOOL "Enable LVGL logging")
set(STUDIO_LOG_LEVEL "LV_LOG_LEVEL_WARN" CACHE STRING "LVGL log level token")
set(STUDIO_DEFAULT_FONT "&lv_font_montserrat_14" CACHE STRING "LVGL default font pointer")
set(STUDIO_FONT_MONTSERRAT_14 ON CACHE BOOL "Enable Montserrat 14")
set(STUDIO_FONT_MONTSERRAT_16 ON CACHE BOOL "Enable Montserrat 16")
set(STUDIO_FONT_MONTSERRAT_20 ON CACHE BOOL "Enable Montserrat 20")
set(STUDIO_FONT_MONTSERRAT_28 ON CACHE BOOL "Enable Montserrat 28")
set(STUDIO_USE_CHART ON CACHE BOOL "Enable chart widget")
set(STUDIO_USE_ARC ON CACHE BOOL "Enable arc widget")
set(STUDIO_USE_SLIDER ON CACHE BOOL "Enable slider widget")
set(STUDIO_USE_SWITCH ON CACHE BOOL "Enable switch widget")
set(STUDIO_USE_TEXTAREA ON CACHE BOOL "Enable textarea widget")
set(STUDIO_USE_KEYBOARD ON CACHE BOOL "Enable keyboard widget")
set(STUDIO_USE_TABLE ON CACHE BOOL "Enable table widget")
set(STUDIO_USE_DROPDOWN ON CACHE BOOL "Enable dropdown widget")
set(STUDIO_USE_ROLLER ON CACHE BOOL "Enable roller widget")
set(STUDIO_USE_TABVIEW ON CACHE BOOL "Enable tabview widget")
set(STUDIO_USE_CALENDAR ON CACHE BOOL "Enable calendar widget")
set(STUDIO_USE_CANVAS ON CACHE BOOL "Enable canvas widget")
set(STUDIO_USE_IMAGE ON CACHE BOOL "Enable image widget")

if(NOT STUDIO_COLOR_DEPTH MATCHES "^(1|8|16|24|32)$")
    message(FATAL_ERROR "STUDIO_COLOR_DEPTH must be 1, 8, 16, 24 or 32")
endif()
if(STUDIO_LV_MEM_KB LESS 256)
    message(FATAL_ERROR "STUDIO_LV_MEM_KB must be at least 256")
endif()

file(MAKE_DIRECTORY "${CMAKE_BINARY_DIR}/generated")
configure_file(
    "${CMAKE_CURRENT_SOURCE_DIR}/studio_config.h.in"
    "${CMAKE_BINARY_DIR}/generated/studio_config.h"
    @ONLY
)

set(SDL2_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/third_party/SDL2")
if(NOT EXISTS "${SDL2_ROOT}/include/SDL2/SDL.h")
    message(FATAL_ERROR "SDL2 development files not found in ${SDL2_ROOT}")
endif()
if(NOT EXISTS "${SIM_LVGL_DIR}/lvgl.h")
    message(FATAL_ERROR "LVGL source not found in ${SIM_LVGL_DIR}")
endif()

# ---------------------------------------------------------------------------
# SDL2
# ---------------------------------------------------------------------------
# The MinGW linker (ld) does not reliably accept absolute paths containing
# non-ASCII characters. Copy the import library next to the build files and
# link it through a relative -L. path so Chinese project directories work.
configure_file("${SDL2_ROOT}/lib/libSDL2.dll.a" "${CMAKE_BINARY_DIR}/libSDL2.dll.a" COPYONLY)

# ---------------------------------------------------------------------------
# LVGL
# ---------------------------------------------------------------------------
# Use #include "lv_conf.h" (LV_CONF_INCLUDE_SIMPLE) instead of a path macro.
# This avoids escaping problems with non-ASCII project paths on Windows.
set(LV_CONF_PATH "" CACHE STRING "" FORCE)
set(LV_CONF_INCLUDE_SIMPLE ON CACHE BOOL "" FORCE)
set(LV_CONF_BUILD_DISABLE_EXAMPLES ON CACHE BOOL "" FORCE)
set(LV_CONF_BUILD_DISABLE_DEMOS ON CACHE BOOL "" FORCE)
set(LV_CONF_BUILD_DISABLE_THORVG_INTERNAL ON CACHE BOOL "" FORCE)
set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)

include_directories(BEFORE "${CMAKE_BINARY_DIR}/generated")
include_directories(BEFORE "${CMAKE_CURRENT_SOURCE_DIR}")
if(SIM_LV_CONF_DIR)
    include_directories(BEFORE "${SIM_LV_CONF_DIR}")
endif()
if(SIM_EXTRA_INCLUDE_DIRS)
    include_directories(${SIM_EXTRA_INCLUDE_DIRS})
endif()
include_directories(SYSTEM "${SDL2_ROOT}/include")

add_subdirectory("${SIM_LVGL_DIR}" "${CMAKE_BINARY_DIR}/lvgl")

# ---------------------------------------------------------------------------
# User UI sources
# ---------------------------------------------------------------------------
file(GLOB_RECURSE SIM_USER_SOURCES CONFIGURE_DEPENDS "${SIM_USER_DIR}/*.c")
if(NOT SIM_BUILD_SAMPLE)
    list(FILTER SIM_USER_SOURCES EXCLUDE REGEX "/sample/")
endif()
# Never compile generated CMake probe files from a studio build directory that
# happens to live under the selected user source tree.
list(FILTER SIM_USER_SOURCES EXCLUDE REGEX "/\\.lvgl-studio/")
# Asset C files are compiled through SIM_ASSET_SOURCES below; avoid compiling
# them twice when user_dir is the workspace root.
list(FILTER SIM_USER_SOURCES EXCLUDE REGEX "/assets/(images|fonts)/")
if(NOT SIM_USER_SOURCES)
    message(WARNING "No .c files found in SIM_USER_DIR=${SIM_USER_DIR}")
endif()

file(GLOB_RECURSE SIM_USER_INCLUDE_CANDIDATES LIST_DIRECTORIES true "${SIM_USER_DIR}/*")
set(SIM_USER_INCLUDE_DIRS "")
foreach(candidate IN LISTS SIM_USER_INCLUDE_CANDIDATES)
    if(IS_DIRECTORY "${candidate}" AND NOT candidate MATCHES "/\\.lvgl-studio")
        list(APPEND SIM_USER_INCLUDE_DIRS "${candidate}")
    endif()
endforeach()

# ---------------------------------------------------------------------------
# Assets: generated LVGL image/font C files
# ---------------------------------------------------------------------------
file(MAKE_DIRECTORY "${SIM_ASSET_DIR}/images" "${SIM_ASSET_DIR}/fonts")
file(GLOB_RECURSE SIM_ASSET_SOURCES CONFIGURE_DEPENDS
    "${SIM_ASSET_DIR}/images/*.c"
    "${SIM_ASSET_DIR}/fonts/*.c"
)
file(GLOB_RECURSE SIM_ASSET_INCLUDE_CANDIDATES LIST_DIRECTORIES true
    "${SIM_ASSET_DIR}/*"
)
set(SIM_ASSET_INCLUDE_DIRS "${SIM_ASSET_DIR}")
foreach(candidate IN LISTS SIM_ASSET_INCLUDE_CANDIDATES)
    if(IS_DIRECTORY "${candidate}")
        list(APPEND SIM_ASSET_INCLUDE_DIRS "${candidate}")
    endif()
endforeach()
list(REMOVE_DUPLICATES SIM_ASSET_INCLUDE_DIRS)

set(ASSET_DECLARATIONS "")
foreach(asset_source IN LISTS SIM_ASSET_SOURCES)
    file(READ "${asset_source}" asset_text)

    string(REGEX MATCHALL
        "const[ \t\r\n]+lv_image_dsc_t[ \t\r\n]+[A-Za-z_][A-Za-z0-9_]*"
        asset_images "${asset_text}")
    list(APPEND asset_decls ${asset_images})

    string(REGEX MATCHALL
        "(const[ \t\r\n]+)?lv_img_dsc_t[ \t\r\n]+[A-Za-z_][A-Za-z0-9_]*"
        asset_images_v8 "${asset_text}")
    list(APPEND asset_decls ${asset_images_v8})

    string(REGEX MATCHALL
        "(const[ \t\r\n]+)?lv_font_t[ \t\r\n]+[A-Za-z_][A-Za-z0-9_]*"
        asset_fonts "${asset_text}")
    list(APPEND asset_decls ${asset_fonts})
endforeach()

foreach(decl IN LISTS asset_decls)
    string(REGEX REPLACE "^.*[ \t\r\n]" "" asset_name "${decl}")
    if(decl MATCHES "lv_font_t")
        list(APPEND ASSET_DECLARATIONS "LV_FONT_DECLARE(${asset_name})")
    else()
        list(APPEND ASSET_DECLARATIONS "LV_IMAGE_DECLARE(${asset_name})")
    endif()
endforeach()
list(REMOVE_DUPLICATES ASSET_DECLARATIONS)

set(ASSET_REGISTRY_HEADER "${CMAKE_BINARY_DIR}/generated/asset_registry.h")
set(ASSET_REGISTRY_CONTENT
"/* Generated by CMake. Do not edit. */
#ifndef LVGL_STUDIO_ASSET_REGISTRY_H
#define LVGL_STUDIO_ASSET_REGISTRY_H

#include \"lvgl.h\"

#ifdef __cplusplus
extern \"C\" {
#endif

")
foreach(decl IN LISTS ASSET_DECLARATIONS)
    string(APPEND ASSET_REGISTRY_CONTENT "${decl};\n")
endforeach()
string(APPEND ASSET_REGISTRY_CONTENT "
#ifdef __cplusplus
}
#endif

#endif /* LVGL_STUDIO_ASSET_REGISTRY_H */
")
file(WRITE "${ASSET_REGISTRY_HEADER}" "${ASSET_REGISTRY_CONTENT}")

# ---------------------------------------------------------------------------
# Simulator executable
# ---------------------------------------------------------------------------
function(sim_apply_build_flags target)
    if(MSVC)
        target_compile_options(${target} PRIVATE /W3 /utf-8)
    else()
        target_compile_options(${target} PRIVATE
            -Wall -Wextra -Wno-unused-parameter
            -finput-charset=UTF-8 -fexec-charset=UTF-8
        )
    endif()
    if(SIM_EXTRA_DEFINES)
        target_compile_definitions(${target} PRIVATE ${SIM_EXTRA_DEFINES})
    endif()
    target_include_directories(${target} PRIVATE
        "${CMAKE_CURRENT_SOURCE_DIR}"
        "${CMAKE_CURRENT_SOURCE_DIR}/src"
        "${CMAKE_CURRENT_SOURCE_DIR}/src/sim"
        "${CMAKE_CURRENT_SOURCE_DIR}/src/common"
        ${SIM_USER_INCLUDE_DIRS}
        ${SIM_ASSET_INCLUDE_DIRS}
        "${SDL2_ROOT}/include"
    )
    target_compile_definitions(${target} PRIVATE
        SIM_APP_ENTRY=${SIM_APP_ENTRY}
    )
    if(MSVC)
        target_compile_options(${target} PRIVATE /FI"${ASSET_REGISTRY_HEADER}")
    else()
        target_compile_options(${target} PRIVATE -include "${ASSET_REGISTRY_HEADER}")
    endif()
endfunction()

# ---------------------------------------------------------------------------
# SDL simulator target
# ---------------------------------------------------------------------------
set(SIM_CORE_SOURCES
    src/sim/main.c
    src/sim/sim.c
    src/sim/host.c
    src/common/bmp_writer.c
    src/common/sim_knob.c
)
if(SIM_HAL_STUBS)
    list(APPEND SIM_CORE_SOURCES src/sim/port_stubs.c)
endif()

if(STUDIO_COLOR_DEPTH GREATER 8)
    add_executable(lvgl_sim
        ${SIM_CORE_SOURCES}
        ${SIM_USER_SOURCES}
        ${SIM_ASSET_SOURCES}
    )
    sim_apply_build_flags(lvgl_sim)
    target_compile_definitions(lvgl_sim PRIVATE SDL_MAIN_HANDLED)
    target_link_options(lvgl_sim PRIVATE "-L.")
    target_link_libraries(lvgl_sim PRIVATE lvgl SDL2)
    set_target_properties(lvgl_sim PROPERTIES
        OUTPUT_NAME "LVGL_Simulator"
        RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/bin"
    )
else()
    message(STATUS "SDL target skipped: LV_COLOR_DEPTH=${STUDIO_COLOR_DEPTH} is headless-preview only")
endif()

# ---------------------------------------------------------------------------
# Headless preview target used by LVGL Studio
# ---------------------------------------------------------------------------
set(PREVIEW_CORE_SOURCES
    src/preview/preview_main.c
    src/preview/preview_display.c
    src/preview/preview_input.c
    src/preview/sim_api.c
    src/common/bmp_writer.c
    src/common/sim_knob.c
)
if(SIM_HAL_STUBS)
    list(APPEND PREVIEW_CORE_SOURCES src/sim/port_stubs.c)
endif()

add_executable(lvgl_preview
    ${PREVIEW_CORE_SOURCES}
    ${SIM_USER_SOURCES}
    ${SIM_ASSET_SOURCES}
)
sim_apply_build_flags(lvgl_preview)
target_include_directories(lvgl_preview PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}/src/preview"
)
target_compile_definitions(lvgl_preview PRIVATE SIM_PREVIEW=1)
target_link_libraries(lvgl_preview PRIVATE lvgl winmm)
set_target_properties(lvgl_preview PROPERTIES
    OUTPUT_NAME "lvgl_preview"
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/bin"
)

# Optional hook for project-specific sources/includes/defines.
if(EXISTS "${SIM_USER_DIR}/user.cmake")
    include("${SIM_USER_DIR}/user.cmake")
endif()

# Keep the SDL runtime next to the executable so a packaged build is standalone.
if(TARGET lvgl_sim)
    add_custom_command(TARGET lvgl_sim POST_BUILD
        COMMAND ${CMAKE_COMMAND} -E copy_if_different
                "${SDL2_ROOT}/bin/SDL2.dll"
                "$<TARGET_FILE_DIR:lvgl_sim>/SDL2.dll"
        COMMENT "Copying SDL2.dll next to the simulator"
    )
endif()
