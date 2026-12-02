"""Writes a PyInstaller version-resource file (product name, description, version) for
SnowGlobe.exe. Unsigned executables without this metadata look more suspicious to antivirus
heuristics.

    python version_file.py 0.1.0 OUT.txt
"""

import sys

TEMPLATE = """VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('ProductName', 'Snow Globe'),
      StringStruct('FileDescription', 'Snow Globe: Christmas viewer for mft-tree swarm runs'),
      StringStruct('FileVersion', '{v}'),
      StringStruct('ProductVersion', '{v}'),
      StringStruct('OriginalFilename', 'SnowGlobe.exe'),
      StringStruct('InternalName', 'SnowGlobe'),
      StringStruct('LegalCopyright', 'PVBPS student project')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def main() -> None:
    version, out = sys.argv[1], sys.argv[2]
    parts = [int(x) for x in version.split(".")][:4]
    t = tuple(parts + [0] * (4 - len(parts)))
    with open(out, "w", encoding="utf-8") as f:
        f.write(TEMPLATE.format(t=t, v=version))


if __name__ == "__main__":
    main()
