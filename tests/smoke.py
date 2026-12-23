"""Offline import and component checks. No document, account or model needed."""
import sys
import tomllib
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "PdfDesk"))
import worker
from translate import SERVER, normalize
from babeldoc.format.pdf.high_level import do_translate, get_translation_stage, ProgressMonitor
from pdf2zh_next.translator.translator_impl.siliconflowfree import SiliconFlowFreeTranslator
from rapidocr_onnxruntime import RapidOCR

assert SERVER == root / "server"
assert tomllib.loads((SERVER / "config/config.toml").read_text(encoding="utf-8-sig"))["siliconflowfree"]
assert normalize("  Remote  Sensing. ") == "remote sensing"
assert worker.CJK.search("中文")
RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
print("OK: PDF2ZH, BabelDOC, RapidOCR, channel configuration")
