import sys, json
sys.path.insert(0,"/home/user/Doubao/chats/38462975344260610/work/emu")
from emu3 import *

def strings_of(uc,v):
    out=None
    if v and 0<v<0x80000:
        s=cstr(uc,v,160)
        if s and len(s)>=2: out=s
    return out

def run_one(start, maxinst=200000):
    uc=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
    P=0x1000
    uc.mem_map(0,((0x80000+P-1)//P)*P); uc.mem_write(0,bytes(mem[:((0x80000+P-1)//P)*P]))
    uc.mem_map(0x70000000,0x400000); uc.mem_map(0x20000000,0x400000); uc.mem_map(0x30000000,0x100000)
    uc.reg_write(UC_ARM64_REG_SP,0x70200000); uc.reg_write(UC_ARM64_REG_X29,0x70200000)
    uc.reg_write(UC_ARM64_REG_LR,0xdead0000)   # return sentinel
    ev=[]
    def hook(uc,address,size_,user):
        if address==0xdead0000:
            uc.emu_stop(); return
        if FAKE_BASE<=address<FAKE_BASE+0x400000:
            o=(address-FAKE_BASE)//0x1000; nm=imports[o] if o<len(imports) else "?"
            regs={k:uc.reg_read(REG[k]) for k in ("x0","x1","x2","x3","x8")}
            rec={"imp":nm,"regs":regs,"lr":uc.reg_read(UC_ARM64_REG_LR)}
            rec["str"]={k:strings_of(uc,v) for k,v in regs.items()}
            ev.append(rec)
            uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_LR)&0xFFFFFFFF); return
        if address in dec: mn,ops=dec[address]
        else:
            ins=list(md.disasm(bytes(uc.mem_read(address,4)),address))
            if not ins: return
            mn,ops=ins[0].mnemonic,ins[0].op_str; dec[address]=(mn,ops)
        if mn.startswith("pac") or mn.startswith("aut"):
            uc.reg_write(UC_ARM64_REG_PC,address+4); return
        if mn.startswith("bra") or mn.startswith("blr"):
            r=ops.split(",")[0].strip(); reg=REG.get(r)
            if reg is None: return
            t=uc.reg_read(reg)&0xFFFFFFFF
            if mn.startswith("blr"): uc.reg_write(UC_ARM64_REG_LR,address+4)
            uc.reg_write(UC_ARM64_REG_PC,t); return
        if mn.startswith("ret"):
            uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_LR)&0xFFFFFFFF); return
    uc.hook_add(UC_HOOK_CODE,hook)
    err=None
    try: uc.emu_start(start,0,count=maxinst)
    except UcError as e: err=str(e)
    return ev,err

if __name__=="__main__":
    targets=[int(x,16) for x in sys.argv[1:]]
    allout={}
    for t in targets:
        ev,err=run_one(t)
        allout[hex(t)]={"err":err,"events":ev}
        print(f"=== FUNC {hex(t)}  err={err}  events={len(ev)}")
        for r in ev[:200]:
            line="   "+r["imp"]
            for k in ("x0","x1","x2","x3"):
                s=r["str"].get(k)
                if s: line+=f'  {k}="{s}"'
                elif r["regs"][k]: line+=f"  {k}={hex(r['regs'][k])}"
            print(line)
    json.dump(allout,open("/home/user/Doubao/chats/38462975344260610/work/emu/imps_trace.json","w"),indent=1)
