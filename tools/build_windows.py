"""Build the Windows x64 app in an isolated Python environment."""

from pathlib import Path
import hashlib
import importlib.metadata as metadata
import platform
import subprocess
import sys
import os

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "cs2-tradeup-ev"
BUILD = ROOT / "build"
NAME = "ECO-lianjinlao-Windows-x64"


def notices():
    sources = [ROOT / "LICENSE", ROOT / "THIRD_PARTY_NOTICES.md", Path(sys.base_prefix) / "LICENSE.txt"]
    sources.extend((Path(sys.base_prefix) / "tcl").glob("*/license.terms"))
    contents = ["ECO-lianjinlao  /  licenses and third-party notices"]
    for f in sources:
        if f.exists():
            contents.append(f.read_text(encoding="utf-8-sig", errors="replace"))
    for module in (
        "requests",
        "certifi",
        "idna",
        "charset-normalizer",
        "urllib3",
        "cryptography",
        "cffi",
        "pycparser",
        "pyinstaller",
        "packaging",
    ):
        dist = metadata.distribution(module)
        contents.append(f"{module} {dist.version}")
        for record in dist.files or ():
            if record.name.lower().startswith(("license", "notice", "copying")):
                contents.append(
                    dist.locate_file(record).read_text(encoding="utf-8-sig", errors="replace")
                )
    (BUILD / "NOTICES.txt").write_text("\n\n".join(contents), encoding="utf8")


def icon():
    from PIL import Image, ImageDraw

    canvas = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)
    dark = "#12263a"
    mint = "#5fe3bd"
    d.rounded_rectangle((4, 4, 508, 508), radius=115, fill=dark)
    d.polygon(
        [
            (10 * x + 46, 10 * y + 40)
            for x, y in [
                (14, 5),
                (28, 5),
                (28, 9),
                (26, 9),
                (26, 16),
                (38, 34),
                (36, 38),
                (6, 38),
                (4, 34),
                (16, 16),
                (16, 9),
                (14, 9),
            ]
        ],
        fill=mint,
    )
    d.polygon(
        [
            (10 * x + 46, 10 * y + 40)
            for x, y in [(19, 9), (23, 9), (23, 17), (29, 26), (23, 27), (16, 24), (13, 26), (19, 17)]
        ],
        fill=dark,
    )
    for x, y, r in [(19, 31, 2), (26, 33, 1.4), (34, 11, 2)]:
        x0 = 10 * x + 46
        y0 = 10 * y + 40
        d.ellipse((x0 - r * 10, y0 - r * 10, x0 + r * 10, y0 + r * 10), fill=dark if x < 30 else mint)
    canvas.save(BUILD / "app.ico", sizes=[(v, v) for v in (16, 24, 32, 48, 64, 128, 256)])


def build():
    if (
        sys.platform != "win32"
        or platform.machine().upper() not in ("AMD64", "X86_64")
        or sys.maxsize <= 2**32
    ):
        raise SystemExit("Build on Windows x64 using 64-bit Python")
    BUILD.mkdir(exist_ok=True)
    notices()
    icon()
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--windowed",
        "--noupx",
        "--log-level",
        "WARN",
        "--noconfirm",
        "--name",
        NAME,
        "--icon",
        str(BUILD / "app.ico"),
        "--specpath",
        str(BUILD),
        "--workpath",
        str(BUILD / "work"),
        "--distpath",
        str(ROOT / "dist"),
        "--paths",
        str(SKILL / "scripts"),
        "--paths",
        str(ROOT / "desktop"),
        "--exclude-module",
        "PIL",
        "--exclude-module",
        "numpy",
        "--exclude-module",
        "pytest",
    ]
    for path, dest in [
        (SKILL / "catalog.json", "."),
        (SKILL / "examples/pink.json", "examples"),
        (SKILL / "examples/gold.json", "examples"),
        (BUILD / "app.ico", "."),
        (BUILD / "NOTICES.txt", "."),
    ]:
        args.extend(["--add-data", f"{path}{os.pathsep}{dest}"])
    subprocess.run(args + [str(ROOT / "desktop/app.py")], cwd=ROOT, check=True)
    exe = ROOT / "dist" / (NAME + ".exe")
    subprocess.run([str(exe), "--self-test"], cwd=BUILD, check=True, timeout=75)
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    (exe.parent / "SHA256SUMS.txt").write_text(f"{digest}  {exe.name}\n", encoding="ascii")
    print("Offline EXE self-test passed", exe.name, exe.stat().st_size, digest)


if __name__ == "__main__":
    build()
