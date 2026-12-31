"""run7.py —— 第三轮：专攻 _dockItemButtonWasTapped: 的 tag 分发与明文串
目标：①看 tag 是否真的影响控制流 ②把函数内联解密出来的 selector 明文 dump 出来
"""
import sys, json, re
sys.path.insert(0, "/home/user/Doubao/chats/38462975344260610/work/emu")
import emu5 as E

BASE = dict(light=1, orient=1, lang="zh-Hans-CN", isActive=1,
            canUndo=1, canRedo=0, paste="hello", selection="hello")

def printable(uc, start, size):
    out = []
    try:
        b = uc.mem_read(start, size)
    except Exception:
        return out
    # 找长度>=5 的可打印串
    cur = bytearray()
    base = start
    for i, c in enumerate(b):
        if 0x20 <= c < 0x7f:
            if not cur:
                base = start + i
            cur.append(c)
        else:
            if len(cur) >= 5:
                out.append((base, cur.decode()))
            cur = bytearray()
    if len(cur) >= 5:
        out.append((base, cur.decode()))
    return out

def run(tag, tagobj=True):
    e = E.Emu(dict(BASE))
    dock = e.mkobj("UIKeyboardDockView")
    item = e.mkobj("UIKeyboardDockItem")
    btn = e.mkobj("UIButton", tag=tag)
    E.INST[item]["props"]["button"] = btn      # 让 [item button] 返回带 tag 的按钮
    sel = e.mkdata("SEL", "_cmd")
    ev = e.mkobj("UIEvent")
    r = e.run(0x32c88, args=[dock, sel, item, ev], maxinst=20000, name="tapped_%d" % tag)
    seq = [(x.get("cls"), x.get("sel")) for x in r["events"] if x.get("imp") == "_objc_msgSend"]
    return r, seq, e

if __name__ == "__main__":
    res = {}
    for tag in (-1, 0, 1, 2, 3, 4, 5):
        r, seq, e = run(tag)
        res[tag] = dict(err=r["err"], insts=r["insts"], naddr=len(set(r["exec"])),
                        seq=seq[:40])
        if tag in (0, 1, 3):
            hits = printable(e.uc, 0x70F00000, 0x10000) + printable(e.uc, 0x30000000, 0x4000)
            res[tag]["strings"] = [s for _, s in hits]
    same = all(res[t]["naddr"] == res[0]["naddr"] for t in res)
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "strings"} for k, v in res.items()},
                     ensure_ascii=False, indent=1)[:3000])
    print("path identical across tags:", same)
    print("strings@tag1:", res[1].get("strings", [])[:60])
    json.dump(res, open("/home/user/Doubao/chats/38462975344260610/work/emu/run7.json", "w"),
              ensure_ascii=False, indent=1)
