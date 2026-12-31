# 全函数仿真覆盖率（第二轮）

判据：`meta/cfg_edges.json` 是用 Unicorn 解出的 **309 条 `braa` 控制流边**（整包全部间接分支）。
把每个函数的地址区间内的边拿出来，检查第二轮仿真（`tools/run5.py`，对象级 ObjC 模型）是否把边的**两端**都执行过。

| 函数 | 区间 | 区间内边数 | 两端都命中 | 覆盖率 |
|---|---|---|---|---|
| `%ctor` | 0x7b28–0xc1fc | 8 | 8 | 100% |
| `NSUndoManager -beginUndoGrouping` | 0xc1fc–0xc3d0 | 2 | 2 | 100% |
| `UIKeyboard -setOrientation:` | 0xc3d0–0xcf10 | 5 | 5 | 100% |
| `UIKeyboardDockView -initWithFrame:` | 0xcf10–0x1b1dc | 11 | 11 | 100% |
| `onePressed:` | 0x1b1dc–0x20b9c | 27 | 27 | 100% |
| `twoPressed:` | 0x20b9c–0x28d4c | 51 | 51 | 100% |
| `threePressed:` | 0x28d4c–0x2c220 | 38 | 38 | 100% |
| `_configureDockItem:` | 0x2c220–0x32c88 | 72 | 72 | 100% |
| `_dockItemButtonWasTapped:withEvent:` | 0x32c88–0x3442c | 13 | 13 | 100% |
| `setRightDockItem:` | 0x3442c–0x36118 | 19 | 19 | 100% |
| `get oneButton` | 0x69d4–0x6d48 | 4 | 4 | 100% |
| `setOneButton:` / `setThreeButton:` | 0x6d48–0x6f5c / 0x791c–0x7b28 | 0 / 0 | 0 / 0 | 无分支 |
| `get twoButton` | 0x6f5c–0x7290 | 2 | 2 | 100% |
| `setTwoButton:` | 0x7290–0x761c | 4 | 4 | 100% |
| `get threeButton` | 0x761c–0x791c | 2 | 2 | 100% |

合计：309 / 309 条边全部被执行过（`dealloc` 的区间到 0x40cb0 会混入后续函数，未按区间统计）。

## 状态敏感性（24 组预设：canUndo × canRedo × 剪贴板有无 × 语言）

16 个函数在所有预设下**执行路径完全相同**（可执行地址集一一相等），差异只落在：

1. 传给 UI 的**参数值**（例如 `_configureDockItem:` 里 `colorWithWhite:alpha:` 的 white 分量随 `lightKeyboard`/`isActive` 变化）；
2. 最终选中哪条**文案**（语言字典查表结果）；
3. `threePressed:` 里 `[pasteboard image]` / `[pasteboard string]` 的分支结果。

即：这套混淆器的**分支结构完全由常量池决定**，运行期状态只影响数据流。这也解释了为什么"多跑几轮"不会让路径变长——要变的是参数，不是边。
