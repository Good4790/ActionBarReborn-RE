import lief, struct, sys, json
from unicorn import *
from unicorn.arm64_const import *
from capstone import *

PATH="/home/user/Doubao/chats/38462975344260610/work/bin/ActionBarReborn_arm64e"
bin_=lief.MachO.parse(PATH).at(0)
imports=[s.name for s in bin_.imported_symbols]
mem=bytearray(0x80000)
secinfo={}
for s in bin_.sections:
    va=s.virtual_address; c=bytes(s.content); mem[va:va+len(c)]=c; secinfo[s.name]=(va,len(c))

FAKE_BASE=0x20000000
def fake(o): return FAKE_BASE+o*0x1000
def patch_slots(va,ln):
    for i in range(0,ln,8):
        raw=struct.unpack("<Q",mem[va+i:va+i+8])[0]
        if raw==0: continue
        if raw & (1<<62): val=fake(raw & 0xFFFF)
        else:
            val=raw & 0xFFFFFFFF if (raw>>63)&1 else raw & 0x7FFFFFFFFFF
        mem[va+i:va+i+8]=struct.pack("<Q",val)
for nm in ["__auth_got","__got","__auth_ptr","__objc_selrefs","__objc_classrefs","__objc_arraydata","__objc_dictobj"]:
    if nm in secinfo: patch_slots(*secinfo[nm])
for va,ln in [(0x500e0,144),(0x50170,384)]:
    patch_slots(va,ln)
dva,dln=secinfo["__data"]
for i in range(0,dln,8):
    raw=struct.unpack("<Q",mem[dva+i:dva+i+8])[0]
    if raw and (raw>>63)&1 and not (raw>>62)&1:
        t=raw & 0xFFFFFFFF
        if t<0x80000: mem[dva+i:dva+i+8]=struct.pack("<Q",t)

md=Cs(CS_ARCH_ARM64, CS_MODE_ARM|CS_MODE_LITTLE_ENDIAN)
dec={}
REG={"x0":UC_ARM64_REG_X0,"x1":UC_ARM64_REG_X1,"x2":UC_ARM64_REG_X2,"x3":UC_ARM64_REG_X3,"x8":UC_ARM64_REG_X8,
     "x9":UC_ARM64_REG_X9,"x10":UC_ARM64_REG_X10,"x16":UC_ARM64_REG_X16,"x17":UC_ARM64_REG_X17,
     "x30":UC_ARM64_REG_LR,"lr":UC_ARM64_REG_LR}
def cstr(uc,p,n=100):
    if not p: return None
    try: d=bytes(uc.mem_read(p,n))
    except Exception: return None
    return d.split(b"\x00")[0].decode("utf-8","replace")

def emulate(start,maxinst=500000,trace=None):
    uc=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
    P=0x1000
    uc.mem_map(0,((0x80000+P-1)//P)*P); uc.mem_write(0,bytes(mem[:((0x80000+P-1)//P)*P]))
    uc.mem_map(0x70000000,0x400000); uc.mem_map(0x20000000,0x400000); uc.mem_map(0x30000000,0x100000)
    uc.reg_write(UC_ARM64_REG_SP,0x70200000); uc.reg_write(UC_ARM64_REG_X29,0x70200000)
    calls=[]; blocks=[]; ext=[]; trace=trace if trace is not None else []
    def hook(uc,address,size_,user):
        if FAKE_BASE<=address<FAKE_BASE+0x400000:
            o=(address-FAKE_BASE)//0x1000; nm=imports[o] if o<len(imports) else "?"
            sel=cstr(uc,uc.reg_read(UC_ARM64_REG_X1)) if nm=="_objc_msgSend" else None
            calls.append((nm,sel))
            uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_LR)&0xFFFFFFFF); return
        if address in dec: mn,ops=dec[address]
        else:
            ins=list(md.disasm(bytes(uc.mem_read(address,4)),address))
            if not ins: return
            mn,ops=ins[0].mnemonic,ins[0].op_str; dec[address]=(mn,ops)
        if trace is not None and len(trace)<4000: trace.append((address,mn,ops))
        if mn.startswith("pac") or mn.startswith("aut"):
            uc.reg_write(UC_ARM64_REG_PC,address+4); return
        if mn.startswith("bra") or mn.startswith("blr"):
            r=ops.split(",")[0].strip()
            reg=REG.get(r)
            if reg is None: return
            tgt=uc.reg_read(reg)&0xFFFFFFFF
            if mn.startswith("blr"): uc.reg_write(UC_ARM64_REG_LR,address+4)
            if tgt==0 or (tgt>=0x80000 and not (FAKE_BASE<=tgt<FAKE_BASE+0x400000)):
                ext.append((address,mn,ops,tgt))
                uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_LR)&0xFFFFFFFF); return
            blocks.append((address,tgt,mn))
            uc.reg_write(UC_ARM64_REG_PC,tgt); return
        if mn.startswith("ret"):
            uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_LR)&0xFFFFFFFF); return
    uc.hook_add(UC_HOOK_CODE,hook)
    err=None;pc=None
    try: uc.emu_start(start,0,count=maxinst)
    except UcError as e: err=str(e); pc=uc.reg_read(UC_ARM64_REG_PC)
    return uc,calls,blocks,ext,err,pc

if __name__=="__main__":
    start=int(sys.argv[1],16)
    tr=[]
    uc,calls,blocks,ext,err,pc=emulate(start,trace=tr)
    print("ERR:",err,"PC:",hex(pc) if pc else None,"calls:",len(calls),"branchs:",len(blocks),"insts:",len(tr))
    print("--- calls ---")
    for nm,sel in calls[:120]: print("  ",nm,sel or "")
    print("--- branch targets ---")
    print(sorted(set(b[1] for b in blocks))[:40])
