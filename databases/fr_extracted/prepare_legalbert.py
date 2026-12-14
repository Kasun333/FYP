"""Download and verify the pinned public Legal-BERT assets. No case data is read."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from databases.fr_extracted.prepare_bge import digest, download

MODEL_ID = 'nlpaueb/legal-bert-base-uncased'
REVISION = '15b570cbf88259610b082a167dacc190124f60f6'
MODEL_DIR = ROOT / 'legislation/.local/models/legal-bert-base-uncased' / REVISION
FILES = {
    'config.json': (1017, '716ea70c3c3e74bfe8496cc04cba7cd52f4ca45401e74042bb1058fe0390a1b6'),
    'vocab.txt': (221793, '3aaa02f2e3a397eee0f813caa567c87cddab1045a4a6b8ac6261f0cc799efb8f'),
    'special_tokens_map.json': (112, '303df45a03609e4ead04bc3dc1536d0ab19b5358db685b6f3da123d05ec200e3'),
    'tokenizer_config.json': (48, 'a025160ef0431f1a392f6f050c1310f4c5d9fb6f275932dbccba73c4d214bf10'),
    'pytorch_model.bin': (440474526, '6b4f1da798ff101a66ad5cb11c6daa7f99cd41e7909277e01398576e8bd789bd'),
}


def validate_files(fetch=False):
    for name, (size, checksum) in FILES.items():
        path = MODEL_DIR / name
        if fetch and (not path.exists() or path.stat().st_size != size):
            download(f'https://huggingface.co/{MODEL_ID}/resolve/{REVISION}/{name}', path, size)
        if not path.is_file() or path.stat().st_size != size or digest(path) != checksum:
            raise RuntimeError(f'Missing or invalid Legal-BERT file: {path}')
    return {name: checksum for name, (_, checksum) in FILES.items()}


if __name__ == '__main__':
    validate_files(fetch=True)
    print(f'Verified {MODEL_ID} at {MODEL_DIR}')
