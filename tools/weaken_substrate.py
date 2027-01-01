#!/usr/bin/env python3
"""把 LC_LOAD_DYLIB 里的 CydiaSubstrate 依赖改成 LC_LOAD_WEAK_DYLIB（cmd 0xc -> 0x80000018）。
ElleKit 装了兼容软链时正常解析；没装时也不会让整个 dylib 加载失败拖垮宿主进程。"""
import struct, sys

def patch(path):
    data = bytearray(open(path, "rb").read())
    magic, cputype, cpusub, filetype, ncmds, sizeofcmds, flags, res = struct.unpack_from("<IiiIIIII", data, 0)
    if magic not in (0xfeedfacf, 0xfeedface):
        raise SystemExit("not a thin mach-o: %s" % path)
    off = 32 if magic == 0xfeedfacf else 28
    changed = 0
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", data, off)
        if cmd == 0xC:  # LC_LOAD_DYLIB
            str_off = struct.unpack_from("<I", data, off + 8)[0]
            s = bytes(data[off + str_off: off + cmdsize]).split(b"\x00")[0].decode("utf-8", "ignore")
            if "CydiaSubstrate" in s or "libsubstrate" in s or "libellekit" in s:
                struct.pack_into("<I", data, off, 0x80000018)  # LC_LOAD_WEAK_DYLIB
                changed += 1
                print("  weak: %s" % s)
        off += cmdsize
    open(path, "wb").write(data)
    return changed

if __name__ == "__main__":
    n = patch(sys.argv[1])
    if not n:
        print("  （未找到 CydiaSubstrate 依赖，保持原样）")
