cmake_minimum_required(VERSION 3.25)
project(kestrel_fsw LANGUAGES CXX)

option(FSW_SANITIZE "Build with AddressSanitizer and UndefinedBehaviorSanitizer" OFF)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON) # read by clang-tidy and editors

add_compile_options(
    -fno-exceptions
    -fno-rtti
    -Wall
    -Wextra
    -Wpedantic
    -Werror
    -Wconversion
    -Wshadow
    -ffp-contract=off # never fuse a*b+c, so every CPU rounds floats the same way
)

# Bounds-check std::array, std::span and std::optional in every build, as Rust does
add_compile_definitions(_GLIBCXX_ASSERTIONS)

if(FSW_SANITIZE)
    # Without no-sanitize-recover, UBSan only prints a warning and the tests still pass
    add_compile_options(
        -fsanitize=address,undefined -fno-omit-frame-pointer -fno-sanitize-recover=all
    )
    add_link_options(-fsanitize=address,undefined)
endif()

add_executable(kestrel-fsw src/main.cpp)

enable_testing()

# One small program per test file: ctest runs each and expects exit code 0
foreach(name IN ITEMS test_packets)
    add_executable(${name} tests/${name}.cpp)
    target_include_directories(${name} PRIVATE src)
    add_test(NAME ${name} COMMAND ${name})
endforeach()
