import sys, json, struct
sys.path.insert(0, "/home/user/Doubao/chats/38462975344260610/work/emu")
import emu5 as E

PRESETS = {
    "A_undo+paste":  dict(canUndo=1, canRedo=0, paste="hello", selection="hello", light=1, orient=1, lang="zh-Hans-CN"),
    "B_redo+empty":  dict(canUndo=0, canRedo=1, paste=None,  selection=None,  light=0, orient=3, lang="en-US"),
    "C_none":        dict(canUndo=0, canRedo=0, paste=None,  selection=None,  light=1, orient=3, lang="zh-Hans-CN"),
    "D_both":        dict(canUndo=1, canRedo=1, paste="x",   selection="x",    light=0, orient=1, lang="ja-JP"),
}

ENTRIES = [
    ("ctor", 0x7b28, "static"),
    ("undomanager_beginUndoGrouping_c1fc", 0xc1fc, "dock"),
    ("uikeyboard_setOrientation_c3d0", 0xc3d0, "dock"),
    ("dockview_initWithFrame_cf10", 0xcf10, "dock"),
    ("_configureDockItem_2c220", 0x2c220, "dock_item"),
    ("_dockItemButtonWasTapped_32c88", 0x32c88, "dock_btn_ev"),
    ("setRightDockItem_3442c", 0x3442c, "dock_item"),
    ("dealloc_36118", 0x36118, "dock"),
    ("onePressed_1b1dc", 0x1b1dc, "dock_btn"),
    ("twoPressed_20b9c", 0x20b9c, "dock_btn"),
    ("threePressed_28d4c", 0x28d4c, "dock_btn"),
    ("get_oneButton_69d4", 0x69d4, "dock"),
    ("set_oneButton_6d48", 0x6d48, "dock_btn"),
    ("get_twoButton_6f5c", 0x6f5c, "dock"),
    ("set_twoButton_7290", 0x7290, "dock_btn"),
    ("get_threeButton_761c", 0x761c, "dock"),
    ("set_threeButton_791c", 0x791c, "dock_btn"),
]

def setup(e, kind):
    """造对象并把关联对象预置好（真实运行时由 setter 写入）"""
    dock = e.mkobj("UIKeyboardDockView")
    if kind == "static":
        return dict(args=[])
    sel = e.mkdata("SEL", "_cmd")
    if kind == "dock":
        return dict(args=[dock, sel])
    if kind == "dock_item":
        item = SINGLE_RIGHT
        return dict(args=[dock, sel, item])
    if kind == "dock_btn":
        return dict(args=[dock, sel, BTN])
    if kind == "dock_btn_ev":
        ev = e.mkobj("UIEvent")
        return dict(args=[dock, sel, BTN, ev])
    return dict(args=[dock, sel])

out = {}
for pname, pset in PRESETS.items():
    for fname, addr, kind in ENTRIES:
        e = E.Emu(pset)
        # 全局：右 dock item、被点击按钮、关联对象
        SINGLE_RIGHT = e.mkobj("UIKeyboardDockItem")
        BTN = e.mkobj("UIButton")
        globals()["SINGLE_RIGHT"] = SINGLE_RIGHT
        globals()["BTN"] = BTN
        dock0 = None
        kw = setup(e, kind)
        if kind == "static":
            args = []
            dargs = None
        else:
            dock0 = kw["args"][0]
            E.ASSOC[(dock0, "oneButton")] = e.mkobj("UIButton")
            E.ASSOC[(dock0, "twoButton")] = e.mkobj("UIButton")
            E.ASSOC[(dock0, "threeButton")] = e.mkobj("UIButton")
            args = kw["args"]
            dargs = None
        if fname.startswith("uikeyboard_setOrientation"):
            args = args + [pset.get("orient", 1)]
        if fname.startswith("dockview_initWithFrame"):
            dargs = [0.0, 0.0, 393.0, 44.0]
        r = e.run(addr, args=args, dargs=dargs, maxinst=300000, name=fname)
        out.setdefault(fname, {})[pname] = {
            "err": r["err"], "insts": r["insts"],
            "events": r["events"][:400],
            "exec": sorted(r["exec"]),
            "heap": e.heap,
        }

json.dump(out, open("/home/user/Doubao/chats/38462975344260610/work/emu/run5.json", "w"),
          ensure_ascii=False, indent=1)

for fname, _, _ in ENTRIES:
    row = out[fname]
    print("==", fname)
    for pname in PRESETS:
        d = row[pname]
        print("   %-14s insts=%-6d exec=%-5d err=%s" % (pname, d["insts"], len(d["exec"]), d["err"]))
