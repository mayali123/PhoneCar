# 离线资源

`ORBvoc.txt.tar.gz` 是从手机当前 ORB-SLAM3-clang 导出的原始词袋压缩包，约 42.5 MB。
它随交接压缩包提供，不进入普通 Git 历史；哈希见 `SOURCE_MAP.json` 和 `SHA256SUMS`。
单独克隆 Git 后需要同时复制这个文件，或从对应 ORB-SLAM3 上游取得并核对相同哈希。
构建前将它复制到 `~/vslam/src/ORB_SLAM3-clang/Vocabulary/`；构建脚本解压得到约 145 MB 的 `ORBvoc.txt`。
