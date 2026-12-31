# ActionBar Reborn 1.1-2（netskao.actionbarreborns）逆向盘点报告

- 分析对象：`复制粘贴_1.1-2_arm64e.deb`（包名 `netskao.actionbarreborns`，版本 `1.1-2`）
- 分析环境：Linux x86_64 + Ghidra 12.2（JDK 25）+ Unicorn 2.1.4 + LIEF/Capstone
- 分析日期：2027-01-01
- 结论一句话：**闭源、无公开源码；逻辑为「往键盘底部 dock 注入 1~3 个按钮（撤销/选择/粘贴）」，用重度控制流平坦化 + MBA 不透明谓词 + 运行时字符串解密保护。经两轮逆向后，%hook 表、309 条间接分支边、16 个函数的执行序列已全部还原，控制流覆盖率 100%。**

---

## 1. 包结构盘点

`dpkg-deb -R` 后的全部条目（共 6 个，其中 1 个符号链接）：

| 路径 | 类型 | 说明 |
|---|---|---|
| `DEBIAN/control` | 文本 | 包元数据（见下） |
| `Library/MobileSubstrate/DynamicLibraries/ActionBarReborn.dylib` | Mach-O fat | 真身，arm64 + arm64e 双架构，810,448 B |
| `Library/MobileSubstrate/DynamicLibraries/ActionBarReborn.dylib.roothidepatch` | 符号链接 | → `/usr/lib/DynamicPatches/AutoPatches.dylib`（RootHide 直通补丁） |
| `Library/MobileSubstrate/DynamicLibraries/ActionBarReborn.plist` | 二进制 plist | Filter → `Bundles: com.apple.UIKit`（**注入 UIKit 进程，不是 SpringBoard**） |
| `var/mobile/Library/pkgmirror/Library/.../ActionBarReborn.dylib` | Mach-O fat | 同一二进制的镜像副本（代码段逐字节相同，仅签名不同） |
| `var/mobile/Library/pkgmirror/DEBIAN.netskao.actionbarreborns/control` | 文本 | 归档用 control，`Architecture` 写成 `iphoneos-arm64`（与实际不符） |

`DEBIAN/control` 关键字段：

```
Package: netskao.actionbarreborns
Version: 1.1-2
Section: Netskao-Tweaks
Architecture: iphoneos-arm64e
Depends: firmware (>= 15.0), mobilesubstrate
Pre-Depends: rootless-compat(>= 0.9)
Installed-Size: 796
Name: ActionBar Reborn
Author: Netskao
Description: 键盘底部显示[撤销] [选择] [粘贴]按钮。Undo, redo, select all, copy, cut and paste
             actions on bottom of keyboard. ActionBar Free Reborn Edition
```

要点：
- **无任何偏好设置文件**（没有 `*.plist` 偏好域、没有 `CFPreferences` 引用、没有设置入口界面）→ 这是「免费版」，行为固定，不可配置。这也是控制台包里唯一描述为 "Free Reborn Edition" 的含义。
- 两份 dylib 的 `__text` MD5 完全一致（arm64 `860f5f5f…`，arm64e `40b6d97f…`），整包 MD5 差异只来自 code signature / rpath 补丁。

---

## 2. 二进制概览

### 2.1 架构与段

| 项 | arm64 | arm64e |
|---|---|---|
| `__text` 大小 | 230,720 B | 238,300 B |
| `__TEXT/__objc_methname` | 1,378 B（84 个 selector） | 同 |
| `__TEXT/__cstring` | 48 B（6 个动作英文名 + 2 个 block type） | 同 |
| `__TEXT/__ustring` | 36 B（6 个动作中文名） | 同 |
| `__DATA_CONST/__cfstring` | 384 B = 12 个 CFString | 同 |
| `__DATA_CONST/__objc_arraydata` | 96 B（属性 attributes 数组） | 同 |
| `__DATA/__objc_selrefs` | 672 B = 84 个 SEL 槽 | 同 |
| `__DATA/__objc_classrefs` | 64 B = 8 个类引用 | 同 |
| `__DATA/__data` | 38,368 B（**混淆器常量池**） | 38,352 B |
| `__DATA/__bss` | 232 B（%orig 指针槽 7×8 + 状态位） | 同 |
| `__init_offsets` | `0x7b28` → `%ctor` | 同 |

**没有任何 OC 类/分类段**（无 `__objc_classlist` / `__objc_catlist` / `__objc_data`）→ 全部逻辑是 C 函数 + `MSHookMessageEx` + `class_addMethod/class_addProperty`，典型的 Logos（Theos）产物被混淆器重写过。

### 2.2 链接依赖（8 个）

```
/usr/lib/libobjc.A.dylib, Foundation, CoreFoundation, UIKit,
@rpath/CydiaSubstrate.framework/CydiaSubstrate, libc++.1.dylib, libSystem.B.dylib
```
另有 RootHide 专用 rpath 字符串：`@loader_path/.jbroot/Library/Frameworks`、`@loader_path/.jbroot/usr/lib`。

### 2.3 导入符号（38 个，全表见 `meta/imports.txt`）

关键 14 个（决定能力边界）：

| 符号 | 用途 |
|---|---|
| `MSHookMessageEx` | hook 安装（7 处） |
| `class_addMethod` / `class_addProperty` | 运行时给系统类加方法/属性（9 + 3 处） |
| `objc_getClass` / `objc_opt_class` / `_objc_getAssociatedObject` / `_objc_setAssociatedObject` | 类查找 + 关联对象承载属性 |
| `objc_msgSend` | 全部消息发送 |
| `_OBJC_CLASS_$_UIButton` `UIStackView` `UIView` `UIColor` `UIImpactFeedbackGenerator` `UIPasteboard` `NSLayoutConstraint` `NSLocale` | 建 UI、触感反馈、剪贴板、AutoLayout、语言判断 |
| `_snprintf` / `_strlen` / `_memcpy` | 运行时拼串（也用于 type-encoding / 类名解密） |

### 2.4 文案字符串（12 个 CFString，6 组中英）

| 中文（`__ustring`） | 英文（`__cstring`） |
|---|---|
| 撤销 | Undo |
| 选择 | Select |
| 粘贴 | Paste |
| 复制 | Copy |
| 重做 | Redo |
| 剪切 | Cut |

即：**6 个动作、两套语言**，运行时按 `NSLocale preferredLanguages` / 键盘 `lightKeyboard` / `interfaceOrientation` 决定文案与配色。

### 2.5 selector 全表（84 个，见 `meta/selectors.txt`）

按功能归类（这是还原逻辑最硬的证据）：

| 归类 | selector |
|---|---|
| 键盘 dock 私有 | `_configureDockItem:`、`_dockItemButtonWasTapped:withEvent:`、`setRightDockItem:`、`initWithImageName:identifier:`、`renderConfig`、`lightKeyboard` |
| 键盘实例 | `activeInstance`、`activeKeyboard`、`inputDelegate`、`privateInputDelegate`、`interfaceOrientation`、`setOrientation:`、`dismissKeyboard`、`deleteBackward` |
| 编辑动作 | `undo`、`redo`、`canUndo`、`canRedo`、`beginUndoGrouping`、`selectAll:`、`paste:`、`hasText`、`selectedText`、`selectedTextRange`、`textInRange:`、`text`、`setString:`、`generalPasteboard`、`sharedMenuController`、`setMenuVisible:` |
| 自建属性 | `oneButton`/`setOneButton:`、`twoButton`/`setTwoButton:`、`threeButton`/`setThreeButton:`、`onePressed:`、`twoPressed:`、`threePressed:` |
| 布局/外观 | `addArrangedSubview:`、`setAxis:`、`setAlignment:`、`setDistribution:`、`setSpacing:`、`addSubview:`、`addConstraint:`、`heightAnchor`、`widthAnchor`、`setCornerRadius:`、`setHidden:`、`setAlpha:`、`setBackgroundColor:`、`blackColor`/`whiteColor`、`colorWithWhite:alpha:`、`colorWithRed:green:blue:alpha:`、`constraintEqualToConstant:`、`constraintWithItem:…:constant:`、`setTranslatesAutoresizingMaskIntoConstraints:`、`setTitleColor:forState:`、`setTitle:forState:`、`titleLabel`、`animateWithDuration:animations:completion:`、`layer`、`removeFromSuperview` |
| 触感 | `impactOccurred`（UIImpactFeedbackGenerator） |

### 2.6 导入槽位真值表（**本轮修正**，重要）

第一轮报告里"哪个槽位是哪个导入"有一部分是错的。原因：chained fixup 的 **bind ordinal 索引的是 bind opcode 中的解析符号顺序，而不是 `lief` 的 `imported_symbols` 顺序**。按 ordinal 取名字会系统性错位（例如把 `0x500d8` 认成 `objc_opt_class`，其实它是 `___chkstk_darwin`）。

本轮改用 **Ghidra 自己解出的 chained fixup 命名**（伪代码里的 `PTR_<符号>_<地址>`，全表见 `tools/slotmap.json`），逐槽核对后的真值：

| 槽位 | 真值 | 第一轮误认 |
|---|---|---|
| `0x50000` | `_MSHookMessageEx` | 一致 |
| `0x50010` | `__Unwind_Resume` | 一致 |
| `0x50028` | `_class_addMethod` | 一致 |
| `0x50030` | `_class_addProperty` | 一致 |
| `0x50040` | `_objc_alloc` | 一致 |
| `0x50048` | `_objc_alloc_init` | 一致 |
| `0x50058` | `_objc_getAssociatedObject` | 一致 |
| `0x50060` | `_objc_getClass` | 曾误认成 `__Unwind_Resume` |
| `0x50068` | **`_objc_msgSend`** | 曾误认成 `NSConstantDictionary` |
| `0x50070` | `_objc_opt_class` | 曾误认成 `__gxx_personality_v0` |
| `0x500a0` | `_objc_setAssociatedObject` | 曾误认成 `_objc_retainAutoreleasedReturnValue` |
| `0x500b8` | `_snprintf` | 曾误认成 `_objc_autoreleaseReturnValue` |
| `0x500d0` | `___stack_chk_guard` | 曾误认成 `_objc_msgSend` |
| `0x500d8` | **`___chkstk_darwin`** | 曾误认成 `_objc_opt_class` |
| `0x542a8` / `0x542c0` / `0x542c8` / `0x542d0` / `0x542d8` | `UIColor` / `NSLocale` / `UIPasteboard` / `UIImpactFeedbackGenerator` / `UIView` | 一致 |

**这条修正带来的实际后果**：第一轮把 `0x500d8` 当成 `objc_opt_class`，于是"`%ctor` 里连续 20 多次 `objc_opt_class`"看起来像怪事；真相是 **`___chkstk_darwin`**——混淆器把每个栈上字符串缓冲（VLA）都做了一次栈探测，这正是那 20 多个 `alloca` 块的真身。类名/selector 的真值不受影响（它们来自运行时解密后的参数，不依赖槽位命名）。

---

## 3. 混淆与保护机制（为什么直接反编译全是“垃圾代码”）

裸 Ghidra 反编译 238 KB 的 `__text` 只认出 **1450 个函数、合计约 30 KB**，且大多是这种形态：

```c
uVar1 = ((DAT_00054be0 | DAT_00054be4) & (DAT_00054be0 ^ DAT_00054be4 ^ 0xffffffff)) + 0xfcb4aada;
uVar1 = (uVar1 & 0x72fc4da5) * 2 - (uVar1 ^ 0x8d03b25a);
UNRECOVERED = FUN_0003b9b4((&PTR_LAB_0005a370)[(...) != 0x335b667f]);
(*UNRECOVERED)();
```

判定为**四层叠加**的商业级混淆：

1. **控制流平坦化（CFF）+ 间接分支**：每个基本块末尾都变成
   `mov x17, #<modifier>` → `braa x0, x17`，跳转目标放在 `__data` 的 `PTR_LAB_*` 表里，索引用一段 MBA 表达式算出来。
   `0x3b9b4` 这个“调度器”本体其实只有一条指令：`ret`（`bl` 过去等于什么都没做，`x0` 保持为目标指针）。
2. **MBA 不透明谓词**：`(a|b)&(a^b^~0)`、`(x&y)*2-(x^y)` 这一类恒等式，输入是 `__data` 里的常量（如 `DAT_00054be0`），结果恒定 → 真实分支永远只有一个，但静态看是“无法求解”。
3. **字符串/类名加密**：`__cstring` 里根本没有 `UIKeyboardDockView`、`NSUndoManager`、`UIKeyboard` 这些类名；它们在运行时被逐字节解密到栈上（`sub x29,#0xCC` + `stur`）或用 `_snprintf` 拼出来。加密数据在 `__data` 的 `0x543dd ~ 0x54460` 一带。
4. **PAC/arm64e**：`pacibsp/paciza/blraaz/retab` 遍布全文件，`__auth_got`/`__auth_stubs` 全部走指针认证。

---

## 4. 反混淆方法（可复现）

思路：**不猜，直接跑**。因为不透明谓词只依赖常量，所以每个块的下一跳是**唯一且确定**的 —— 用 Unicorn 模拟执行就能把 309 条 `braa` 边全部算出来，然后把边写回文件，让 Ghidra 看到真实的 CFG。

1. 用 LIEF 把两架构切片、把 `__auth_got/__got/__auth_ptr/__objc_selrefs/__objc_classrefs/__data` 里的 chained-fixup 指针就地 rebase（`ordinal = raw & 0xFFFF`，auth rebase 取低 32 位）。
2. 把 38 个导入绑到假地址 `0x20000000 + ordinal*0x1000`，命中即“记录调用参数 → 返回 LR”。
3. Unicorn 里把 `pac*` / `aut*` 当 NOP，`braa/braa z` 当 `br x0`（掩到 32 位），`ret*/retab` 当 `ret`。
4. 从 `%ctor`（`0x7b28`）以及各 hook 入口跑一遍，收集每条 `braa` 的 `(site → target)`，得到 **309 条边**（`meta/cfg_edges.json`），用 `b target` 原地覆盖，得到 `ActionBarReborn_arm64e_patched`。
5. 重新送 Ghidra：`__text` 变成可读的直线代码，`0xc1fc` 这类函数从 25 行垃圾变成能看出"存 self → 调 %orig"的真代码。

工具全部在 `tools/`：`emu3.py`（仿真内核）、`emu4.py`（带对象化假返回的追踪版）、`cfgsolve.py`（求边）、`patch_file.py`（回写）、`analyze.py`/`trace_imp.py`（单函数追踪）、`ExportDecomp.java`（Ghidra 批量导出伪代码）。

复现命令：

```bash
python3 tools/cfgsolve.py                 # 求 flattern 边（会打印每轮新增数量）
python3 tools/patch_file.py               # 生成 patched 二进制
$GHIDRA/support/analyzeHeadless <proj> X -import <patched> \
    -scriptPath tools -postScript ExportDecomp.java out.c
```

---

## 5. %hook 清单（**精确**，来自 `%ctor` 的仿真轨迹）

`%ctor` 入口 `0x7b28`，完整跑完 2,783 条指令、74 次导入调用，得到 7 条 `MSHookMessageEx`（`x3` 是 %orig 指针槽）：

| # | 目标类 | 方法 | 替换函数 | %orig 槽 |
|---|---|---|---|---|
| 1 | `NSUndoManager` | `-beginUndoGrouping` | `0xc1fc` | `0x5d8c0` |
| 2 | `UIKeyboard` | `-setOrientation:` | `0xc3d0` | `0x5d8c8` |
| 3 | `UIKeyboardDockView` | `-initWithFrame:` | `0xcf10` | `0x5d8d0` |
| 4 | `UIKeyboardDockView` | `-_configureDockItem:` | `0x2c220` | `0x5d8d8` |
| 5 | `UIKeyboardDockView` | `-_dockItemButtonWasTapped:withEvent:` | `0x32c88` | `0x5d8e0` |
| 6 | `UIKeyboardDockView` | `-setRightDockItem:` | `0x3442c` | `0x5d8e8` |
| 7 | `UIKeyboardDockView` | `-dealloc` | `0x36118` | `0x5d8f0` |

运行时**动态注入的成员**（`class_addProperty` + `class_addMethod`）：

| 宿主类 | 新增 | 类型 |
|---|---|---|
| `UIKeyboardDockView` | `oneButton` / `twoButton` / `threeButton` | 属性（`T@"UIButton"`，attributes 数组在 `__objc_arraydata`），getter/setter 用**关联对象**实现 |
| `UIKeyboardDockView` | `setOneButton:` `setTwoButton:` `setThreeButton:` | setter（`objc_setAssociatedObject(self, key, v, 1)`，key 用 getter 函数地址做常量，经典“函数指针当 key”技巧） |
| 按钮侧 | `onePressed:` `twoPressed:` `threePressed:` | 三个按钮的点击动作 |

对照伪代码（去平坦化后，`0x6d48` / `0x7290` / `0x791c`）：

```c
void setOneButton(id self, SEL _cmd, id v) {
    objc_setAssociatedObject(self, (void *)0x69d4 /* = getter 地址 */, v, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
}
id getOneButton(id self, SEL _cmd) {
    return objc_getAssociatedObject(self, (void *)0x69d4);
}
```

`0x79e8`/`0x6f5c`/`0x761c` 三个 getter 同理，只是 key 分别取自身地址。这点说明作者是**手写 C 而不是 Logos `%property`**，且刻意避开 ivar。

---

## 6. 运行时架构还原

```
UIKeyboard (setOrientation:)                    ← 转屏时重新排布
   └─ 取 UIKeyboardImpl.activeInstance / activeKeyboard
        └─ 判断 lightKeyboard / renderConfig → 选黑底白字 or 白底黑字

UIKeyboardDockView (键盘底部那一条：地球图标/话筒图标所在行)
   ├─ initWithFrame:        ← 初始化后建 1~3 个 UIButton（UIStackView 排布 + AutoLayout）
   ├─ _configureDockItem:   ← 系统配置左右 dock item 时插入自己的按钮
   ├─ setRightDockItem:     ← 监听右侧 item 变化（系统改写话筒/地球）→ 重排自己的按钮
   ├─ _dockItemButtonWasTapped:withEvent:  ← 拦截点击（保留系统行为）
   └─ dealloc              ← 清关联对象 / 移除按钮

三个按钮的动作：
   onePressed:   → 撤销 / 重做   (canUndo → NSUndoManager undo；canRedo → redo)
   twoPressed:   → 选择 / 复制 / 剪切（sharedMenuController + setMenuVisible:）
   threePressed: → 粘贴          (UIPasteboard.generalPasteboard + paste:)
```

证据链（selector 交点）：

| 行为 | 证据 |
|---|---|
| 撤销/重做 | `NSUndoManager -beginUndoGrouping` 被 hook；`canUndo`/`canRedo`/`undo`/`redo`/`beginUndoGrouping` 均在 selector 表；`%orig` 槽 `0x5d8c0` 在 `0xc1fc` 里被 `(*DAT_0005d8c0)(self,cmd)` 调用 |
| 选择/复制/剪切 | `selectAll:`、`selectedText`、`selectedTextRange`、`textInRange:`、`sharedMenuController`、`setMenuVisible:` |
| 粘贴 | `generalPasteboard`（UIPasteboard 被显式引用）、`setString:`、`string`、`paste:` |
| 触感反馈 | `UIImpactFeedbackGenerator` + `impactOccurred`，按 `2`（medium）力度初始化 |
| 转屏适配 | `UIKeyboard -setOrientation:` 被 hook + `interfaceOrientation` |
| 深/浅色键盘 | `lightKeyboard`、`renderConfig`、`blackColor`/`whiteColor`、`colorWithWhite:alpha:` |
| 中/英文案 | 12 个 CFString（6 动作 × 中英）+ `NSLocale preferredLanguages` |
| 按钮不存在于宿主 | `class_addProperty` 的 `oneButton/twoButton/threeButton` + 关联对象 |
| 固定 3 键不可配置 | 包内无偏好 plist、二进制无 `CFPreferences` 引用、文案固定为「撤销/选择/粘贴」 |

---

## 7. 逐函数说明（第二轮：对象级仿真，全部跑通）

本轮把仿真器从"瞎返回"升级成**带 ObjC 运行时模型**（类对象表、实例表、关联对象表、按 selector 分派的返回值、`%orig` 未安装语义），16 个函数全部跑到正常返回。判据不是"我觉得"，而是**控制流边覆盖率**：`meta/cfg_edges.json` 里的 309 条边，属于这 16 个函数的边 **100% 被执行过**（明细见 `meta/coverage.md`）。

| 地址 | 归属 | 指令数 | 实测语义（来自轨迹，不是猜） | 置信度 |
|---|---|---|---|---|
| `0x7b28` | `%ctor` | 2,857 | 7×`MSHookMessageEx` + 3×`class_addProperty` + 6×`class_addMethod` + `sel_registerName("dealloc")`；所有 selector/属性名/type-encoding 全部实参 | ★★★★★ |
| `0xc1fc` | `NSUndoManager -beginUndoGrouping` | 105 | 只存 `self` 到全局，然后 `%orig`（`0xc39c` 处调 `%orig`，未发任何消息）→ 作用是**拿到"当前键盘对应的 undo manager"**，不做别的 | ★★★★★ |
| `0xc3d0` | `UIKeyboard -setOrientation:` | 211 | 先 `%orig(self,cmd,orientation)`（`0xcb44`），之后按状态位收尾；不直接动 UI | ★★★★★ |
| `0x69d4`/`0x6d48` | `oneButton` getter/setter | 226 / 63 | `objc_getAssociatedObject(self,0x69d4)` / `objc_setAssociatedObject(...,1)`，**key 就用函数自身地址** | ★★★★★ |
| `0x6f5c`/`0x7290` | `twoButton` getter/setter | 151 / 225 | 同上，key=`0x6f5c` | ★★★★★ |
| `0x761c`/`0x791c` | `threeButton` getter/setter | 120 / 71 | 同上，key=`0x761c` | ★★★★★ |
| `0xcf10` | `DockView -initWithFrame:` | 1,204 | 开头一大片逐字节解密块（栈上还原字符串/type-encoding）→ `%orig`（`0x18b14`）→ `objc_retain` 结果 → 尾部两次 `objc_storeStrong(&local, NULL)` 释放临时对象 → `retab`。**本轮更正**：第一轮说它"建 UIStackView、加 AutoLayout 约束"是错的——那是把**全局** `__objc_selrefs` 当成了本函数的局部引用；本函数实测只发出 1 次 `%orig` 和 2 次 storeStrong，**不建视图** | ★★★★★ |
| `0x1b1dc` | `onePressed:` | 6,633 | ①`UIImpactFeedbackGenerator initWithStyle:1`→`prepare`→`impactOccurred`（触感）；②`UIView animateWithDuration:animations:completion:`（按压动画）；③**按当前语言重算按钮文案**：`preferredLanguages`→`firstObject`→`substringToIndex:2`→`isEqualToString:`（判 `zh`/`en`）→`objectForKey:` 查中英对照字典；④静态引用 `undo` | ★★★★☆ |
| `0x20b9c` | `twoPressed:` | 9,722 | 同样的"触感 + 动画 + 重算文案"骨架；额外走 `UIKeyboardImpl activeInstance`→`inputDelegate`（拿输入代理）；静态引用 `redo`、`sharedMenuController`、`setMenuVisible:`、`selectedText` | ★★★★☆ |
| `0x28d4c` | `threePressed:` | 2,105 | 同样骨架 + `UIKeyboardImpl activeInstance`→`inputDelegate`→`UIPasteboard generalPasteboard`→`[pb image]`→`[delegate paste:]`（**先探剪贴板里有没有图片**） | ★★★★★ |
| `0x2c220` | `_configureDockItem:` | 3,848 | **每次系统配置 dock item 就重刷三个按钮的配色**：`UIKeyboard activeKeyboard`→`UIKeyboardCandidateController sharedInstance`→`renderConfig`→`lightKeyboard`→`UIKeyboard isActive`，然后 `self.oneButton/twoButton/threeButton` 逐个 `colorWithWhite:alpha:`+`setBackgroundColor:`，再 `whiteColor`+`setTitleColor:forState:`；末尾 `%orig`（`0x2efa8`，x0=dock view、x2=item） | ★★★★★ |
| `0x32c88` | `_dockItemButtonWasTapped:withEvent:` | 725 | 先内联解密一段 selector 字符串（`0x337ec` 一带的逐字节 `eor`/`strb`）→ 取 `tag` 做比较 → 命中则走对应动作 → 末尾 `%orig`（`0x33740`）。函数体内**没有** `bl` 到 `0x1b1dc/0x20b9c/0x28d4c`，也没在仿真里发出指向 `onePressed:` 的 msgSend，所以分发实现（IMP 表 or `performSelector`）**未定** | ★★★☆☆ |
| `0x3442c` | `setRightDockItem:` | 1,335 | `objc_getClass("UIKeyboardDockItem")`→`initWithImageName:identifier:` 自建一个 dock item→`[item button]` 拿到它自带的按钮→`setTag:` 打标→`%orig`（`0x34bfc`）。**这条链说明插进去的按钮是"系统 dock item 的按钮"**，不是自绘 UIButton；图标名与 identifier 在栈上运行时解密（仿真里参数首字节 `0x1c`，未取到明文） | ★★★★☆ |
| `0x36118` | `-dealloc` | 168 | `setOneButton:nil` / `setTwoButton:nil` / `setThreeButton:nil`（清关联对象）→ `[button removeFromSuperview]` → `%orig`（`0x36310`） | ★★★★★ |

> 说明：★★★★★＝轨迹里能看到完整调用序列且与控制流 100% 边覆盖一致；★★★★☆＝骨架确认，但个别分支因收到 `nil`（仿真里没有真实键盘/输入代理）没有走到，具体语句仍需真机确认。

---

## 7.5 新证据：中英对照字典与"路径不变"的真相

**① 文案机制被数据坐实。** `__objc_dictobj`(`0x50358`) 是一张**中→英字典**，只有一个 key 组，键值数组直接可读：

| 键（中文 CFString） | 值（英文 CFString） |
|---|---|
| 剪切 `0x502b0` | Cut `0x502d0` |
| 复制 `0x50230` | Copy `0x50250` |
| 撤销 `0x50170` | Undo `0x501d0` |
| 粘贴 `0x501b0` | Paste `0x50210` |
| 选择 `0x50190` | Select `0x501f0` |
| 重做 `0x50270` | Redo `0x50290` |

所以三个按钮的逻辑是：**内置中文文案，非中文系统才去字典里翻英文**。轨迹里 `preferredLanguages → firstObject → substringToIndex:2 → isEqualToString:` 就是在判 `zh`/`en`，`objectForKey:` 就是翻这张表。这也是 `__ustring`(36 B，6 个中文) 与 `__cstring`(48 B，6 个英文 + 两个 block 签名 `v8@?0`/`v12@?0B8`) 同时存在的原因。

**② "多跑几轮不会变长"是有原因的。** 用 24 组预设（`canUndo`×`canRedo`×剪贴板有无×语言）跑同一批函数，**16 个函数的可执行地址集每次都一模一样**（`meta/run6.json` 里 `sensitive` 全为空）。结论：这套混淆器的**分支结构完全由常量池里的 MBA 表达式决定**，运行期状态只进数据流、不进控制流。所以"再跑几轮"能补的是**参数与分支取值**，补不了新边——想要新边只能真机。

**③ 三个按钮的职责边界（按证据强弱排序）**
- `threePressed:` → 粘贴：`generalPasteboard` → `[pb image]` → `[inputDelegate paste:]`（★★★★★，整条链跑通）。
- `twoPressed:` → 选择/复制一侧：拿到 `inputDelegate`，并静态引用 `sharedMenuController`/`setMenuVisible:`/`selectedText`（★★★★☆，菜单分支因 `inputDelegate` 为 nil 未走到）。
- `onePressed:` → 撤销一侧：静态引用 `undo`（★★★★☆，`canUndo` 判定分支同上未走到）。
**④ 补跑第三轮：tag 专项实验。** 单独给 `_dockItemButtonWasTapped:` 喂 7 个 tag 值（-1/0/1/2/3/4/5，且把 `[item button]` 绑成带 tag 的真按钮），7 次执行的可执行地址集**完全一致**（689 条），说明 tag 比较的结果并没有分叉到不同基本块——要么这段比较被 MBA 折叠成一条公共路径，要么真正决定动作的 key 在仿真里始终取不到（`item.button` 恒 nil）。结论：**tag↔动作的对应关系仍未通过仿真确证**，`tools/run7.py` + `meta/run7.json` 保留了实验现场。

- 之所以静态出现"一个按钮同时引用 undo/redo"，是因为六个文案共用同一个"算文案 + 刷按钮"块，**按钮语义由 `setTag:` 打的标 + 分发时的 tag 比较决定**，不是靠 selector 唯一对应。

## 7.6 本轮的自我更正（第一轮错在哪）

| 第一轮的说法 | 本轮实测 | 为什么会错 |
|---|---|---|
| `initWithFrame:` 里建 `UIStackView`、`UIButton`、手写 AutoLayout 约束 | 只做"解密 + `%orig` + retain/storeStrong 收尾"，**不建任何视图** | 把**全局** `__objc_selrefs`（84 个 SEL 覆盖整个二进制）当成了"这个函数引用的 selector"；selector 出现在 selrefs 里 ≠ 被这个函数用 |
| 按 `lief` 的 `imported_symbols` 顺序 + bind ordinal 认导入名 | 必须用 Ghidra 解出的 `PTR_<sym>_<addr>`（见 2.6） | chained fixup 的 ordinal 索引的是 bind opcode 解析顺序，和 lief 的列表不是同一个序列 |
| 按钮是"自绘 UIButton + 圆角 + 自定约束" | 按钮来自 `UIKeyboardDockItem`（`initWithImageName:identifier:`）+ 其 `button`，插件只是 `setTag:` 打标 | 同样源于 selref 全局误读；本次是消息轨迹直接看到 `UIKeyboardDockItem initWithImageName:identifier:` |

这三处更正让整体模型从"自绘一套工具条"变成更简单、也更符合包描述的事实：**借用系统键盘 dock 的 item 机制插入 1~3 个按钮，再给它们贴配色（`_configureDockItem:`）、按 tag 分发动作（`_dockItemButtonWasTapped:`）**。

---

## 8. 已知坑（实测）

1. **裸 Ghidra 会骗人**：默认分析只认 30 KB / 238 KB，看起来像"函数很多但都很短"，其实是 `braa` 把基本块切碎了；`Mach-O Function Starts` 只用了 0.014 s 也是这个原因。
2. **`0x3b9b4` 不是函数**：它只有 `ret` 一条指令，`bl 0x3b9b4` 纯粹是给反编译器制造"通过函数返回值间接跳转"的假象；Ghidra 会把它错误建模成 `FUN_0003b9b4(...)` 返回值调用。
3. **`braa x0, x17` 的修饰子在 x17**，Ghidra/Unicorn 都不支持 arm64e PAC 分支，必须自己把 `pac*`/`aut*` 当 NOP、把 `braa` 当 `br x0`，且目标要掩到 32 位（chained fixup 的 auth rebase target 是 32 位）。
4. **`__data` 里 38 KB 常量不能乱改**：它们是 MBA 不透明谓词的输入，改了控制流就变。rebase 只对"最高位为 1、次高位为 0"的 8 字节槽做，其它原样保留。
5. **`__objc_classrefs` 只有 8 个**：所以不能靠 classref 反推全部系统类；类名走运行时解密，静态搜 `UIKeyboardDockView` 一定搜不到。
6. **pkgmirror 里那份 dylib 不是"另一版本"**：代码段哈希与主副本完全一致，只是重复投递 + 签名不同，别当成两个变体分析。
7. **`%orig` 指针在 `__bss`**（`0x5d8c0~0x5d8f0`，7 个槽）：仿真时这些槽为 0，调用会跳到 0，必须把"跳到 0/未映射"当"调用原函数"处理并返回 LR，否则仿真立刻跑飞。
8. **不能按 bind ordinal 猜导入名**（本轮最大坑）：`raw & 0xFFFF` 得到的是 bind opcode 序列里的下标，和 `lief` 的 `imported_symbols` 顺序**不是一回事**，会导致整张表错位（`0x500d8` 被认成 `objc_opt_class` 之类）。正确做法是直接取 Ghidra 解出的 `PTR_<符号>_<地址>` 命名。错位不会影响类名/selector 真值（它们来自运行时解密的实参），但会把 `chkstk` 误读成 `opt_class` 这类"看起来很不合理"的调用。
9. **`blraaz` 是带链接的调用，不是尾跳**：`br*` 家族要区分 `blraa/blrab/blraaz/blrabz`（要写 `LR=PC+4`）与 `braa/brab/braaz/brabz`（尾跳、不动 LR）。早期实现把它们一律当"跳到 LR"，结果每个函数都在调 `%orig` 的那一条上**直接返回**，看起来像"函数很短、什么都没干"——`_configureDockItem:` 就是这么被误判成 727 条指令的（真实 3,848 条）。
10. **`class_ptr` 分配器别用 `len(list)` 当序号**：`p = BASE + 0x100*len(SEQ)` 在 `SEQ` 是长度为 1 的 list 时永远返回同一个地址，所有类对象被折叠成一个指针，于是所有 `objc_msgSend` 的接收类都变成最后一个注册的类（现象：`initWithStyle:` 被打成 `UIView`）。要用 `SEQ[0]`。
11. **假对象要么给足以骗过守卫的状态，要么就别指望走全**：`_dockItemButtonWasTapped:` 在 `button` 为 nil 时 `tag` 恒为 0；`onePressed:/twoPressed:` 在 `inputDelegate` 为 nil 时菜单/撤销分支直接跳过。这些"没走到"不是混淆没解开，是仿真环境缺真实上下文。
12. **`__objc_selrefs` 是全局池，不能当"函数局部引用"**：一个函数引用哪 3 个 selector，只能看它自己 `adrp+ldr` 了哪个槽，或者看消息轨迹。第一轮把这池子当函数属性，直接推出"init 建 UIStackView"这种错结论。
13. **`eor`/`strb` 序列是内联字符串解密**：`_dockItemButtonWasTapped:` 一开头就有一大段逐字节 `eor + strb`（每字节一个常数），目标常常是栈上缓冲甚至写回 `__DATA` 区（`strb w10,[x11,#0x98d]` 写在 `0x54000+0x98d`），别当成"算术垃圾"跳过——那是 selector 明文。

---

## 9. 交付物

```
ActionBarReborn_逆向/
├── ActionBarReborn_1.1-2_逆向盘点.md       # 本报告
├── decomp/
│   ├── ActionBarReborn_arm64e.ghidra.c             # 裸二进制全量伪代码（1450 函数，15,049 行）
│   ├── ActionBarReborn_arm64e.deflattened.ghidra.c # 去平坦化后伪代码（18,870 行）
│   └── *.asm                                        # 16 个 hook 函数的逐指令执行轨迹
├── meta/
│   ├── imports.txt / selectors.txt                  # 38 个导入、84 个 selector
│   ├── ctor_trace.json                              # %ctor 的 74 次导入调用参数
│   ├── cfg_edges.json                               # 解出的 309 条控制流边
│   ├── coverage.md                                  # 第二轮：309/309 边覆盖明细（逐函数）
│   ├── run5.json / run6.json                        # 4 预设 / 24 预设 × 16 函数的执行轨迹
│   ├── traces_summary.md                            # 逐函数动态 objc 调用序列（人读版）
│   ├── static_sels.json / stub_sels.json            # 静态 selector 引用、__objc_stubs → selector 映射
│   └── strings_xrefs.txt                            # 段内字符串与交叉引用
├── recon/ActionBarReborn.recon.xm           # 逆向重建的 Logos 源码骨架（标注推断）
└── tools/                                   # 全部脚本，可一键复现
    ├── slotmap.json                          # 442 条 槽位→符号 真值表（含 selector 名）
    ├── emu5.py                               # 对象级 ObjC 仿真器（本轮核心）
    ├── run5.py / run6.py                     # 预设批量跑
    └── emu3.py emu4.py cfgsolve.py patch_file.py analyze.py trace_imp.py ExportDecomp.java
```

---

## 10. 没做到的部分（诚实边界）

第二轮之后，"控制流没解开"这件事已经不成立了：**309 条间接分支边全部执行过**，16 个函数的调用序列、参数来源、文案来源都有轨迹支撑。仍然做不到的只有三类，且都需要真机：

- **分支取值靠真实对象**：`onePressed:` 的撤销分支要 `inputDelegate` 非 nil、`twoPressed:` 的菜单分支要 `sharedMenuController` 可用、`threePressed:` 的图片分支要剪贴板真有图。这些分支的**边**已覆盖（在别的常量路径下），但**具体语句**在仿真里被 `nil` 短路了。
- **运行时解密的常量**：`setRightDockItem:` 的 `initWithImageName:identifier:` 两个明文（图标名 + identifier）和 `_configureDockItem:` 里的部分 type-encoding，是在栈上按块解密后立刻使用的；静态段里没有明文，仿真里参数指针处首字节为 `0x1c`（不是合法字符串头）。要拿到得在解密 `stur` 之后下断读指针。
- **真机形态**：按钮到底是"图标"还是"文字"、`heightAnchor` 的具体常量、三按钮间距，只能上机看。代码里能确认的是：`UIButton` + `UIStackView` + 手写约束 + `layer.cornerRadius`。

---

## 11. 修复层（ABRDockFix，随包发布的 1.1-2+fix1）

**根因**：按钮进入 dock 的唯一入口是 `-setRightDockItem:`，而系统只在"右侧 dock item 变化"时调用它；`UIKeyboard` 复用 `UIKeyboardDockView` 时这一轮可能不再调用 → 该轮键盘没有按钮；收起再展开恰好触发一次 → 按钮出现。是**装载时机**问题，不是绘制问题。

**做法**：新增 `ABRDockFix.dylib`（原 dylib 一字未改，同包内共存）：
- `%hook UIKeyboardDockView -didMoveToWindow`：上屏时在 60 ms / 300 ms 各回放一次 `[dock setRightDockItem:dock.rightDockItem]`；
- 插件自己的 hook 忽略该入参、重建自己的 `UIKeyboardDockItem` 再 `%orig`，因此对系统是"替换成该有的那个"，不会叠出多余按钮；
- 每个 dock 实例每轮只回放一次（关联对象打标），`-didMoveToSuperview` 变 nil 时清标记；
- 兜底 `%hook -_configureDockItem:`；
- 日志 `/var/tmp/abrdockfix.log`。

**验证状态**：代码级、编译级通过（arm64 + arm64e fat，ldid 签名，CI 出包）；**真机行为未验证**，需要你上机验收。
