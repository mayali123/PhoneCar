小米 6 远程 RViz 二维地图鼠标兼容

只改变视图控制器，不改变 ROS 传感器、TF、里程计或建图参数。
左键按住，在视图中心周围画圆弧：顺时针拖动，地图顺时针旋转。
中键或 Shift + 左键：标准平移。滚轮：标准缩放。右键：拖动缩放。
距视图中心 24 像素以内不计算转角，避免中心处角度突跳。

remote-display.py 在临时 session.rviz 中选择此插件；不覆盖原 remote.rviz。
在 RViz 的视图属性中取消 Screen Space Rotation 可恢复原来按水平位移旋转。
安装/更新：电脑执行 ./phonecar.sh setup-rviz 手机IP。
依赖手机的 ROS Humble、RViz 开发文件、C++、cmake、colcon。
构建目录：~/mi6_rviz_controls，原有工作空间不变。
