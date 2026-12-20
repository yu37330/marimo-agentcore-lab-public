"""インストール済み公式Skillsを版に紐付けて読み出す。ネットワーク不要。"""
import argparse
import importlib.metadata as md
import json
from pathlib import Path
import shutil
import subprocess
import sys

PACKAGES={"marimo-studio":"0.4.2","marimo-lens":"0.2.6"}

def install(destination: Path) -> dict:
    destination=destination.resolve()
    destination.mkdir(parents=True,exist_ok=True)
    installed={}
    for name,expected in PACKAGES.items():
        dist=md.distribution(name)
        if dist.version!=expected:
            raise RuntimeError(f"Review upstream version first: {name} {dist.version}")
        source=Path(dist.locate_file(f"{name.replace('-','_')}-{dist.version}.agent-plugin/skills/{name}"))
        if not (source/"SKILL.md").is_file():
            raise FileNotFoundError(source/"SKILL.md")
        target=destination/name
        if target.exists():
            # 手作業の修正を消さない。同期先は新規ディレクトリに限定する。
            raise FileExistsError(target)
        shutil.copytree(source,target)
        installed[name]={"version":dist.version,"source":"installed distribution"}
    cli=Path(sys.executable).parent/("marimo.exe" if sys.platform=="win32" else "marimo")
    for args,name in [(["pair","--help"],"pair-help.txt"),(["pair","execute","--help"],"pair-execute-help.txt"),(["pair","notebook","list","--help"],"pair-list-help.txt")]:
        doc=subprocess.run([str(cli),*args],check=True,capture_output=True,text=True,encoding="utf-8",timeout=20)
        (destination/name).write_text(doc.stdout,encoding="utf-8")
    installed["marimo-pair-cli"]={"version":md.version("marimo"),"source":"installed CLI help"}
    (destination/"versions.json").write_text(json.dumps(installed,indent=2),encoding="utf-8")
    return installed

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--destination",type=Path,required=True)
    print(json.dumps(install(p.parse_args().destination),indent=2))
