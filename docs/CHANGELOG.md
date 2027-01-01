# CHANGELOG

## v1.1-2+fix1（2027-01-01）
- 新增 `ABRDockFix.dylib`：hook `UIKeyboardDockView -didMoveToWindow` / `-_configureDockItem:`，在 dock 每次上屏时回放 `-setRightDockItem:`（60ms / 300ms 两个时间点），修复「弹出键盘时按钮随机不跟随出现，需收起再展开」。
- 原插件 `ActionBarReborn.dylib` 未做任何修改。
- 日志 `/var/tmp/abrdockfix.log`。

## 逆向基线（2027-01-01）
- 第二轮对象级仿真：309/309 条间接分支边 100% 执行覆盖；16 个函数调用序列、参数来源、文案字典全部还原。
- 更正第一轮三处误判：`__objc_selrefs` 是全局池（不能归因到单个函数）、bind ordinal ≠ LIEF 导入顺序、按钮来自 `UIKeyboardDockItem` 而非自绘 `UIButton`。

## 1.1-2+fix2 (2027-01-02)
- 适配 Dopamine-Roothide + ElleKit 1.2-3：rpath 就地改写（去掉对 `.jbroot` 软链的依赖）、substrate 依赖弱化、依赖改 `ellekit (>= 1.2)`、按 roothide 布局重打包。
- ABRDockFix 2.0：完成判据改为「插件真执行 + 按钮真在视图树」，允许 `setRightDockItem:nil`，50ms×6 重试 + layoutSubviews 兜底；移除 block 与静态 ObjC 类（arm64e FPAC 安全）。
- 新增 `tools/weaken_substrate.py`、`tools/fix_rpath_inplace.py`、`tools/retarget_substrate.py`；CI 改为本地式可复现构建（theos → 适配 → dpkg-deb）。

## 1.1-2+fix3 (2027-01-02)
- 修 fix2 的致命回归：`ABRDockFix.dylib` 在 Spotlight 等进程加载即崩（`Spotlight@2027-01-02 06:16`，EXC_BAD_ACCESS/SIGBUS，栈 `ABRDockFixInit → ABRLog → objc_storeStrong`）。
  根因两条：①构造函数里调 Foundation（libinjector dlopen 时 Foundation/UIKitCore 的 initializer 可能还没跑完）；②theos 自带 clang11 只能出 **arm64e ABI v0**（cpusubtype 0x2），iOS16 要 ABI v1（0x80000002）。
- 处置：删除所有构造函数代码（日志路径改纯 C 的 `access()` 探测，首次 hook 调用时才初始化）；`ARCHS = arm64`（arm64 slice 在 arm64e 进程同样可用，dyld 会挑兼容 slice）。
- 产物 169,436 B，`ABRDockFix.dylib` 75,392 B（arm64）。
