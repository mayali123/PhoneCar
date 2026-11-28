#!/bin/bash
set -euo pipefail
exec > "$HOME/vslam/logs/orb-clang-build.log" 2>&1
src="$HOME/vslam/src/ORB_SLAM3-clang"
export CMAKE_PREFIX_PATH="$HOME/vslam/local"
cmake -S "$src/Thirdparty/DBoW2" -B "$src/Thirdparty/DBoW2/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang-14 -DCMAKE_CXX_COMPILER=clang++-14
cmake --build "$src/Thirdparty/DBoW2/build" -j2
if [ ! -f "$src/Vocabulary/ORBvoc.txt" ]; then tar -xzf "$src/Vocabulary/ORBvoc.txt.tar.gz" -C "$src/Vocabulary"; fi
cmake -S "$src" -B "$src/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang-14 -DCMAKE_CXX_COMPILER=clang++-14 -DCMAKE_PREFIX_PATH="$HOME/vslam/local" -DMI6_RUNTIME_OUTPUT_DIRECTORY="$HOME/vslam/clang-bin"
cmake --build "$src/build" --target mi6_mono -j2
printf '\nMI6_ORB_CLANG_BUILD_OK\n'
