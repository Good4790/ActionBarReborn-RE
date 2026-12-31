"""
emu5.py —— 带 ObjC 运行时模型的 arm64e tweak 仿真器
目标：在「有真实对象语义」的假环境里把 ActionBar Reborn 的 7 个 hook + 3 个按钮动作 + 6 个属性存取器全部跑通，
     并做多组状态预设的差分，标出哪些分支真正受运行时状态影响。
"""
import lief, struct, sys, json, os
from unicorn import *
from unicorn.arm64_const import *
from capstone import *

PATH = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].endswith("ed") else \
    "/home/user/Doubao/chats/38462975344260610/work/bin/ActionBarReborn_arm64e_patched"
BIN = lief.MachO.parse(PATH).at(0)
IMPORTS = [s.name for s in BIN.imported_symbols]
IMPORTS = [s.name if isinstance(s.name, str) else str(s.name) for s in BIN.imported_symbols]

mem = bytearray(0x80000)
SEC = {}
SRAW = {}
for s in BIN.sections:
    va = s.virtual_address
    c = bytes(s.content)
    mem[va:va + len(c)] = c
    SEC[s.name] = (va, len(c))
    SRAW[s.name] = c

def sec_of(addr):
    for n, (va, ln) in SEC.items():
        if va <= addr < va + ln:
            return n
    return None

# ---------- chained fixup / rebase ----------
FAKE_BASE = 0x20000000
CLS_BASE = 0x60000000
DAT_BASE = 0x40000000
CLASSES = {}      # ptr -> name
NAME2CLS = {}
CLASS_SEQ = [0]
DAT_SEQ = [0]

def class_ptr(name):
    if name in NAME2CLS:
        return NAME2CLS[name]
    p = CLS_BASE + 0x100 * CLASS_SEQ[0]
    CLASS_SEQ[0] += 1
    CLASSES[p] = name
    NAME2CLS[name] = p
    return p

def data_ptr(tag):
    p = DAT_BASE + 0x100 * DAT_SEQ[0]
    DAT_SEQ[0] += 1
    DATAOBJ[p] = tag
    return p

DATAOBJ = {}

def slot_name(va):
    """槽位真实符号名；unknown 时回落到 ordinal"""
    return SLOTMAP.get(va)

def resolve_bind(ordinal, va=None):
    nm = (SLOTMAP.get(va) if va is not None else None) or IMPORTS[ordinal]
    if nm.startswith("_OBJC_CLASS_$") or nm.startswith("_OBJC_CLASS__"):
        cn = nm.split("_OBJC_CLASS_", 1)[1].lstrip("$_")
        return class_ptr(cn)
    if nm in ("__NSConcreteStackBlock", "___CFConstantStringClassReference",
              "___gxx_personality_v0", "___stack_chk_guard", "_NSConcreteGlobalBlock"):
        return data_ptr(nm)
    FAKE2NAME[FAKE_BASE + ordinal * 0x1000] = nm
    return FAKE_BASE + ordinal * 0x1000

def fake_addr(ordinal):
    return FAKE_BASE + ordinal * 0x1000

FAKE2NAME = {}
BINDS = {}   # slot vaddr -> import name（供日志）

# 权威槽位→符号映射（由 Ghidra 的 chained-fixup 解码得到；lief 的 imported_symbols
# 顺序与 bind ordinal 并不一致，按 ordinal 取名字会系统性错位，必须用这张表）
import json as _json, os as _os
_SLOTMAP_P = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "slotmap.json")
SLOTMAP = {}
if _os.path.exists(_SLOTMAP_P):
    for k, v in _json.load(open(_SLOTMAP_P)).items():
        a = int(k, 16)
        nm = v[0]
        if nm.startswith("s_"):
            continue
        SLOTMAP[a] = nm

def patch_slots(va, ln):
    for i in range(0, ln, 8):
        raw = struct.unpack("<Q", mem[va + i:va + i + 8])[0]
        if raw == 0:
            continue
        if raw & (1 << 62):
            o = raw & 0xFFFF
            mem[va + i:va + i + 8] = struct.pack("<Q", resolve_bind(o, va + i))
            BINDS[va + i] = slot_name(va + i) or (IMPORTS[o] if o < len(IMPORTS) else "?")
        else:
            val = raw & 0xFFFFFFFF if (raw >> 63) & 1 else raw & 0x7FFFFFFFFFF
            mem[va + i:va + i + 8] = struct.pack("<Q", val)

for nm in ["__auth_got", "__got", "__auth_ptr", "__objc_arraydata", "__objc_dictobj", "__objc_classrefs", "__objc_selrefs"]:
    if nm in SEC:
        patch_slots(*SEC[nm])
for va, ln in ((0x500e0, 144), (0x50170, 384)):   # __const(Fixup) + __cfstring
    patch_slots(va, ln)
if "__data" in SEC:
    dva, dln = SEC["__data"]
    for i in range(0, dln, 8):
        raw = struct.unpack("<Q", mem[dva + i:dva + i + 8])[0]
        if raw and (raw >> 63) & 1 and not (raw >> 62) & 1:
            t = raw & 0xFFFFFFFF
            if t < 0x80000:
                mem[dva + i:dva + i + 8] = struct.pack("<Q", t)

# ---------- 字符串解码 ----------
def cstr_at(uc, p, maxn=160):
    if not (0 < p < 0x80000):
        return None
    try:
        d = bytes(uc.mem_read(p, maxn))
    except Exception:
        return None
    s = d.split(b"\x00")[0]
    try:
        t = s.decode("utf-8")
    except Exception:
        return None
    return t if t else None

def cfstr_at(uc, p):
    va, ln = SEC["__cfstring"]
    if not (va <= p < va + ln):
        return None
    try:
        flags = struct.unpack("<Q", bytes(uc.mem_read(p + 8, 8)))[0]
        ptr = struct.unpack("<Q", bytes(uc.mem_read(p + 16, 8)))[0] & 0xFFFFFFFFF
        n = struct.unpack("<Q", bytes(uc.mem_read(p + 24, 8)))[0]
        u = (flags & 0x10) or (flags & 0x20)
        d = bytes(uc.mem_read(ptr, n * 2 if u else n))
    except Exception:
        return None
    try:
        return d.decode("utf-16-le" if u else "utf-8")
    except Exception:
        return None

def any_str(uc, p):
    t = cfstr_at(uc, p) or cstr_at(uc, p)
    if t:
        return t
    # 运行时解密到栈/堆上的裸 C 串
    if p and 0x30000000 <= p < 0x71000000:
        try:
            d = bytes(uc.mem_read(p, 64))
        except Exception:
            return None
        s = d.split(b"\x00")[0]
        try:
            t = s.decode("utf-8")
        except Exception:
            return None
        if t and len(t) >= 2 and all(31 < ord(c) < 0x10000 for c in t):
            return t
    return None

# ---------- ObjC 模型 ----------
INST = {}     # ptr -> {"cls":name, "props":{...}}
ASSOC = {}    # (obj,key) -> value
SINGLE = {}   # 单例（generalPasteboard 等）

PRESET = {}

def new_inst(cls, **kw):
    e.sp += 0  # placeholder
    return None

class Emu:
    def __init__(s, preset):
        global PRESET
        PRESET = preset
        s.uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        P = 0x1000
        n = ((0x80000 + P - 1) // P) * P
        s.uc.mem_map(0, n)
        s.uc.mem_write(0, bytes(mem[:n]))
        for base, size in ((0x70000000, 0x1000000), (0x20000000, 0x200000),
                           (0x30000000, 0x400000), (0x60000000, 0x100000),
                           (0x40000000, 0x100000), (0x50000000, 0x100000)):
            s.uc.mem_map(base, size)
        s.heap = 0x30100000
        s.dheap = 0x50100000
        s.events = []
        s.execset = set()
        s.branchlog = []
        s.insts = 0
        s.stop = False
        s.dbg = None

    def alloc(s, n=0x80):
        p = s.heap
        s.heap += ((n + 0x7F) // 0x80) * 0x80
        return p

    def mkobj(s, cls, **props):
        p = s.alloc()
        INST[p] = {"cls": cls, "props": props}
        return p

    def mkdata(s, kind, val=None):
        p = s.dheap
        s.dheap += 0x40
        DATAOBJ[p] = (kind, val)
        INST[p] = {"cls": kind, "props": {"value": val}}
        return p

    def str_obj(s, text):
        return s.mkobj("NSString", text=text)

    def rd_str(s, p):
        if p in INST and INST[p]["cls"] == "NSString":
            return INST[p]["props"].get("text")
        return any_str(s.uc, p)

    # ---- 对象身份 ----
    def cls_of(s, p):
        if p in CLASSES:
            return CLASSES[p]
        if p in INST:
            return INST[p]["cls"]
        return None

    def msg(s, obj, sel, a0=None, a1=None, a2=None, a3=None):
        """执行一次 objc_msgSend 语义，返回 x0 值"""
        uc = s.uc
        cls = s.cls_of(obj)
        is_class_obj = obj in CLASSES
        r = 0

        # ---- class 方法 ----
        if is_class_obj:
            if sel in ("alloc", "allocWithZone:", "new"):
                return s.mkobj(cls)
            if sel == "class":
                return obj
            if sel.startswith("init"):
                return s.mkobj(cls)
            if sel in ("buttonWithType:",):
                return s.mkobj("UIButton", type=a0)
            if sel in ("colorWithWhite:alpha:", "colorWithRed:green:blue:alpha:"):
                return s.mkobj("UIColor", alpha=a1 if a1 is not None else None)
            if sel in ("whiteColor", "blackColor", "clearColor", "labelColor", "systemBlueColor"):
                return s.mkobj("UIColor", name=sel)
            if sel == "generalPasteboard":
                if "pasteboard" not in SINGLE:
                    SINGLE["pasteboard"] = s.mkobj("UIPasteboard")
                return SINGLE["pasteboard"]
            if sel in ("currentLocale", "autoupdatingCurrentLocale", "systemLocale"):
                return s.mkobj("NSLocale")
            if sel == "standardUserDefaults":
                return s.mkobj("NSUserDefaults")
            if sel in ("sharedMenuController",):
                if "menu" not in SINGLE:
                    SINGLE["menu"] = s.mkobj("UIMenuController")
                return SINGLE["menu"]
            if sel in ("constraintWithItem:attribute:relatedBy:toItem:attribute:multiplier:constant:",
                       "constraintEqualToConstant:"):
                return s.mkobj("NSLayoutConstraint")
            if sel in ("sharedApplication",):
                return s.mkobj("UIApplication")
            if sel in ("defaultCenter", "mainQueue", "mainRunLoop"):
                return s.mkobj(cls)
            return s.mkobj(cls)

        # ---- 实例方法 ----
        props = INST.get(obj, {}).get("props", {}) if obj in INST else {}
        P = PRESET

        if sel.startswith("set") and len(sel) > 3 and sel[3].isupper():
            key = sel[3].lower() + sel[4:].split(":")[0]
            props[key] = a0
            if sel == "setTitle:forState:":
                props["title"] = s.rd_str(a0)
                props["titleState"] = a1
            if sel == "setImage:forState:":
                props["image"] = a0
            if sel == "setString:":
                props["text"] = s.rd_str(a0)
            return obj

        if sel in ("addTarget:action:forControlEvents:",):
            tgt = a0
            act = s.rd_str(a1) or (INST.get(a1, {}).get("props", {}).get("text"))
            props.setdefault("targets", []).append({"target": tgt, "action": act, "events": a2,
                                                    "targetCls": s.cls_of(tgt)})
            return None
        if sel in ("addSubview:", "addArrangedSubview:", "insertArrangedSubview:atIndex:"):
            props.setdefault("children", []).append(a0)
            return None
        if sel in ("sendActionsForControlEvents:",):
            props.setdefault("sent", []).append(a0)
            return None
        if sel in ("becomeFirstResponder", "resignFirstResponder", "reloadInputViews"):
            return 1
        if sel in ("activateConstraints:", "addConstraints:", "removeFromSuperview", "sizeToFit",
                   "layoutIfNeeded", "setNeedsLayout", "layoutSubviews", "prepare",
                   "impactOccurred", "undo", "redo", "beginUndoGrouping", "endUndoGrouping",
                   "deleteBackward", "selectAll:", "paste:", "copy:", "cut:", "setMenuVisible:",
                   "setMenuVisible:animated:", "animateWithDuration:animations:completion:",
                   "removeTarget:action:forControlEvents:", "invalidate", "dealloc"):
            if sel in ("undo", "redo", "paste:", "selectAll:", "deleteBackward", "impactOccurred",
                       "setMenuVisible:", "setMenuVisible:animated:"):
                s.events.append({"imp": "SEM", "act": sel, "objCls": cls})
            return None
        if sel.startswith("impactOccurred"):
            s.events.append({"imp": "SEM", "act": sel, "objCls": cls})
            return None

        # 布尔
        if sel in ("canUndo", "canRedo", "hasStrings", "isFirstResponder", "isEqualToString:",
                   "respondsToSelector:", "isHighlighted", "isEnabled", "isHidden"):
            if sel == "canUndo":
                return P.get("canUndo", 1)
            if sel == "canRedo":
                return P.get("canRedo", 0)
            if sel == "hasStrings":
                return 1 if P.get("paste") else 0
            if sel == "isEqualToString:":
                return 1 if INST.get(obj, {}).get("props", {}).get("text") == s.rd_str(a0) else 0
            return 1

        # 具体返回
        if sel in ("string",):
            return s.str_obj(P.get("paste")) if P.get("paste") else 0
        if sel in ("selectedText",):
            return s.str_obj(P.get("selection")) if P.get("selection") else 0
        if sel in ("text", "title", "accessibilityLabel"):
            if "title" in props:
                return s.str_obj(props["title"])
            return s.str_obj(P.get("title", ""))
        if sel == "titleForState:":
            return s.str_obj(props.get("title", ""))
        if sel in ("selectedTextRange", "textRange"):
            return s.mkobj("UITextRange")
        if sel in ("preferredLanguages", "languages"):
            return s.mkobj("NSArray", items=[P.get("lang", "zh-Hans-CN")])
        if sel == "firstObject" or sel == "anyObject":
            itm = INST.get(obj, {}).get("props", {}).get("items")
            if itm:
                return s.str_obj(itm[0])
            return s.str_obj(P.get("lang", "zh-Hans-CN"))
        if sel in ("count", "length", "integerValue"):
            t = INST.get(obj, {}).get("props", {}).get("text")
            if isinstance(t, str):
                return len(t)
            return 1 if INST.get(obj, {}).get("props", {}).get("items") else 0
        if sel in ("orientation", "interfaceOrientation"):
            return P.get("orient", 1)
        if sel in ("lightKeyboard", "isLightKeyboard"):
            return P.get("light", 1)
        if sel in ("rightDockItem", "leftDockItem"):
            k = "ri" if sel.startswith("right") else "li"
            if k not in SINGLE:
                SINGLE[k] = s.mkobj("UIKeyboardDockItem")
            return SINGLE[k]
        if sel in ("oneButton", "twoButton", "threeButton"):
            return ASSOC.get((obj, sel))
        if sel in ("undoManager", "inputDelegate", "delegate"):
            return s.mkobj("NSObject")
        if sel in ("superview", "window", "layer", "view", "keyboard", "textInputTraits",
                   "heightAnchor", "widthAnchor", "topAnchor", "bottomAnchor", "leadingAnchor",
                   "trailingAnchor", "centerXAnchor", "centerYAnchor", "titleLabel", "imageView",
                   "contentView", "superview"):
            return s.mkobj("NSObject", role=sel)
        if sel in ("frame", "bounds", "center", "intrinsicContentSize", "contentRectForBounds:",
                   "alignmentRectForFrame:"):
            if a0 and 0x30000000 <= a0 < 0x30400000:
                s.uc.mem_write(a0, b"\x00" * 0x30)
            return 0
        if sel in ("height", "width", "tag", "hash", "style", "axis", "firstBaselineOffsetFromTop"):
            return props.get("tag", 0) if sel == "tag" else 0
        # 默认：对象方法返回一个新的哑对象，保持链式调用不炸
        return s.mkobj(cls or "NSObject", role=sel)

    # ---- 导入调用 ----
    def call_imp(s, nm, x):
        uc = s.uc
        ev = {"imp": nm}
        for i, k in enumerate(("x0", "x1", "x2", "x3", "x4", "x5", "x6", "x7")):
            if i < len(x):
                ev[k] = x[i]
                t = any_str(uc, x[i])
                if t and len(t) >= 1:
                    ev[k + "_s"] = t
        r = 0
        if nm == "_objc_msgSend":
            obj, selp = x[0], x[1]
            sel = any_str(uc, selp) or INST.get(selp, {}).get("props", {}).get("text") or hex(selp)
            ev["sel"] = sel
            ev["cls"] = s.cls_of(obj) or ("?" + hex(obj))
            for i, k in enumerate(("a0", "a1", "a2", "a3")):
                if 2 + i < len(x):
                    ev[k] = x[2 + i]
                    t = any_str(uc, x[2 + i])
                    if t and len(t) >= 1:
                        ev[k + "_s"] = t
                    c = s.cls_of(x[2 + i])
                    if c:
                        ev[k + "_cls"] = c
            r = s.msg(obj, sel, x[2] if len(x) > 2 else None, x[3] if len(x) > 3 else None,
                      x[4] if len(x) > 4 else None, x[5] if len(x) > 5 else None) or 0
        elif nm == "_objc_getClass":
            n = any_str(uc, x[0]) or "?"
            ev["name"] = n
            r = class_ptr(n)
        elif nm == "_sel_registerName":
            n = any_str(uc, x[0]) or ""
            ev["name"] = n
            r = s.mkdata("SEL", n)
        elif nm == "_NSStringFromClass":
            c = s.cls_of(x[0]) or "?"
            ev["name"] = c
            r = s.str_obj(c)
        elif nm in ("_objc_alloc", "_objc_alloc_init"):
            c = s.cls_of(x[0]) or "NSObject"
            r = s.mkobj(c)
        elif nm in ("_objc_retain", "_objc_retainAutoreleaseReturnValue",
                    "_objc_retainAutoreleasedReturnValue", "_objc_autoreleaseReturnValue",
                    "_objc_opt_class"):
            if nm == "_objc_opt_class":
                r = class_ptr(s.cls_of(x[0]) or "NSObject")
            else:
                r = x[0]
        elif nm in ("_objc_release", "_objc_storeStrong"):
            if nm == "_objc_storeStrong" and x[0]:
                try:
                    uc.mem_write(x[0], struct.pack("<Q", x[1]))
                except Exception:
                    pass
            r = 0
        elif nm == "_objc_setAssociatedObject":
            ASSOC[(x[0], s.rd_str(x[1]) or hex(x[1]))] = x[2]
            ev["key"] = s.rd_str(x[1]) or hex(x[1])
            r = 0
        elif nm == "_objc_getAssociatedObject":
            k = s.rd_str(x[1]) or hex(x[1])
            ev["key"] = k
            r = ASSOC.get((x[0], k), 0) or 0
        elif nm == "_objc_opt_respondsToSelector":
            r = 1
        elif nm == "_class_addMethod":
            sel = any_str(uc, x[1]) or (INST.get(x[1], {}).get("props", {}).get("value")) or hex(x[1])
            ev["cls"] = s.cls_of(x[0])
            ev["sel"] = sel
            ev["imp"] = hex(x[2])
            r = 1
        elif nm == "_class_addProperty":
            ev["cls"] = s.cls_of(x[0])
            ev["name"] = any_str(uc, x[1])
            r = 1
        elif nm == "_MSHookMessageEx":
            ev["cls"] = s.cls_of(x[0])
            ev["sel"] = any_str(uc, x[1]) or hex(x[1])
            ev["imp"] = hex(x[2])
            r = 0
        elif nm == "_snprintf":
            fmt = any_str(uc, x[2]) or ""
            args = x[3:]
            out = fmt
            try:
                out = fmt % tuple((any_str(uc, a) or INST.get(a, {}).get("props", {}).get("value") or hex(a)) for a in args[:4])
            except Exception:
                pass
            ev["snprintf"] = out
            if x[0]:
                try:
                    uc.mem_write(x[0], out.encode() + b"\x00")
                except Exception:
                    pass
            r = len(out)
        elif nm == "_strlen":
            t = cstr_at(uc, x[0]) or ""
            r = len(t)
        elif nm == "_memcpy":
            try:
                d = bytes(uc.mem_read(x[1], x[2]))
                uc.mem_write(x[0], d)
            except Exception:
                pass
            r = x[0]
        elif nm == "___stack_chk_guard":
            r = 0x4000000000000000
        elif nm == "___stack_chk_fail":
            ev["FATAL"] = "stack_chk_fail"
            s.events.append(ev)
            s.stop = True
            return 0
        elif nm == "___chkstk_darwin":
            r = 0
        elif nm == "__Unwind_Resume":
            s.stop = True
        elif nm.startswith("_OBJC_CLASS_$"):
            r = class_ptr(nm[len("_OBJC_CLASS_$"):])
        s.events.append(ev)
        return r

    def run(s, start, args=None, dargs=None, maxinst=200000, name=""):
        uc = s.uc
        # 初始化常见寄存器
        uc.reg_write(UC_ARM64_REG_SP, 0x70F00000)
        uc.reg_write(UC_ARM64_REG_X29, 0x70F00000)
        uc.reg_write(UC_ARM64_REG_LR, 0x7FF00000)
        REGL = [UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3,
                UC_ARM64_REG_X4, UC_ARM64_REG_X5, UC_ARM64_REG_X6, UC_ARM64_REG_X7]
        for i, v in enumerate(args or []):
            uc.reg_write(REGL[i], v)
        if dargs:
            for i, v in enumerate(dargs):
                uc.reg_write(UC_ARM64_REG_D0 + i, struct.unpack("<Q", struct.pack("<d", float(v)))[0])
        s.cur = name
        dec = {}

        def hook(uc, address, size_, user):
            s.insts += 1
            if s.insts > maxinst:
                s.stop = True
                return
            if address == 0x7FF00000 or s.stop:
                uc.emu_stop(); return
            if FAKE_BASE <= address < FAKE_BASE + 0x200000:
                o = (address - FAKE_BASE) // 0x1000
                nm = IMPORTS[o] if o < len(IMPORTS) else "?"
                nm = FAKE2NAME.get(address, nm)
                x = [uc.reg_read(r) for r in REGL]
                r = s.call_imp(nm, x)
                s.events[-1]["at"] = hex(uc.reg_read(UC_ARM64_REG_LR) - 4)
                uc.reg_write(UC_ARM64_REG_X0, r & 0xFFFFFFFFFFFFFFFF)
                uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR) & 0xFFFFFFFF)
                return
            s.execset.add(address)
            if getattr(s, 'dbg', None) is not None:
                s.dbg.append(address)
            code = bytes(uc.mem_read(address, 4))
            ins = list(Cs(CS_ARCH_ARM64, CS_MODE_ARM).disasm(code, address))
            if not ins:
                return
            ins = ins[0]
            mn, ops = ins.mnemonic, ins.op_str
            if mn.startswith("pac") or mn.startswith("aut"):
                uc.reg_write(UC_ARM64_REG_PC, address + 4); return
            if mn in ("braa", "brab", "braaz", "brabz", "blraa", "blrab", "blraaz", "blrabz"):
                reg = ops.split(",")[0].strip()
                R = {"x0": UC_ARM64_REG_X0, "x1": UC_ARM64_REG_X1, "x2": UC_ARM64_REG_X2,
                     "x3": UC_ARM64_REG_X3, "x8": UC_ARM64_REG_X8, "x9": UC_ARM64_REG_X9,
                     "x16": UC_ARM64_REG_X16, "x17": UC_ARM64_REG_X17}[reg]
                t = uc.reg_read(R) & 0xFFFFFFFF
                is_call = mn.startswith("bl")          # blraaz = 带链接的间接调用
                if is_call:
                    uc.reg_write(UC_ARM64_REG_LR, address + 4)
                if FAKE_BASE <= t < FAKE_BASE + 0x200000:
                    uc.reg_write(UC_ARM64_REG_PC, t); return
                if 0 < t < 0x80000:
                    uc.reg_write(UC_ARM64_REG_PC, t); return
                # t 为 0 = 调 %orig 但该 hook 未安装（本仿真未真装 hook）：当作立即返回
                s.events.append({"imp": "ORIG", "at": hex(address), "tgt": hex(t),
                                 "x0": uc.reg_read(UC_ARM64_REG_X0),
                                 "x1": uc.reg_read(UC_ARM64_REG_X1),
                                 "x2": uc.reg_read(UC_ARM64_REG_X2)})
                uc.reg_write(UC_ARM64_REG_PC, address + 4 if is_call
                             else uc.reg_read(UC_ARM64_REG_LR) & 0xFFFFFFFF); return
            if mn in ("br",):
                reg = ops.strip()
                R = {"x0": UC_ARM64_REG_X0, "x8": UC_ARM64_REG_X8, "x9": UC_ARM64_REG_X9,
                     "x16": UC_ARM64_REG_X16, "x17": UC_ARM64_REG_X17}.get(reg)
                if R:
                    t = uc.reg_read(R) & 0xFFFFFFFF
                    uc.reg_write(UC_ARM64_REG_PC, t); return
                return
            if mn == "blr":
                reg = ops.strip()
                R = {"x0": UC_ARM64_REG_X0, "x8": UC_ARM64_REG_X8, "x9": UC_ARM64_REG_X9,
                     "x16": UC_ARM64_REG_X16, "x17": UC_ARM64_REG_X17}.get(reg)
                uc.reg_write(UC_ARM64_REG_LR, address + 4)
                if R:
                    t = uc.reg_read(R) & 0xFFFFFFFF
                    if t == 0x7FF00000:
                        uc.emu_stop(); return
                    uc.reg_write(UC_ARM64_REG_PC, t); return
                return
            if mn == "bl":
                uc.reg_write(UC_ARM64_REG_LR, address + 4)
                return
            if mn in ("ret", "retaa", "retab"):
                uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR) & 0xFFFFFFFF); return
        uc.hook_add(UC_HOOK_CODE, hook)
        err = None
        try:
            uc.emu_start(start, 0, count=maxinst)
        except UcError as e:
            err = "%s @0x%x" % (e, uc.reg_read(UC_ARM64_REG_PC))
        return {"name": name, "err": err, "insts": s.insts, "events": s.events,
                "exec": s.execset}
