#!/usr/bin/env python3
"""把 dylib 里指向 CydiaSubstrate 的依赖改成 @rpath 形式，并降为 LC_LOAD_WEAK_DYLIB。
用就地改写字符串 + 保留 cmdsize 的方式，不改 load command 数量，避免 llvm-install-name-tool
在含 LC_DYLD_CHAINED_FIXUPS 的新格式上直接报错。"""
import struct, sys

NEW = b"@rpath/CydiaSubstrate.framework/CydiaSubstrate\x00"

def patch(path):
    data = bytearray(open(path, "rb").read())
    magic, _, _, _, ncmds, _, _, _ = struct.unpack_from("<IiiIIIII", data, 0)
    if magic not in (0xfeedfacf, 0xfeedface):
        raise SystemExit("not thin mach-o")
    off = 32 if magic == 0xfeedfacf else 28
    hits = 0
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", data, off)
        if cmd in (0xC, 0x80000018):
            so = struct.unpack_from("<I", data, off + 8)[0]
            name = bytes(data[off + so: off + cmdsize]).split(b"\x00")[0]
            if b"CydiaSubstrate" in name:
                if cmd == 0xC:
                    struct.pack_into("<I", data, off, 0x80000018)
                if len(NEW) <= len(name) + 1:
                    data[off + so: off + cmdsize] = NEW + b"\x00" * (cmdsize - so - len(NEW))
                hits += 1
                print("  ->", NEW.split(b"\x00")[0].decode(), "weak" if cmd == 0xC else "already-weak")
        off += cmdsize
    open(path, "wb").write(bytes(data))
    return hits

if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(p, "hits=%d" % patch(p))
