"""Generate crisp Fonekstra icon assets (.png, .ico) into packaging/icons/."""

from __future__ import annotations

from pathlib import Path

from fonekstra.desktop.icon import ensure_icon_files


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    out = root / "packaging" / "icons"
    files = ensure_icon_files(out)
    for k, p in files.items():
        print(f"Generated {k}: {p} ({p.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
