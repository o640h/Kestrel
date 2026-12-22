cmake_minimum_required(VERSION 3.28)
project(kestrel_fsw VERSION 0.1.0 LANGUAGES CXX)

# Use C++23 strictly (no GNU/Clang compiler extensions)
set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# Export compile_commands.json so Zed's clangd knows every include path & flag
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

# Strict warnings attached via an INTERFACE target
add_library(kestrel_options INTERFACE)
target_compile_options(kestrel_options INTERFACE
    -Wall
    -Wextra
    -Wpedantic
    -Wconversion
    -Wshadow
    -Werror
)

option(KESTREL_SANITIZERS "Enable AddressSanitizer and
UndefinedBehaviourSanitizer" OFF)

if(KESTREL_SANITIZERS)
  target_compile_options(kestrel_options INTERFACE
      -fsanitize=address,undefined
      -fno-omit-frame-pointer
  )
  target_link_options(kestrel_options INTERFACE
      -fsanitize=address,undefined
  )
endif()

option(KESTREL_BUILD_TESTS "Build C++ unit tests with Catch2" ON)

if(KESTREL_BUILD_TESTS)
    include(CTest)
    include(FetchContent)
    FetchContent_Declare(
        Catch2
        GIT_REPOSITORY https://github.com/catchorg/Catch2.git
        GIT_TAG v3.8.1
        GIT_SHALLOW TRUE
        SYSTEM
    )
    FetchContent_MakeAvailable(Catch2)

    add_executable(fsw_tests
        fsw/tests/test_packets.cpp
    )
    target_include_directories(fsw_tests PRIVATE fsw/include)
    target_link_libraries(fsw_tests PRIVATE kestrel_options
    Catch2::Catch2WithMain)

    add_test(NAME fsw_tests COMMAND fsw_tests)
endif()

# Flight software executable
add_executable(kestrel_fsw fsw/src/main.cpp)
target_include_directories(kestrel_fsw PRIVATE fsw/include)
target_link_libraries(kestrel_fsw PRIVATE kestrel_options)
