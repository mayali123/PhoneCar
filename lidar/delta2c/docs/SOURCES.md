# 协议参考与实现来源

本项目从既有 DELTA 2C PRO 交接材料整理，Python 采集、解析、实时接收和 Qt 绘图逻辑为本轮独立实现，没有把参考仓库的 GUI、驱动或电机控制代码复制进来。参考链接来源于 2026-11-27 的交接索引，本次整理未重新核对上游最新提交。

- [DELTA 2C 专用逆向项目](https://github.com/hapynfdj/delta2c-lidar)
- [社区协议记录](https://github.com/hapynfdj/delta2c-lidar/blob/master/PROTOCOL.md)
- [同型号讨论与公开速度帧](https://github.com/makerspet/support/discussions/95)
- [Arduino/C++ LDS 驱动](https://github.com/kaiaai/LDS)
- [0x11 支持讨论](https://github.com/kaiaai/LDS/issues/16)
- [lds2d](https://github.com/kaiaai/lds2d)

这些资料帮助确定长度、累加校验、版本与字段候选解释，不构成原厂规格。测试中的公开速度帧已注明来源；其余生成包为合成测试数据。

PySide6/Qt 与 matplotlib 仅在 requirements 中声明，依赖的许可证与版权归各自项目；此源码包不打包它们的二进制。项目本身尚未替用户选择开源许可证。
