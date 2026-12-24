"""Build an Apple Silicon/macOS 14+ bundle. No installation or network on --runtime."""
import argparse,os,zipfile,subprocess,shutil,plistlib,hashlib,sys,urllib.request
from pathlib import Path

base=Path(__file__).resolve().parent
os.chdir(base)
os.umask(0o077)
dest=base/"build"
dest.mkdir(exist_ok=True)
def call(*args):
    subprocess.run(list(map(str,args)),check=True,env={**os.environ,"COPYFILE_DISABLE":"1"})

def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def swift(src,out):
    call("/usr/bin/swiftc","-O","-target","arm64-apple-macos14.0",*(["-parse-as-library"] if src=="FMPrompt" else []),src+".swift","-o",out)

def prepare():
    rt=dest/"mac-runtime"
    rt.mkdir()
    call("uv","python","install","3.12.14","--no-bin","--install-dir",dest/"tools")
    orig=next((dest/"tools").glob("cpython-3.12.*-macos-aarch64-none"))
    py=rt/"python"
    shutil.copytree(orig,py,symlinks=True)
    site=py/"lib/python3.12/site-packages"
    deps=dest/"mac-wheels"
    call("uv","pip","install","--no-deps","--only-binary=:all:","--link-mode","copy","--python",py/"bin/python3.12",
         "--target",deps,"--python-platform","aarch64-apple-darwin","-r",base/"requirements-mac.txt")
    for p in deps.iterdir():
        if p.name in ("bin",".lock"):continue
        if p.is_dir():shutil.copytree(p,site/p.name,dirs_exist_ok=True,symlinks=True)
        else:shutil.copyfile(p,site/p.name)
    for p in py.rglob("__pycache__"):
        if p.is_dir():shutil.rmtree(p)
    for p in (py/"bin").iterdir():
        if p.name not in ("python","python3","python3.12") and not p.is_dir():p.unlink()
    sc=py/"lib/python3.12/_sysconfigdata__darwin_darwin.py"
    sc.write_text(sc.read_text().replace(str(orig),"@KDPREFIX@")+'\nimport sys\nbuild_time_vars={k:(v.replace("@KDPREFIX@",sys.base_prefix) if isinstance(v,str) else v) for k,v in build_time_vars.items()}\n')
    dylib=py/"lib/libpython3.12.dylib"
    call("install_name_tool","-id","@rpath/libpython3.12.dylib",dylib)
    call("codesign","-s","-","--force","--timestamp=none",dylib)
    bin=rt/"bin";bin.mkdir()
    ffmpeg=next((site/"imageio_ffmpeg/binaries").glob("ffmpeg-macos-aarch64-*"))
    (bin/"ffmpeg").symlink_to(os.path.relpath(ffmpeg,bin))
    script=bin/"yt-dlp"
    script.write_text('#!/bin/sh\nROOT=$(cd "$(dirname "$0")/.." && pwd)\nexec "$ROOT/python/bin/python3.12" -I -B -m yt_dlp "$@"\n')
    script.chmod(0o755)
    model=rt/"core/models/whisper-base-mlx";model.mkdir(parents=True)
    for file,expected in {"config.json":"737220a6d958b3ad48e78f840fa991556266983c84ea2ca40e413389c62e4c2f",
            "weights.npz":"2f57d5f3ef473054c638961f90716f4ee415e8108de81313eccb2c5fd62eff0b"}.items():
        urllib.request.urlretrieve("https://huggingface.co/mlx-community/whisper-base-mlx/resolve/1e3e249fb8d01c655324bd6841b1deadffd6d04c/"+file,model/file)
        assert sha(model/file)==expected
    return rt


def pack(rt):
    swift("Launcher",dest/"Kedu")
    call("/usr/bin/swift","build_icon.swift")
    for src,name in [("FMPrompt","FMPrompt"),("OCR","recognize"),("PDF","pdfread")]:
        swift(src,rt/"bin"/name)
    names=[]
    for f in (base/"core").iterdir():
        if f.suffix in (".py",".js",".html") and f.is_file() and not f.is_symlink():
            if f.name.startswith("."):
                raise RuntimeError("Unexpected source file: "+f.name)
            names.append(f.name)
            shutil.copyfile(f,rt/"core"/f.name)
    assert {p.name for p in (rt/"core").iterdir()}==set(names)|{"models"}
    for n in ("cloud_run.py","requirements-cloud.txt",".github/workflows/sync.yml"):
        (rt/n).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(base/n,rt/n)
    assert {p.name for p in rt.iterdir()}=={"core","python","bin","cloud_run.py","requirements-cloud.txt",".github"}
    for p in rt.rglob("*"):
        if p.is_symlink():
            assert not os.path.isabs(os.readlink(p)) and p.resolve().is_relative_to(rt) and p.resolve().exists(),p
            continue
        assert p.name not in ("private.enc","preferences.json","observed_courses.json","profile","Cookies","Login Data","sync.json","user-data-dir","smart.json","smart.html"),p
        if p.is_file():assert str(Path.home()).encode() not in p.read_bytes(),p
        if (p.name.lower().startswith("client_secret_") or p.name.lower() in
                {"gmail-desktop.json","credentials.json","token.json","tokens.json","oauth.json","library.kedu"} or
                p.suffix.lower() in {".gguf",".kedu",".eml",".pfx",".p12",".key"}):
            raise RuntimeError("Unexpected file: "+p.name)
    for name,digest in (("weights.npz","2f57d5f3ef473054c638961f90716f4ee415e8108de81313eccb2c5fd62eff0b"),
                        ("config.json","737220a6d958b3ad48e78f840fa991556266983c84ea2ca40e413389c62e4c2f")):
        assert sha(rt/"core"/"models"/"whisper-base-mlx"/name)==digest
    for name in ("python/bin/python3.12","bin/ffmpeg","bin/yt-dlp"):
        assert os.access(rt/name,os.X_OK)
    print("Runtime privacy scan passed",flush=True)
    arc=dest/"runtime.tar.gz"
    call("/usr/bin/tar","--no-xattrs","--no-acls","--uid","0","--gid","0","--uname","root","--gname","wheel","-czf",arc,"-C",rt,"core","python","bin","cloud_run.py","requirements-cloud.txt",".github/workflows/sync.yml")
    release="100-"+sha(arc)[:14]
    directory=base/"dist"/release
    app=directory/"課讀.app"
    res=app/"Contents/Resources";res.mkdir(parents=True)
    exe=app/"Contents/MacOS/Kedu";exe.parent.mkdir(parents=True)
    shutil.copy2(dest/"Kedu",exe)
    for p in [arc,dest/"AppIcon.icns",base/"requirements-mac.txt",base/"NOTICE.md"]:
        shutil.copyfile(p,res/p.name)
    shutil.copyfile("help.html",res/"使用說明.html")
    info=dict(CFBundleName="課讀",CFBundleDisplayName="課讀",CFBundleExecutable="Kedu",
            CFBundleIconFile="AppIcon.icns",CFBundleIdentifier="tw.fju.kedu.desktop",
            CFBundlePackageType="APPL",CFBundleDevelopmentRegion="zh_TW",CFBundleInfoDictionaryVersion="6.0",
            LSMinimumSystemVersion="14.0",CFBundleShortVersionString="1.0.0",CFBundleVersion="100",
            KDRelease=release,NSHighResolutionCapable=True,NSAppTransportSecurity={"NSAllowsLocalNetworking":True},
            NSHumanReadableCopyright="課讀 · 校園平台預覽版")
    (app/"Contents/Info.plist").write_bytes(plistlib.dumps(info))
    # The staging area stays private. The distributable app itself must be
    # readable and the launcher executable by the account that installs it.
    exe.chmod(0o755)
    call("codesign","--sign","-","--force","--timestamp=none",app)
    for p in [app,*app.rglob("*")]:
        if p.is_symlink():
            raise RuntimeError("Unexpected bundle symlink")
        p.chmod(0o755 if p.is_dir() or p == exe else 0o644)
    call("codesign","--verify","--deep","--strict",app)
    out=directory/"Kedu-v1.0-Mac.zip"
    # Write the UTF-8 flag for non-ASCII filenames, preserving the native executable mode.
    with zipfile.ZipFile(out,"w",zipfile.ZIP_STORED) as archive:
        for f in [app,*sorted(app.rglob("*"))]:
            assert not f.is_symlink()
            archive.write(f,f.relative_to(directory))
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        assert all(i.startswith("課讀.app/") for i in z.namelist())
        for item in z.infolist():
            mode=(item.external_attr >> 16) & 0o777
            expected=0o755 if item.is_dir() or item.filename=="課讀.app/Contents/MacOS/Kedu" else 0o644
            if mode!=expected:
                raise RuntimeError("Invalid application permissions: "+item.filename)
    (dest/"release.txt").write_text(release)
    print(release,sha(out),out,flush=True)

if __name__=="__main__":
    if not __debug__:raise RuntimeError("Package verification requires assertions")
    parser=argparse.ArgumentParser()
    parser.add_argument("--runtime",type=Path,help="Reuse a clean, trusted macOS runtime from a previous build")
    args=parser.parse_args()
    pack(args.runtime.resolve() if args.runtime else prepare())
