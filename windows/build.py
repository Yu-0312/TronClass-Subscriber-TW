"""Build a relocatable x64 distribution from a clean python.org CPython 3.12."""
from pathlib import Path
import hashlib
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"core"))
from windows_tw import MODEL, REV, MODEL_FILES


def get_model(folder):
    folder.mkdir(parents=True)
    sizes=(2309,145217532,2203239,459861)
    for name,size in zip(MODEL_FILES,sizes,strict=True):
        out=folder/name
        for i in range(4):
            try:
                with urllib.request.urlopen(f"https://huggingface.co/{MODEL}/resolve/{REV}/{name}",timeout=180) as stream, out.open("wb") as fp:
                    shutil.copyfileobj(stream,fp)
                if out.stat().st_size!=size:raise ValueError(name)
                if name=="model.bin":
                    with out.open("rb") as fp:
                        if hashlib.file_digest(fp,"sha256").hexdigest()!="d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9":
                            raise ValueError("Invalid model hash")
                break
            except Exception as exc:
                if i==3:raise RuntimeError("Model unavailable: "+name) from None
                print("Retrying",name,type(exc).__name__)
                time.sleep(5*(i+1))


def build(dst):
    if sys.platform!="win32" or sys.version_info[:2]!=(3,12) or sys.maxsize<=2**32:
        raise SystemExit("Requires Windows x64 and CPython 3.12.")
    folder=dst/"Kedu"
    rt=folder/"runtime"
    src=Path(sys.base_prefix)
    rt.mkdir(parents=True)
    for fname in ("python.exe","pythonw.exe","python312.dll","python3.dll","LICENSE.txt","vcruntime140.dll","vcruntime140_1.dll"):
        if fname=="vcruntime140_1.dll" and not (src/fname).is_file():continue
        shutil.copy2(src/fname,rt/fname)
    skip=shutil.ignore_patterns("site-packages","__pycache__","idlelib","ensurepip","test","tkinter")
    for d in ("Lib","DLLs"):
        shutil.copytree(src/d,rt/d,ignore=skip)
    (rt/"python312._pth").write_text(".\nDLLs\nLib\nLib/site-packages\ncore\nimport site\n",encoding="ascii")
    site=rt/"Lib/site-packages"
    subprocess.run([sys.executable,"-m","pip","install","--no-compile","--only-binary=:all:",
                    "--disable-pip-version-check","--target",str(site),"-r",str(ROOT/"requirements-windows.txt")],
                   check=True)
    # Never include script shims with absolute build machine paths.
    for entry in (site/"bin",site/"Scripts"):
        if entry.is_dir():shutil.rmtree(entry)
    (rt/"core").mkdir()
    for f in (ROOT/"core").iterdir():
        if f.suffix not in (".py",".js",".html") or not f.is_file() or f.is_symlink(): continue
        if f.name.startswith("."):
            raise RuntimeError("Unexpected source file: "+f.name)
        shutil.copy2(f,rt/"core"/f.name)
    for name in ("cloud_run.py","requirements-cloud.txt",".github/workflows/sync.yml"):
        (rt/name).parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(ROOT/name,rt/name)
    get_model(rt/"core/models/whisper-base-cpu")
    csc=Path(os.environ["SystemRoot"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([str(csc),"/nologo","/codepage:65001","/target:winexe","/platform:x64",
                    "/reference:System.Windows.Forms.dll","/out:"+str(folder/"Kedu.exe"),str(ROOT/"windows/Launcher.cs")],check=True)
    shutil.copy2(ROOT/"requirements-windows.txt",folder/"packages.txt")
    shutil.copy2(ROOT/"NOTICE.md",folder/"NOTICE.md")
    shutil.copy2(ROOT/"windows/README.md",folder/"README.txt")
    return folder


def verify(folder):
    # Run tests outside the source tree, using the actual isolated interpreter.
    files={p.relative_to(folder) for p in folder.rglob("*")}
    exe=folder/"runtime/python.exe"
    subprocess.run([str(folder/"Kedu.exe"),"--check"],cwd=folder,check=True,timeout=120)
    subprocess.run([str(exe),"-X","utf8","-B",str(ROOT/"windows/smoke.py")],cwd=folder,check=True,timeout=420)
    tests=["test_windows","test_campus","test_lms_flow","test_auto_ai","test_quick_start","test_model_install","test_managed_ai","test_gmail","test_checkup",
           "test_engine.EngineTests.test_isolation_receipts_pdf_and_preservation",
           "test_deck_flow.DeckFlow.test_local_deck_and_html_safety"]
    subprocess.run([str(exe),"-X","utf8","-B","-c",
                    "import sys, unittest; sys.path.append(sys.argv.pop(1)); unittest.main(module=None)",
                    str(ROOT),"-v",*tests],cwd=folder,check=True,timeout=600)
    if os.environ.get("KEDU_VERIFY_LOCAL_AI")=="1":
        # The real installer, model and synthetic prompt run in an unrelated
        # temporary directory. Never stage downloaded model files for upload.
        print("Verifying first-run Qwen3 install and real Windows CPU inference",flush=True)
        subprocess.run([str(exe),"-X","utf8","-B","-u","-c",
                        "import sys, pathlib, model_install_tw as m, managed_ai_tw as a, smart_tw as s; "
                        "rt=pathlib.Path(sys.executable).parent; "
                        "assert all(pathlib.Path(mod.__file__).is_relative_to(rt) for mod in (m,a,s)); "
                        "sys.path.append(sys.argv[1]); import test_model_install; test_model_install.live()",
                        str(ROOT)],cwd=folder,check=True,timeout=1200)
    if files!={p.relative_to(folder) for p in folder.rglob("*")}:
        raise RuntimeError("Verification changed distribution contents")


def package(folder):
    # Bundled Whisper weights are intentional. Generated notes, OAuth settings,
    # local GGUF weights and the temporary llama.cpp runtime never belong here.
    private_names={"preferences.json","sync.json","cookies","login data","observed_courses.json",
                   "profile","__pycache__","user-data-dir","gmail-desktop.json","credentials.json",
                   "client_secret.json","token.json","tokens.json","private.enc","smart.json",
                   "smart.html","library.kedu","llama-server.exe","oauth.json"}
    dest=folder.parent/"Kedu-v1.0-Windows.zip"
    with zipfile.ZipFile(dest,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=2) as archive:
        for path in folder.rglob("*"):
            if (path.is_symlink() or path.is_junction() or path.name.lower() in private_names
                    or path.suffix.lower() in {".gguf",".kedu",".eml",".pfx",".p12",".key"}
                    or path.name.lower().startswith(("client_secret_","qwen3-4b-"))):
                raise RuntimeError("Unexpected file: "+path.name)
            if path.is_file():
                archive.write(path,path.relative_to(folder.parent).as_posix())
    with zipfile.ZipFile(dest) as archive:
        if archive.testzip() is not None:raise ValueError("Damaged zip")
    with dest.open("rb") as f:
        print(dest.name,hashlib.file_digest(f,"sha256").hexdigest())


if __name__=="__main__":
    if not __debug__:raise RuntimeError("Package verification requires assertions")
    stage=Path(sys.argv[1]).resolve()
    emitted=build(stage)
    verify(emitted)
    package(emitted)
