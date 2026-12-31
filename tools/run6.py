"""run6.py —— 第二轮：带真实对象关系的多预设仿真，覆盖驱动，产出每函数语义脚本"""
import sys, json, itertools, os
sys.path.insert(0, "/home/user/Doubao/chats/38462975344260610/work/emu")
import emu5 as E

OUT = "/home/user/Doubao/chats/38462975344260610/work/emu/run6.json"

FUNCS = [
    ("onePressed_1b1dc", 0x1b1dc, "sender"),
    ("twoPressed_20b9c", 0x20b9c, "sender"),
    ("threePressed_28d4c", 0x28d4c, "sender"),
    ("_configureDockItem_2c220", 0x2c220, "item"),
    ("_dockItemButtonWasTapped_32c88", 0x32c88, "btn_ev"),
    ("setRightDockItem_3442c", 0x3442c, "item"),
    ("dockview_initWithFrame_cf10", 0xcf10, "frame"),
    ("dealloc_36118", 0x36118, "plain"),
    ("undomanager_beginUndoGrouping_c1fc", 0xc1fc, "undo_self"),
    ("uikeyboard_setOrientation_c3d0", 0xc3d0, "kb_orient"),
    ("get_oneButton_69d4", 0x69d4, "plain"),
    ("set_oneButton_6d48", 0x6d48, "setter"),
    ("get_twoButton_6f5c", 0x6f5c, "plain"),
    ("set_twoButton_7290", 0x7290, "setter"),
    ("get_threeButton_761c", 0x761c, "plain"),
    ("set_threeButton_791c", 0x791c, "setter"),
]

BASE = dict(light=1, orient=1, lang="zh-Hans-CN", isActive=1,
            canUndo=1, canRedo=0, paste="hello", selection="hello")

def run_one(name, addr, kind, pset):
    e = E.Emu(pset)
    dock = e.mkobj("UIKeyboardDockView")
    b1 = e.mkobj("UIButton"); b2 = e.mkobj("UIButton"); b3 = e.mkobj("UIButton")
    for b, t in ((b1, "撤销"), (b2, "选择"), (b3, "粘贴")):
        E.INST[b]["props"]["title"] = t
    E.ASSOC[(dock, "oneButton")] = b1
    E.ASSOC[(dock, "twoButton")] = b2
    E.ASSOC[(dock, "threeButton")] = b3
    item = e.mkobj("UIKeyboardDockItem")
    kb = e.mkobj("UIKeyboard")
    cand = e.mkobj("UIKeyboardCandidateController")
    E.SINGLE["kb"] = kb
    E.SINGLE["cand"] = cand
    E.SINGLE["ri"] = item
    sel = e.mkdata("SEL", "_cmd")
    dargs = None
    if kind == "sender":
        args = [dock, sel, b1 if "onePressed" in name else (b2 if "twoPressed" in name else b3)]
    elif kind == "item":
        args = [dock, sel, item]
    elif kind == "btn_ev":
        args = [dock, sel, b1, e.mkobj("UIEvent")]
    elif kind == "frame":
        args = [dock, sel]; dargs = [0.0, 0.0, 393.0, 44.0]
    elif kind == "undo_self":
        args = [e.mkobj("NSUndoManager"), sel]
    elif kind == "kb_orient":
        args = [kb, sel, pset.get("orient", 1)]
    elif kind == "setter":
        args = [dock, sel, b1]
    else:
        args = [dock, sel]
    r = e.run(addr, args=args, dargs=dargs, maxinst=60000, name=name)
    seq = []
    for ev in r["events"]:
        if ev["imp"] == "_objc_msgSend":
            seq.append({"cls": ev.get("cls"), "sel": ev.get("sel"),
                        "a0": ev.get("a0_s") or "", "a1": ev.get("a1_s") or "",
                        "a2": ev.get("a2_s") or "", "at": ev.get("at")})
    return {"err": r["err"], "insts": r["insts"], "seq": seq,
            "exec": r["exec"], "orig": [x for x in r["events"] if x.get("imp") == "ORIG"]}

PRESETS = []
for cu, cr, htx, lang in itertools.product((0, 1), (0, 1), (0, 1), ("zh-Hans-CN", "en-US")):
    p = dict(BASE)
    p.update(canUndo=cu, canRedo=cr, lang=lang,
             paste=("hello" if htx else None), selection=("hello" if htx else None))
    PRESETS.append(p)

out = {}
for name, addr, kind in FUNCS:
    runs = []
    for i, p in enumerate(PRESETS):
        r = run_one(name, addr, kind, p)
        runs.append({"preset": {k: p[k] for k in ("canUndo", "canRedo", "lang", "paste")},
                     "insts": r["insts"], "err": r["err"], "seq": r["seq"],
                     "exec": sorted(r["exec"]), "norig": len(r["orig"])})
        print("%-34s p%-2d insts=%-6d seq=%-3d" % (name, i, r["insts"], len(r["seq"])), flush=True)
    # 选“调用最多”的一轮作为代表，并统计敏感地址
    best = max(runs, key=lambda x: (len(x["seq"]), len(x["exec"])))
    allex = set()
    for r in runs:
        allex |= set(r["exec"])
    common = set(runs[0]["exec"])
    for r in runs[1:]:
        common &= set(r["exec"])
    out[name] = {"best_seq": best["seq"], "best_preset": best["preset"],
                 "insts": [r["insts"] for r in runs],
                 "seqlen": [len(r["seq"]) for r in runs],
                 "covered": len(allex), "stable": len(common),
                 "sensitive": sorted(allex - common),
                 "all_sels": sorted({s["sel"] for r in runs for s in r["seq"]})}

json.dump(out, open(OUT, "w"), ensure_ascii=False, indent=1)
print("done")
