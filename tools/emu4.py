import lief, struct, sys, json
from unicorn import *
from unicorn.arm64_const import *
from capstone import *

PATH=sys.argv[1] if len(sys.argv)>1 and sys.argv[1].endswith("ed") else "/home/user/Doubao/chats/38462975344260610/work/bin/ActionBarReborn_arm64e_patched"
bin_=lief.MachO.parse(PATH).at(0)
imports=[s.name for s in bin_.imported_symbols]
mem=bytearray(0x80000); secinfo={}
for s in bin_.sections:
    va=s.virtual_address; c=bytes(s.content); mem[va:va+len(c)]=c; secinfo[s.name]=(va,len(c))
FAKE_BASE=0x20000000
def fake(o): return FAKE_BASE+o*0x1000
def patch_slots(va,ln):
    for i in range(0,ln,8):
        raw=struct.unpack("<Q",mem[va+i:va+i+8])[0]
        if raw==0: continue
        if raw & (1<<62): val=fake(raw & 0xFFFF)
        else: val=raw & 0xFFFFFFFF if (raw>>63)&1 else raw & 0x7FFFFFFFFFF
        mem[va+i:va+i+8]=struct.pack("<Q",val)
for nm in ["__auth_got","__got","__auth_ptr","__objc_selrefs","__objc_classrefs","__objc_arraydata","__objc_dictobj"]:
    if nm in secinfo: patch_slots(*secinfo[nm])
for va,ln in [(0x500e0,144),(0x50170,384)]: patch_slots(va,ln)
dva,dln=secinfo["__data"]
for i in range(0,dln,8):
    raw=struct.unpack("<Q",mem[dva+i:dva+i+8])[0]
    if raw and (raw>>63)&1 and not (raw>>62)&1:
        t=raw&0xFFFFFFFF
        if t<0x80000: mem[dva+i:dva+i+8]=struct.pack("<Q",t)

md=Cs(CS_ARCH_ARM64, CS_MODE_ARM|CS_MODE_LITTLE_ENDIAN)
ALL=Cs(CS_ARCH_ARM64, CS_MODE_ARM|CS_MODE_LITTLE_ENDIAN)
dec={}
REG={"x0":UC_ARM64_REG_X0,"x1":UC_ARM64_REG_X1,"x2":UC_ARM64_REG_X2,"x3":UC_ARM64_REG_X3,"x4":UC_ARM64_REG_X4,
     "x8":UC_ARM64_REG_X8,"x9":UC_ARM64_REG_X9,"x16":UC_ARM64_REG_X16,"x17":UC_ARM64_REG_X17,
     "x30":UC_ARM64_REG_LR,"lr":UC_ARM64_REG_LR}
CFS=0x50170
def cfstr(uc,p):
    # p may be a CFString object pointer in __cfstring or an NSString literal
    if not p: return None
    if CFS<=p<CFS+384:
        flags=struct.unpack("<Q",bytes(uc.mem_read(p+8,8)))[0]
        ptr=struct.unpack("<Q",bytes(uc.mem_read(p+16,8)))[0]&0xFFFFFFFFF
        n=struct.unpack("<Q",bytes(uc.mem_read(p+24,8)))[0]
        try: d=bytes(uc.mem_read(ptr,n*2 if (flags&0x10) else n))
        except: return None
        return d.decode("utf-16-le" if (flags&0x10) else "utf-8","replace")
    return None
def cstring(uc,p):
    if 0<p<0x80000:
        try: d=bytes(uc.mem_read(p,120))
        except: return None
        s=d.split(b"\x00")[0].decode("utf-8","replace")
        if s and all(c.isprintable() or ord(c)>0x2000 for c in s): return s
    return None

class Emu:
    def __init__(s):
        s.uc=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
        P=0x1000
        s.uc.mem_map(0,((0x80000+P-1)//P)*P); s.uc.mem_write(0,bytes(mem[:((0x80000+P-1)//P)*P]))
        s.uc.mem_map(0x70000000,0x1000000)
        s.uc.mem_map(0x20000000,0x200000)
        s.uc.mem_map(0x30000000,0x400000)
        s.heap=0x30100000
        s.events=[]
    def alloc(s,n=0x100):
        p=s.heap; s.heap+=0x100; return p
    def run(s,start,maxinst=20000,args=None):
        uc=s.uc
        uc.reg_write(UC_ARM64_REG_SP,0x70600000); uc.reg_write(UC_ARM64_REG_X29,0x70600000)
        uc.reg_write(UC_ARM64_REG_LR,0x7ff00000)
        if args:
            for i,v in enumerate(args): uc.reg_write([UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2,UC_ARM64_REG_X3][i],v)
        def hook(uc,address,size_,user):
            if address==0x7ff00000: uc.emu_stop(); return
            if FAKE_BASE<=address<FAKE_BASE+0x200000:
                o=(address-FAKE_BASE)//0x1000; nm=imports[o] if o<len(imports) else "?"
                r0,r1,r2,r3=[uc.reg_read(k) for k in (UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2,UC_ARM64_REG_X3)]
                ev={"imp":nm,"x0":r0,"x1":r1,"x2":r2,"x3":r3}
                for k,v in (("x0",r0),("x1",r1),("x2",r2),("x3",r3)):
                    t=cfstr(uc,v) or cstring(uc,v)
                    if t and len(t)>=1: ev[k+"_s"]=t
                # fake return: fresh object for alloc/init/messages
                if nm=="_objc_msgSend":
                    uc.reg_write(UC_ARM64_REG_X0, s.alloc())
                elif nm in ("_objc_alloc","_objc_alloc_init","_OBJC_CLASS_$_UIButton","_OBJC_CLASS_$_UIStackView",
                            "_OBJC_CLASS_$_UIView","_OBJC_CLASS_$_UIColor","_OBJC_CLASS_$_UIPasteboard",
                            "_OBJC_CLASS_$_NSLayoutConstraint","_OBJC_CLASS_$_UIImpactFeedbackGenerator",
                            "_objc_opt_class","_objc_getAssociatedObject","_objc_retain","_objc_retainAutoreleaseReturnValue",
                            "_objc_retainAutoreleasedReturnValue","_objc_autoreleaseReturnValue"):
                    uc.reg_write(UC_ARM64_REG_X0, s.alloc())
                s.events.append(ev)
                uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR)&0xFFFFFFFF); return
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
                if 0x3b750<=t<0x3bf00:
                    # indirect-call helper stub: jump through pointer in x0
                    th=uc.reg_read(UC_ARM64_REG_X0)&0xFFFFFFFF
                    if 0x69d4<=th<0x40cb0:
                        uc.reg_write(UC_ARM64_REG_PC,th); return
                    uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_LR)&0xFFFFFFFF); return
                if t==0 or (t>=0x80000 and not (FAKE_BASE<=t<FAKE_BASE+0x200000)):
                    s.events.append({"imp":"EXT","addr":address,"tgt":t})
                    uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_LR)&0xFFFFFFFF); return
                uc.reg_write(UC_ARM64_REG_PC,t); return
            if mn.startswith("ret"):
                uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_LR)&0xFFFFFFFF); return
        uc.hook_add(UC_HOOK_CODE,hook)
        err=None; pc=None
        try: uc.emu_start(start,0,count=maxinst)
        except UcError as e: err=str(e); pc=uc.reg_read(UC_ARM64_REG_PC)
        return s.events,err,pc
