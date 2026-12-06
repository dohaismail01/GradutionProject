"""Windows Application Control can block SQLAlchemy's compiled .pyd files.
Rename any blocked one to .pyd.blocked; SQLAlchemy then uses its pure-Python fallback.

    python -m scripts.fix_blocked_pyd
"""
from __future__ import annotations

import importlib.util
from pathlib import Path


def main() -> None:
    spec = importlib.util.find_spec("sqlalchemy")
    if spec is None or not spec.origin:
        return
    root = Path(spec.origin).parent
    pyds = list(root.rglob("*.pyd"))
    blocked = []
    for pyd in pyds:
        mod = ".".join(["sqlalchemy", *pyd.relative_to(root).with_suffix("").parts]).split(".cp")[0]
        try:
            importlib.import_module(mod)
        except ImportError:
            blocked.append(pyd.name)
    if blocked:  # rename all of them, so SQLAlchemy does not mix compiled and pure-Python parts
        for pyd in pyds:
            pyd.rename(pyd.with_name(pyd.name + ".blocked"))
        print(f"Blocked by Windows: {', '.join(blocked)}. Renamed {len(pyds)} .pyd files to .pyd.blocked.")


if __name__ == "__main__":
    main()
