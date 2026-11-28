# 原手机运行文件

两个 `.tar.gz` 是本次实机选中的 ARM64 运行文件，随交接包提供，但不进入 Git 历史。
`phone-runtime-arm64.tar.gz` 含已编译 ORB-SLAM3 / Pangolin、RViz 插件及 readback 库；
`platform-userspace-arm64.tar.gz` 含相机采集、IMU 注册辅助程序。
它们不是手机整机备份，不能恢复系统分区。仅用于与本次手机 Ubuntu 22.04/ROS Humble 匹配环境的排查与恢复。
恢复应先查看 `tar -tvf`，按 `docs/BUILD_AND_DEPLOY.md` 映射到用户目录；不要直接解压到根目录。
优先从配套源码重新编译。哈希见 `SOURCE_MAP.json` / `SHA256SUMS`。
