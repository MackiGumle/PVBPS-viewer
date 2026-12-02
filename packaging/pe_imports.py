"""Lists the DLLs a Windows executable imports; with --forbid PREFIX, fails if one matches.
Used by build.ps1 to prove mft-tree.exe doesn't need the Visual C++ runtime.

    python pe_imports.py mft-tree.exe --forbid vcruntime --forbid msvcp
"""

import argparse
import struct
import sys


def imports(path: str) -> list[str]:
    d = open(path, "rb").read()
    pe = struct.unpack_from("<I", d, 0x3C)[0]
    if d[pe:pe + 4] != b"PE\0\0":
        raise ValueError(f"{path}: not a PE file")
    nsec, optsz = struct.unpack_from("<H", d, pe + 6)[0], struct.unpack_from("<H", d, pe + 20)[0]
    opt = pe + 24
    magic = struct.unpack_from("<H", d, opt)[0]
    dirs = opt + (112 if magic == 0x20B else 96)        # PE32+ or PE32
    rva = struct.unpack_from("<I", d, dirs + 8)[0]       # data directory 1: imports
    secs = [struct.unpack_from("<IIII", d, opt + optsz + 40 * i + 8) for i in range(nsec)]

    def off(r: int) -> int:
        for vsize, va, rsize, raw in secs:
            if va <= r < va + max(vsize, rsize):
                return r - va + raw
        raise ValueError(f"RVA {r:#x} outside every section")

    names, p = [], off(rva)
    while (name_rva := struct.unpack_from("<I", d, p + 12)[0]) != 0:
        o = off(name_rva)
        names.append(d[o:d.index(b"\0", o)].decode("ascii"))
        p += 20
    return names


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("exe")
    ap.add_argument("--forbid", action="append", default=[], help="fail if an imported DLL starts with this")
    a = ap.parse_args()
    names = imports(a.exe)
    bad = [n for n in names if any(n.lower().startswith(f.lower()) for f in a.forbid)]
    print(f"{a.exe} imports: {', '.join(names)}")
    if bad:
        sys.exit(f"forbidden imports: {', '.join(bad)}")


if __name__ == "__main__":
    main()
