# ActionBar Reborn 1.1-2 — 逆向工程与 Dock 显示修复

对象：`复制粘贴_1.1-2_arm64e.deb`（包名 `netskao.actionbarreborns`，作者 Netskao，闭源免费版）。
本仓库做两件事：

1. **完整逆向**：把重度混淆（CFF + MBA + 运行时字符串解密 + arm64e PAC）的 `ActionBarReborn.dylib` 拆到可读状态，还原 7 个 hook、3 个运行时属性、6 个运行时方法和 3 个动作方法的真实语义，控制流边 **309/309 全覆盖**。
2. **修复一个实测缺陷**：首次弹出键盘时，底部三个按钮（撤销/选择/粘贴）有时不跟着出现，必须收起键盘再展开一次才出现。

---

## 1. 包与二进制事实

| 项 | 值 |
|---|---|
| 包名 / 版本 | `netskao.actionbarreborns` / `1.1-2` |
| 依赖 | `firmware (>= 15.0), mobilesubstrate`；`Pre-Depends: rootless-compat (>= 0.9)` |
| 注入目标 | `ActionBarReborn.plist` → `Bundles: com.apple.UIKit`（UIKit 进程，不是 SpringBoard） |
| dylib | fat，arm64 + arm64e，810,448 B；`__text` 238,300 B |
| 偏好设置 | **无**（无偏好 plist、无 CFPreferences 引用）→ 行为固定不可配 |
| 混淆 | 控制流平坦化（`mov x17,#imm; braa x0,x17`）+ MBA 不透明谓词 + 运行时字符串解密 + PAC |

包内 `pkgmirror` 那份 dylib 是同一二进制的镜像副本（`__text` 哈希一致），不是第二个版本。

## 2. 逆向结论（摘要）

7 个 `MSHookMessageEx`：

| 目标 | 方法 | 作用（实测） |
|---|---|---|
| `NSUndoManager` | `-beginUndoGrouping` | 记下 `self`，供撤销用 |
| `UIKeyboard` | `-setOrientation:` | 先 `%orig`，记录朝向位 |
| `UIKeyboardDockView` | `-initWithFrame:` | 解密常量 + `%orig` + retain/释放，**不建视图** |
| `UIKeyboardDockView` | `-setRightDockItem:` | **造按钮的真身**：`objc_getClass("UIKeyboardDockItem")` → `initWithImageName:identifier:` → `[item button]` → `setTag:` → `%orig` |
| `UIKeyboardDockView` | `-_configureDockItem:` | 每次系统配置 dock item 时重贴配色（`colorWithWhite:alpha:` 打底、`whiteColor` 文字） |
| `UIKeyboardDockView` | `-_dockItemButtonWasTapped:withEvent:` | 按 tag 分发点击，末尾 `%orig` |
| `UIKeyboardDockView` | `-dealloc` | 清三个关联对象、移除按钮 |

三个动作方法共用骨架：`UIImpactFeedbackGenerator`（`prepare`→`impactOccurred`）→ `animateWithDuration:animations:completion:` → 用**中文字典**（`__objc_dictobj @0x50358`：撤销/选择/粘贴/复制/重做/剪切 ↔ Undo/Select/Paste/Copy/Redo/Cut）按系统语言刷新按钮文案。`threePressed:` 走 `generalPasteboard → [pb image] → [inputDelegate paste:]`。

细节见 [`docs/ActionBarReborn_1.1-2_逆向盘点.md`](docs/ActionBarReborn_1.1-2_逆向盘点.md)，重建源码骨架见 [`docs/recon/ActionBarReborn.recon.xm`](docs/recon/ActionBarReborn.recon.xm)。

## 3. 缺陷根因（本次修复的目标）

插件把按钮装进键盘 dock 的**唯一入口**是 `-setRightDockItem:`。

- 系统只在「右侧 dock item 发生变化」时调用它；
- `UIKeyboard` 会缓存 / 复用 `UIKeyboardDockView`，某些弹出路径下这一轮**不会再调用** `setRightDockItem:`；
- 于是这一轮键盘上就没有按钮；收起再展开时恰好触发了一次 `setRightDockItem:`，按钮才“跟着出现”。

这与“随机不显示、收起再展开就正常”的现象完全对应（不是绘制问题，是**装载时机**问题）。

## 4. 修复做法

新增一个独立小 dylib `ABRDockFix.dylib`（原插件二进制一字未改），它只做一件事：**回放**。

- hook `UIKeyboardDockView -didMoveToWindow`：dock view 每次真正上屏时，在 60 ms / 300 ms 两个时间点各调一次
  `[dock setRightDockItem:dock.rightDockItem]`；
- 插件自己的 hook 会忽略这个入参、重新造一个自己的 `UIKeyboardDockItem` 再交给 `%orig`，所以对系统而言是「把右侧 item 换成它该有的那个」，**不会叠出多余按钮**；
- 每个 dock 实例每轮只回放一次（关联对象打标），`-didMoveToSuperview` 变 nil 时清标记，下次上屏可以再补；
- 兜底 hook `-_configureDockItem:`：万一某些路径不产生 `didMoveToWindow`（复用进已有 window），也补一次；
- 日志：`/var/tmp/abrdockfix.log`（沙盒内不可写则退到 tmp 目录），每次上屏会留一行 `replay ok / skip` 便于确认。

## 5. 构建

```bash
# 需要 Theos + iOS SDK + ldid + dpkg
make -C fix stage FINALPACKAGE=1
```

CI 见 `.github/workflows/build-fix-deb.yml`：macOS runner 上编译 `ABRDockFix.dylib`，
再与未改动的原 dylib 合并成 `ActionBarReborn_1.1-2_fix1_arm64e.deb`，并挂到 Release 上。

合并后的包仍用原包名 `netskao.actionbarreborns`，版本写作 `1.1-2+fix1`（Debian 本地版本号后缀，便于覆盖升级；上游版本号保持 1.1-2 不变）。

## 6. 已知限制

- 修复层依赖「回放 `setRightDockItem:`」这一条路径；若某机型/iOS 版本上 dock 完全不走该系统方法，回放也无从下手 —— 此时需要改成直接自建 dock item 并塞进 dock view（本仓库的仿真数据支持这么做，但缺少真机验证）。
- `setRightDockItem:` 里 `initWithImageName:identifier:` 的图标名 / identifier 明文是栈上运行时解密，静态段里没有；仿真中未取到（参数指针首字节 `0x1c`）。
- tag ↔ 动作的精确对应、点击命中后的分发实现（IMP 表 / `performSelector`）未通过仿真确证，标为 `[未定]`。
- 全部结论来自静态逆向 + Unicorn 仿真，**没有真机日志**；本修复需上机验收。

---

## 3. fix2：Dopamine-Roothide / ElleKit 适配 + 键盘 dock 彻底修复

- 详细盘点与适配说明：[`docs/源码盘点与DopamineRoothide适配.md`](docs/源码盘点与DopamineRoothide适配.md)
- 成品：`ActionBarReborn_1.1-2_fix2_arm64e.deb`（174 KB，`iphoneos-arm64e`，`Depends: firmware (>= 15.0), ellekit (>= 1.2)`）

| 改了什么 | 为什么 |
|---|---|
| 原版 dylib 的 `@loader_path/.jbroot/...` rpath 就地改写为 `@loader_path/../../../Library/Frameworks`、`../../../usr/lib` | roothide 上不一定有 `.jbroot` 软链，原来会"装了但一行日志都没有" |
| `CydiaSubstrate` 依赖 `LC_LOAD_DYLIB` → `LC_LOAD_WEAK_DYLIB` | 缺软链时不再整包加载失败拖垮 UIKit 宿主 |
| 去掉 `Pre-Depends: rootless-compat`，依赖改 `ellekit (>= 1.2)` | roothide/dpkg 下原依赖会拦安装 |
| 新增 ABRDockFix 2.0（判据=插件真执行 + 按钮真在视图树；允许 `setRightDockItem:nil`；50ms×6 重试；无 block、无静态 ObjC 类） | 修「键盘弹出时按钮随机不出现」，并避免 clang11 arm64e 的 block/isa 崩溃面 |

安装后排查：`tail -f /var/tmp/abrdockfix.log`。
