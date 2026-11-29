# 第三方代码和许可

这是软件整理与维护仓库，不给所有内容统一换许可证。各子项目保留原 LICENSE/COPYING/NOTICE 与作者声明。

- `phone/ws_carto/src/cartographer*`：Cartographer 及 ROS 集成，遵循各目录 Apache-2.0 声明。
- `phone/vslam/src/ORB_SLAM3-clang`：ORB-SLAM3 及本机改动，遵循其 GPLv3 与第三方子目录许可。
- `phone/vslam/src/Pangolin`：保留 Pangolin 自身许可。
- `tools/rviz-remote`：历史附带的电脑客户端/动态库，来源和 LGPL 文本在目录内。
- `phone/system/usr/local/src/mi6-imu/registry`：保留原 LICENSE。
- `lidar/delta2c`：独立实现的串口诊断与点云工具，保留未指定许可证的状态；PySide6/Qt 与 matplotlib 仅声明为依赖，不捆绑二进制。协议参考来源见组件 `docs/SOURCES.md`。
- 其他自写或未声明许可证的代码保留原状态；这次没有擅自将其重新授权为 MIT。

精确上游版本和本地修改优先看源码内的原始 provenance、SOURCE_MAP 与 R7 平台引用。
配套 ELF 二进制以从本机导出的版本为准，不代表通用发行版兼容性；对应源码保留在上述目录或 R7 仓库。
