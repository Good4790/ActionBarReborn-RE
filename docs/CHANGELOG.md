# CHANGELOG

## v1.1-2+fix1（2027-01-01）
- 新增 `ABRDockFix.dylib`：hook `UIKeyboardDockView -didMoveToWindow` / `-_configureDockItem:`，在 dock 每次上屏时回放 `-setRightDockItem:`（60ms / 300ms 两个时间点），修复「弹出键盘时按钮随机不跟随出现，需收起再展开」。
- 原插件 `ActionBarReborn.dylib` 未做任何修改。
- 日志 `/var/tmp/abrdockfix.log`。

## 逆向基线（2027-01-01）
- 第二轮对象级仿真：309/309 条间接分支边 100% 执行覆盖；16 个函数调用序列、参数来源、文案字典全部还原。
- 更正第一轮三处误判：`__objc_selrefs` 是全局池（不能归因到单个函数）、bind ordinal ≠ LIEF 导入顺序、按钮来自 `UIKeyboardDockItem` 而非自绘 `UIButton`。
