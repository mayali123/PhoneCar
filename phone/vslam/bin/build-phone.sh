#!/bin/bash
set -euo pipefail
exec > "$HOME/vslam/logs/orb-build.log" 2>&1
export CMAKE_PREFIX_PATH="$HOME/vslam/local"
cd "$HOME/vslam/src/ORB_SLAM3"
cmake -S Thirdparty/DBoW2 -B Thirdparty/DBoW2/build -DCMAKE_BUILD_TYPE=Release
cmake --build Thirdparty/DBoW2/build -j2
if [ ! -f Vocabulary/ORBvoc.txt ]; then tar -xzf Vocabulary/ORBvoc.txt.tar.gz -C Vocabulary; fi
# Pangolin compiles independently; wait for its verified install.
for ((i=0;i<600;i++)); do
 [ -f "$HOME/vslam/local/lib/cmake/Pangolin/PangolinConfig.cmake" ] && break
 sleep 2
done
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$HOME/vslam/local" -DMI6_RUNTIME_OUTPUT_DIRECTORY="$HOME/vslam/bin"
cmake --build build --target mi6_mono -j2
printf '\nMI6_ORB_BUILD_OK\n'
