import lief, json, struct, sys
PATH="/home/user/Doubao/chats/38462975344260610/work/bin/ActionBarReborn_arm64e"
OUT="/home/user/Doubao/chats/38462975344260610/work/bin/ActionBarReborn_arm64e_patched"
b=lief.MachO.parse(PATH).at(0)
sections=[(s.virtual_address, s.offset, s.size) for s in b.sections]
def patches(edges, fn):
    for site,tgt in edges.items():
        site=int(site,16)
        off=None
        for va,fo,sz in sections:
            if va<=site<va+sz: off=fo+(site-va); break
        if off is None: continue
        d=(tgt-site)//4
        instr=0x14000000 | (d & 0x3FFFFFF)
        fn(off, instr)

data=bytearray(open(PATH,"rb").read())
edges=json.load(open("/home/user/Doubao/chats/38462975344260610/work/emu/cfg_edges.json"))
def do(off,instr):
    data[off:off+4]=struct.pack("<I",instr)
patches(edges,do)
open(OUT,"wb").write(bytes(data))
print("patched",len(edges),"sites ->",OUT)
