"""Download the pretrained embedding model used by NOVA's neural retrieval.

    python -m scripts.download_models              # GloVe-100d (GitHub release, ~134 MB) -> models/
    python -m scripts.download_models --sentence   # also fetch the Sentence Transformer (Hugging Face; needs
                                                   # `pip install -r requirements-optional.txt` and internet access)
Without them NOVA still works: it falls back to LSA semantic search and Settings > System says so.
"""
import argparse
import sys
import urllib.request
from pathlib import Path

from backend.config import Config

GLOVE_URL = "https://github.com/RaRe-Technologies/gensim-data/releases/download/glove-wiki-gigaword-100/glove-wiki-gigaword-100.gz"
GLOVE_BYTES = 134_300_434


def download_glove(dest: Path) -> bool:
    if dest.exists() and dest.stat().st_size == GLOVE_BYTES:
        print(f"GloVe already present: {dest}")
        return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    try:
        print(f"Downloading GloVe-100d ({GLOVE_BYTES // 1_000_000} MB) ...")
        with urllib.request.urlopen(GLOVE_URL, timeout=60) as r, open(tmp, "wb") as fh:   # noqa: S310 (fixed https URL)
            while chunk := r.read(1 << 20):
                fh.write(chunk)
        if tmp.stat().st_size != GLOVE_BYTES:
            raise IOError(f"unexpected size {tmp.stat().st_size}")
        tmp.replace(dest)
        print("done")
        return True
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        print(f"GloVe download failed: {exc}. NOVA will use LSA until the file is available.", file=sys.stderr)
        return False


def download_sentence_model(name: str) -> bool:
    try:
        from sentence_transformers import SentenceTransformer
        SentenceTransformer(name)
        print(f"Sentence Transformer ready: {name}")
        return True
    except Exception as exc:
        print(f"Sentence Transformer unavailable ({type(exc).__name__}: {exc})", file=sys.stderr)
        return False


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sentence", action="store_true")
    a = ap.parse_args(argv)
    cfg = Config.load()
    ok = download_glove(Path(cfg["GLOVE_PATH"]))
    if a.sentence:
        ok = download_sentence_model(cfg["EMBEDDING_MODEL"]) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
