# 源码盘点 & Dopamine-Roothide / ElleKit 适配（fix2）

对象：`netskao.actionbarreborns` 1.1-2（ActionBar Reborn，闭源）＋ 本仓库的 **ABRDockFix** 修复层。
目标：在 **Dopamine-Roothide（RootHide）+ ElleKit 1.2-3** 上「能装、能加载、7 个 hook 全生效」，并彻底解决「键盘弹出时底部按钮随机不跟着出现」。

---

## 1. 全部源码 / 资产清单

| 路径 | 规模 | 性质 | 说明 |
|---|---|---|---|
| `base/ActionBarReborn.dylib` | 810,448 B（fat：arm64 + arm64e） | **闭源二进制**（无源码可还原成工程） | 原版插件本体，7 个 hook 都在这里 |
| `base/ActionBarReborn.plist` | 302 B | 配置 | `Filter.Bundles = com.apple.UIKit`（注入 UIKit，不是 SpringBoard） |
| `base/control.orig` | 593 B | 配置 | 原包 control（`Pre-Depends: rootless-compat`，rootless 布局） |
| `decomp/ActionBarReborn_arm64e.deflattened.ghidra.c` | 18,870 行 | 反编译产物 | 去平坦化后的伪代码，7 章逐函数表见 `docs/ActionBarReborn_1.1-2_逆向盘点.md` |
| `docs/recon/ActionBarReborn.recon.xm` | 277 行 | 重建源码骨架 | 按逆向语义重写的 Logos 骨架（**参考用**，不做成品发布） |
| `docs/ActionBarReborn_1.1-2_逆向盘点.md` | — | 文档 | 混淆分析、309/309 控制流覆盖、槽位真值、13 条已知坑 |
| `docs/CHANGELOG.md` | — | 文档 | 版本迭代记录 |
| `fix/Tweak.xm` | 227 行 | **本仓库源码** | ABRDockFix 2.0：dock 按钮补挂层 |
| `fix/ABRDockFix.plist` | 87 B | 配置 | 同上注入 UIKit |
| `fix/Makefile` | — | 构建 | theos：`iphone:clang:16.5:15.0`，`ARCHS = arm64 arm64e`，补相对 rpath |
| `tools/*.py`（emu3/4/5、run5/6/7、analyze、cfgsolve、patch_file、trace_imp、slotmap.json） | 112 KB | 逆向工具 | Unicorn 对象级仿真 + 控制流求解，复现 309/309 边覆盖 |
| `tools/weaken_and_rpath.sh`、`tools/weaken_substrate.py`、`tools/fix_rpath_inplace.py`、`tools/retarget_substrate.py` | 新增 | **适配工具** | Mach-O 依赖弱化 / rpath 就地改写（见第 3 节） |
| `meta/`（coverage.md、run*.json、traces_summary.md、slotmap.json） | 1.8 MB | 逆向证据 | 仿真覆盖与静态/桩 selector 清单 |

结论：**原插件本体没有源码**（重度混淆的闭源 dylib，逆向已完成但只用于理解语义）；本仓库真正"源码"是 `fix/`（修复层）与 `tools/`（逆向 + 适配）。

---

## 2. 七个功能模块 × 适配状态

所有模块都在 `ActionBarReborn.dylib` 内，能否工作只取决于 **dylib 是否被 ElleKit 成功加载 + `MSHookMessageEx` 是否解析到**。

| # | Hook 目标 | 功能 | roothide/ElleKit 风险 | 本次处置 |
|---|---|---|---|---|
| 1 | `NSUndoManager -beginUndoGrouping` | 记录当前 undo manager，供"撤销"用 | 无（纯 ObjC） | 随 dylib 加载即生效 |
| 2 | `UIKeyboard -setOrientation:` | 记录键盘朝向 | 无 | 同上 |
| 3 | `UIKeyboardDockView -initWithFrame:` | 解密常量、retain 资源 | 无 | 同上 |
| 4 | `UIKeyboardDockView -setRightDockItem:` | **造按钮（唯一入口）** | 无 | 由 fix 层补调用（见第 4 节） |
| 5 | `UIKeyboardDockView -_configureDockItem:` | 重贴配色 | 无 | 同上 |
| 6 | `UIKeyboardDockView -_dockItemButtonWasTapped:withEvent:` | 点击分发 | 无 | 同上 |
| 7 | `UIKeyboardDockView -dealloc` | 清理关联对象 | 无 | 同上 |

真正会「让所有模块一起失灵」的三个适配点，全部已处理：

| 问题 | 原包表现 | 处置 |
|---|---|---|
| **`@rpath/CydiaSubstrate` 解析不到** | dylib 加载失败 → 7 个 hook 一个都不装，界面照旧、日志空白 | 原 `rpath = @loader_path/.jbroot/...`（依赖 rootless-compat 造 `.jbroot` 软链）就地改写为 `@loader_path/../../../Library/Frameworks`、`@loader_path/../../../usr/lib`；从 `DynamicLibraries` 上三级即 jbroot，rootless 与 roothide 都成立 |
| **强依赖 substrate** | ElleKit 未提供软链时整个 dylib 判为加载失败，拖累宿主 | 把该依赖从 `LC_LOAD_DYLIB` 改为 `LC_LOAD_WEAK_DYLIB`（cmd `0xc` → `0x80000018`），解析不到也不阻塞加载 |
| **`Pre-Depends: rootless-compat`** | roothide 装包被 dpkg 拦 | 去掉；`Depends` 改为 `firmware (>= 15.0), ellekit (>= 1.2)` |

架构与签名：`Architecture: iphoneos-arm64e`，布局按 roothide（`Library/MobileSubstrate/DynamicLibraries` 不带 `/var/jb` 前缀），两条 `.roothidepatch` 软链保留，dylib 用 `ldid2 -S` adhoc 签名。

---

## 3. Mach-O 适配脚本（可复用）

```sh
# 1) 就地改写 rpath（不新增 load command，链式修复格式也安全）
python3 tools/fix_rpath_inplace.py <thin.dylib>
# 2) 依赖弱化
python3 tools/weaken_substrate.py <thin.dylib>
# 3) 依赖路径改成 @rpath（本仓库自己的 tweak 用）
python3 tools/retarget_substrate.py <thin.dylib>
```

三个脚本都只改现有 load command / 字符串，**不改变 load command 数量**——`llvm-install-name-tool -add_rpath` 在含 `LC_DYLD_CHAINED_FIXUPS` 的新格式上会直接报 `unsupported load command (cmd=0x80000034)`，这条路线走不通。

fat 二进制先用 `llvm-lipo -thin` 拆、逐片处理、再 `llvm-lipo -create` 合回。

---

## 3.5 fix2 → fix3 回归修复（必读）

fix2 在真机 Spotlight（iOS 16.1.2, iPhone 14 Pro）加载即崩：`EXC_BAD_ACCESS (SIGBUS)`，栈 `ABRDockFixInit → ABRLog → objc_storeStrong`，异常地址 `0xdac11950`。两条根因：

1. **构造函数里用了 Foundation**：libinjector 先 `dlopen` 本 dylib，Loaded images 里 Foundation 排在后面，它的 initializer 还没跑完，第一条 ObjC 消息就可能踩空。
2. **arm64e ABI 版本不对**：theos 自带 clang11 产出的 arm64e `cpusubtype = 0x2`（ABI v0），而 iOS 16 需要 `0x80000002`（ABI v1，原版 dylib 就是 v1）。ABI 不匹配时 objc/ptrauth 调用会跳到错误地址。

处置：**构造函数整段删除**（日志路径选择改纯 C `access()`，第一次 hook 调用时才初始化）；**`ARCHS = arm64`**，不再出 arm64e slice（arm64 在 arm64e 进程里可用，dyld 挑兼容 slice，这是 theos clang11 环境下最稳的落地方式）。

## 4. 键盘按钮"随机不出现"的根因与 2.0 判据

**根因链**（逆向 + 实测现象对齐）：

1. 插件只在 `-setRightDockItem:` 内部造 item 并 `%orig`，这是按钮上屏的**唯一入口**；
2. 键盘 framework 会缓存/复用 `UIKeyboardDockView`，某些弹出路径**不再调用** `setRightDockItem:`；
3. 于是这一轮 dock 上没有右侧 item → 没按钮；收起再展开会触发一次配置 → 按钮才出现。
   → 现象与"随机不显示、收起重开就好"完全一致。

**1.0.1 为什么还会偶发**：它按"本轮是否已回放"打标，且回放要求 `rightDockItem` 非空（拿不到就跳过）；回放时机只有 60/300ms 两个点，早于 dock 上屏或晚于布局就再也补不上。

**2.0 的判据改成"结果驱动"**：

| 环节 | 做法 |
|---|---|
| 触发 | `didMoveToWindow` / `didMoveToSuperview` / `layoutSubviews` / `_configureDockItem:` 四处，全部只在 `window != nil` 时动作 |
| 完成判据 | 自己 hook `setRightDockItem:` 记录"插件确实执行过"，且 `rightDockItem → button → superview/window` 确实在视图树上，两者同时成立才收工 |
| 回放 | 允许入参为 `nil`（插件忽略入参、自建 item），彻底去掉"拿不到 item 就跳过"的死路 |
| 重试 | NSTimer 50ms × 最多 6 次，直到判据成立或到顶；收起键盘（`window == nil`）立即清状态，下次重新补 |
| 崩溃面 | 不用 block（clang11 arm64e 栈上 block isa 不做 pacda，iOS16 FPAC 会崩）；不用静态 ObjC 类，`ABRDockTimer` 用 `objc_allocateClassPair` 在运行期建，元数据由 runtime 生成 |
| 可观测 | `/var/tmp/abrdockfix.log`（→ 容器 tmp → /tmp → App 目录），每条都带 dock 指针与 tick 次数 |

---

## 5. 构建与打包（本地 Linux，无需 Mac）

```sh
export THEOS=~/theos
cd fix && make clean && make            # 产出 fix/.theos/obj/debug/ABRDockFix.dylib（fat）
cd ..
# 适配两个 dylib
TC=~/theos/toolchain/linux/iphone/bin
for a in $($TC/llvm-lipo -archs base/ActionBarReborn.dylib); do
  $TC/llvm-lipo -thin $a base/ActionBarReborn.dylib -output /tmp/b_$a
  python3 tools/fix_rpath_inplace.py /tmp/b_$a
  python3 tools/weaken_substrate.py /tmp/b_$a
done
$TC/llvm-lipo -create /tmp/b_arm64 /tmp/b_arm64e -output build/ActionBarReborn.dylib
# 修复层：改依赖路径 + 弱化
for a in $($TC/llvm-lipo -archs fix/.theos/obj/debug/ABRDockFix.dylib); do
  $TC/llvm-lipo -thin $a fix/.theos/obj/debug/ABRDockFix.dylib -output /tmp/a_$a
  python3 tools/retarget_substrate.py /tmp/a_$a
done
$TC/llvm-lipo -create /tmp/a_arm64 /tmp/a_arm64e -output build/ABRDockFix.dylib
$TC/ldid2 -S build/ActionBarReborn.dylib && $TC/ldid2 -S build/ABRDockFix.dylib
# 组包（roothide 布局，不带 /var/jb 前缀）
dpkg-deb -Zxz --root-owner-group -b pkg ActionBarReborn_1.1-2_fix2_arm64e.deb
```

---

## 6. 交付前核验清单（已全部通过）

| 检查 | 命令 | 结果 |
|---|---|---|
| 是否真用 substrate hook（而不是 Orion） | `llvm-nm -u ABRDockFix.dylib \| grep MSHook` | `_MSHookMessageEx` |
| substrate 依赖是否弱化 | `otool -L \| grep -i substrate` | `@rpath/...`, `weak` |
| rpath 是否可解析 | `otool -l \| grep 'path @loader'` | 两个 `@loader_path/../../../…` |
| 有没有会被 FPAC 打死的静态类 | 反编译符号表查 `_OBJC_CLASS_$_ABR*` | 无（运行期建类） |
| 包布局/架构/依赖 | `dpkg-deb -I / -c` | `iphoneos-arm64e`、`Depends: ellekit (>= 1.2)`、4 个文件 + 2 软链 |
| deb 体积 | `ls -l` | 174,232 B |

---

## 7. 安装与验证（真机）

1. Sileo 里加源 `deb https://good4790.github.io/ ./`（源名"飘散的烟"），装 **ActionBar Reborn (Dock Fix) 1.1-2+fix2**；
   手工装也可：`dpkg -i ActionBarReborn_1.1-2_fix2_arm64e.deb`。
2. 装完 `sbreload`（或重启用户空间）。
3. 多轮开关键盘（锁屏上滑、搜索框、微信/备忘录输入框、横竖屏切换、表情键盘来回切），观察底部三个按钮是否每次都跟着出来。
4. 排查日志：`tail -f /var/tmp/abrdockfix.log`
   - 正常：`didMoveToWindow 上屏` → `replay(tick#N)`（N 通常 1~2）→ `tick 完成：插件已执行且按钮在树上`
   - 若出现 `tick 到顶：仍未见按钮`：说明 `setRightDockItem:` 被调了但插件没在里面造按钮，需要重新对着二进制查（把日志发我）。
5. 若日志文件为空：确认 ElleKit 已加载（`ls /var/jb/usr/lib/libsubstrate.dylib` 或 `/usr/lib/libsubstrate.dylib`），以及 `ABRDockFix.plist` 与 dylib 同目录。
