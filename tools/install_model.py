"""Install optional TranslateGemma + llama.cpp after the user accepts the model terms."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "PdfDesk" / "GoogleTranslateGemma"
SRC = "bdbf939b402e2f88fbe3e918beb777813009335756b4c17be7fe008dfe4815d4"
OUT = "03e3faa24508d2df5345ebd88c3e7525dfd92762febc3217571de40d642c809c"
LLAMA = "f76d3e02b59c4eeff0f55f8256656ac8b34f092e690151903c4fac09637bf161"
MODEL_URL = "https://registry.ollama.ai/v2/library/translategemma/blobs/sha256:" + SRC
LLAMA_URL = "https://github.com/ggml-org/llama.cpp/releases/download/b13630/llama-b13630-bin-win-vulkan-x64.zip"
MODEL = FOLDER / "translategemma-4b-q4_k_m.gguf"

def check(p, wanted):
    with p.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != wanted:
        raise RuntimeError("Unexpected file or incomplete download: " + p.name)

def fetch(source, url, dest, digest):
    if source:
        check(source, digest)
        return source
    if not dest.exists():
        temp = dest.with_suffix(".part")
        with urlopen(Request(url, headers={"User-Agent":"Yiye-setup/1"}),timeout=150) as data, temp.open("wb") as out:
            shutil.copyfileobj(data, out, 2**20)
        check(temp,digest)
        temp.replace(dest)
    else:
        check(dest,digest)
    return dest

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--blob", type=Path, help="Original Ollama TranslateGemma 4B model layer")
    p.add_argument("--runtime", type=Path, help="llama-b13630-bin-win-vulkan-x64.zip")
    opts=p.parse_args()
    print("Gemma Terms of Use: https://ai.google.dev/gemma/terms")
    print("Model: https://ollama.com/library/translategemma:4b")
    if input("Review the terms first. Type YES to accept and install: ").strip() != "YES":
        print("Cancelled.")
        return
    FOLDER.mkdir(parents=True,exist_ok=True)
    print("Checking llama.cpp ...",flush=True)
    runtime=FOLDER / "runtime"
    if not (runtime/"llama-server.exe").is_file():
        archive=fetch(opts.runtime,LLAMA_URL,FOLDER/"llama.zip",LLAMA)
        with tempfile.TemporaryDirectory(dir=FOLDER) as stage, zipfile.ZipFile(archive) as z:
            for member in z.infolist():
                name=Path(member.filename).name
                if not (name.lower().endswith(".dll") or name=="llama-server.exe" or name.startswith("LICENSE")):
                    continue
                with z.open(member) as src, (Path(stage)/name).open("wb") as dst:
                    shutil.copyfileobj(src,dst)
            if not (Path(stage)/"llama-server.exe").is_file():
                raise RuntimeError("Missing llama-server.exe")
            shutil.copytree(stage,runtime,dirs_exist_ok=True)
    if not MODEL.exists():
        print("Preparing the 3.3 GB source file and 2.49 GB text model ...",flush=True)
        blob=fetch(opts.blob,MODEL_URL,FOLDER/"original.gguf",SRC)
        with tempfile.TemporaryDirectory(dir=FOLDER) as temp:
            result=Path(temp)/"text.gguf"
            subprocess.run([sys.executable,"-I",str(ROOT/"tools/extract_text.py"),str(blob),str(result)],check=True)
            check(result,OUT)
            result.rename(MODEL)
    check(MODEL,OUT)
    for name in ("Gemma-Terms.txt","NOTICE.txt"):
        shutil.copyfile(ROOT/"docs"/name,FOLDER/name)
    print("Ready. Enable the offline switch in Yiye.")

if __name__ == "__main__":
    main()
