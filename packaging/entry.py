"""Entry script for the frozen SnowGlobe.exe (PyInstaller/Nuitka need a plain script, while
`snowglobe/__main__.py` uses package-relative imports)."""

from snowglobe.__main__ import main

if __name__ == "__main__":
    main()
