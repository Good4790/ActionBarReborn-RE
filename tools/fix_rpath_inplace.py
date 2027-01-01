#!/usr/bin/env python3
"""把 dylib 里 @loader_path/.jbroot/... 的 rpath 就地改成纯相对路径 @loader_path/../../../
（不新增 load command，因此对新格式/链式修复的 Mach-O 也安全）。
在 roothide 上 .jbroot 软链不一定存在，而 DynamicLibraries 往上三级就是 jbroot，
所以 ../../../Library/Frameworks、../../../usr/lib 在 rootless(/var/jb) 与 roothide 都成立。"""
import struct, sys
LC_RPATH = 0x8000001C

def patch(path):
    data = bytearray(open(path, "rb").read())
    magic, _, _, _, ncmds, _, _, _ = struct.unpack_from("<IiiIIIII", data, 0)
    if magic not in (0xfeedfacf, 0xfeedface):
        raise SystemExit("not thin mach-o")
    off = 32 if magic == 0xfeedfacf else 28
    hits = 0
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", data, off)
        if cmd == LC_RPATH:
            so = struct.unpack_from("<I", data, off + 8)[0]
            old = bytes(data[off + so: off + cmdsize]).split(b"\x00")[0].decode()
            if ".jbroot" in old:
                tail = old.split(".jbroot", 1)[1]            # /Library/Frameworks | /usr/lib
                new = "@loader_path/../../.." + tail
                raw = new.encode() + b"\x00"
                if len(raw) <= cmdsize - so:
                    data[off + so: off + cmdsize] = raw + b"\x00" * (cmdsize - so - len(raw))
                    hits += 1
                    print("  rpath:", old, "->", new)
                else:
                    print("  skip(too long):", old)
        off += cmdsize
    open(path, "wb").write(bytes(data))
    return hits

if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(p, "rewritten=%d" % patch(p))
