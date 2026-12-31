import sys, json, os
sys.path.insert(0,"/home/user/Doubao/chats/38462975344260610/work/emu")
import emu3
from emu3 import *

SEL_BASE=0x54000
def selname(slot):
    raw=struct.unpack("<Q",open(PATH,"rb").read()[0:0] or b"\0"*8)[0] if False else None
    return None

def load_sel_table():
    # selref -> selector string
    va,ln=secinfo["__objc_selrefs"]
    # original raw values
    raw_bytes=bytearray()
    for s in bin_.sections:
        if s.name=="__objc_selrefs": raw_bytes=bytearray(s.content)
    tbl={}
    for i in range(0,len(raw_bytes),8):
        raw=struct.unpack("<Q",raw_bytes[i:i+8])[0]
        tgt=raw & 0xFFFFFFFF
        s=None
        if 0x426c8<=tgt<0x426c8+1378:
            d=bytes([x for x in bin_.get_section("__objc_methname").content][tgt-0x426c8:])
            s=d.split(b"\x00")[0].decode()
        tbl[va+i]=s
    return tbl

SELT=load_sel_table()
STR={0x42c2a+i:None for i in range(0)}
def gstr(v):
    if 0<v<0x80000:
        for s in bin_.sections:
            va=s.virtual_address; d=bytes(s.content)
            if va<=v<va+len(d):
                x=d[v-va:].split(b"\x00")[0]
                try: t=x.decode("utf-8")
                except: return None
                if t and all(c.isprintable() or ord(c)>0x2000 for c in t): return t
    return None

def analyse(start, name, outdir="/home/user/Doubao/chats/38462975344260610/work/emu/funcs"):
    os.makedirs(outdir,exist_ok=True)
    tr=[]
    uc,calls,blocks,ext,err,pc=emulate(start,trace=tr)
    sels=[]
    for a,mn,ops in tr:
        if mn=="add" and ops.startswith("x"):
            parts=[p.strip() for p in ops.split(",")]
            if len(parts)==3 and parts[2].startswith("#0x"):
                base=int(parts[2][1:],16)
                slot=0x54000+base
                if slot in SELT and SELT[slot]: sels.append(SELT[slot])
    txt=f"# FUNC {name} @ {hex(start)}  err={err} insts={len(tr)}\n"
    txt+="# selectors referenced: "+", ".join(sorted(set(sels)))+"\n"
    txt+="# imports called: "+", ".join(c[0]+("("+c[1]+")" if c[1] else "") for c in calls)+"\n"
    txt+="# unresolved indirect calls: "+", ".join(hex(e[3]) for e in ext)+"\n\n"
    for a,mn,ops in tr:
        txt+=f"{hex(a)}  {mn} {ops}\n"
    open(f"{outdir}/{name}_{start:x}.asm","w").write(txt)
    return txt.split("\n\n")[0], len(tr)

if __name__=="__main__":
    targets={"c1fc":"UndoManager_beginUndoGrouping","c3d0":"UIKeyboard_setOrientation",
             "69d4":"get_oneButton","6d48":"set_oneButton","6f5c":"get_twoButton","7290":"set_twoButton",
             "761c":"get_threeButton","791c":"set_threeButton","cf10":"DockView_initWithFrame",
             "1b1dc":"onePressed","20b9c":"twoPressed","28d4c":"threePressed",
             "2c220":"_configureDockItem","32c88":"_dockItemButtonWasTapped","3442c":"setRightDockItem",
             "36118":"dealloc"}
    for k,v in targets.items():
        head,n=analyse(int(k,16),v)
        print(head)
