import sys, json, struct
sys.path.insert(0,"/home/user/Doubao/chats/38462975344260610/work/emu")
import emu3
from emu3 import *

ENTRIES=[0x7b28,0xc1fc,0xc3d0,0x69d4,0x6d48,0x6f5c,0x7290,0x761c,0x791c,0xcf10,
         0x1b1dc,0x20b9c,0x28d4c,0x2c220,0x32c88,0x3442c,0x36118]

def build_B(src,dst):
    off=(dst-src)//4
    assert -0x2000000<=off<0x2000000
    return struct.pack("<I",0x14000000 | (off & 0x3FFFFFF))

def collect(entries, rounds=6, verbose=True):
    global mem
    edges={}
    for r in range(rounds):
        new=0
        for e in entries:
            uc,calls,blocks,ext,err,pc=emu3.emulate(e,maxinst=300000)
            for site,tgt,mn in blocks:
                if tgt>=0x80000 or tgt==0: continue
                if not mn.startswith("bra"): continue
                if site not in edges:
                    edges[site]=tgt; new+=1
        if verbose: print(f"round {r}: edges={len(edges)} new={new}")
        if new==0: break
        # apply patches into mem for next round
        for site,tgt in edges.items():
            mem[site:site+4]=build_B(site,tgt)
        emu3.mem=mem
        emu3.dec.clear()
    return edges

if __name__=="__main__":
    edges=collect(ENTRIES)
    print("total edges",len(edges))
    json.dump({hex(k):v for k,v in edges.items()},open("/home/user/Doubao/chats/38462975344260610/work/emu/cfg_edges.json","w"),indent=1)
    open("/home/user/Doubao/chats/38462975344260610/work/bin/ActionBarReborn_arm64e_patched","wb").write(bytes(mem[:0x7d000]))
