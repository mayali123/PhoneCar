# Git 管理

本目录已建立本地 Git 仓库。只提交程序、配置、测试和文档；不要对整个手机主目录执行 git add。
`offline-assets/` 词袋及 `runtime/*.tar.gz` 由交接归档提供，并用清单校验，不进入普通 Git 历史。

```bash
git status
git switch -c fix/功能名
# 修改、执行相应检查；部署前先备份手机上的目标文件
git diff
git add 具体文件
git commit -m '说明改了什么'
```

`SOURCE_MAP.json` 是本次导出基线。修改源文件后它不再证明新文件与旧手机相同；应重新导出/验证并更新基线。
`SHA256SUMS` 同理是本次交接快照校验，代码改动后应重新生成。
内核修复到 R7 仓库完成，PhoneCar 中记录对应提交与 ABI；不要在这里建立另一套内核分支。

本次没有配置远程或推送到 GitHub。需要上传时先复查 git status、git diff --cached 及数据排除规则。
完整交接包中的 `PhoneCar.bundle` 保留本次 Git 历史，可以在另一台电脑运行：

```bash
git clone PhoneCar.bundle PhoneCar
```

然后将交接包里的 offline-assets/、runtime/ 内容复制到克隆目录对应位置。
