"""Build the optional Windows desktop entry point inside an isolated Python env."""
from pathlib import Path
import importlib.metadata
import os
import subprocess
import sys
from _studio_release import VERSION, package

ROOT = Path(__file__).resolve().parents[1]


def main():
    output=ROOT/".tmp/quick/release"
    output.mkdir(exist_ok=True,parents=True)
    assets=("stage","annual","visual-styles","icons","themes","layouts")
    flags=[part for key in assets for part in ("--add-data",f"{ROOT/'assets'/key}{os.pathsep}assets/{key}")]
    subprocess.run([sys.executable,"-m","PyInstaller","--noconfirm","--clean","--windowed","--onefile",
                    "--exclude-module","playwright",
                    "--collect-all","pypdfium2_raw","--collect-data","pypdfium2","--name","OttoSlide","--distpath",str(output),"--workpath",".tmp/quick/work",
                    "--specpath",".tmp/quick","--paths","scripts",*flags,"scripts/studio.py"],
                   check=True,cwd=ROOT)
    with (output/"NOTICE.txt").open("w",encoding="utf8") as file:
        file.write((ROOT/"LICENSE").read_text("utf8"))
        for name in ("python-pptx","lxml","XlsxWriter","Pillow","typing_extensions","pyinstaller","pypdfium2","pypdfium2_raw","openpyxl","defusedxml","et-xmlfile"):
            try:
                dist=importlib.metadata.distribution(name)
            except importlib.metadata.PackageNotFoundError:
                if name=="pypdfium2_raw":
                    continue
                raise
            file.write(f"\n\n{name} {dist.version}\n")
            for item in dist.files or []:
                if item.name.upper().startswith(("LICENSE","COPYING","NOTICE")) or "licenses" in item.parts:
                    file.write(item.locate().read_text(encoding="utf8", errors="replace"))
        python_license = Path(sys.base_prefix)/"LICENSE.txt"
        if python_license.exists():
            file.write(python_license.read_text(encoding="utf8",errors="replace"))


    destination=ROOT/"dist"/f"OttoSlide-{VERSION}-Windows.zip"
    destination.parent.mkdir(exist_ok=True)
    package(output,destination)
    print(destination)


if __name__=="__main__":
    import _runtime_utils as ru
    ru.configure_utf8_stdio()
    main()
