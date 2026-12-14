"""Download pinned public BGE-M3 files; no case data is sent over the network."""
import hashlib
import json
from pathlib import Path
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
import shutil

ROOT = Path(__file__).resolve().parents[2]
MODEL_ID = 'BAAI/bge-m3'
REVISION = '5617a9f61b028005a4858fdac845db406aefb181'
MODEL_DIR = ROOT / 'legislation/.local/models/bge-m3' / REVISION
FILES = ('config.json', 'pytorch_model.bin', 'tokenizer.json',
         'tokenizer_config.json', 'special_tokens_map.json',
         'sentencepiece.bpe.model', '1_Pooling/config.json')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def download(url, path, expected_size):
    if expected_size > 64 * 1024 * 1024:
        return download_parallel(url, path, expected_size)
    partial = path.with_suffix(path.suffix + '.part')
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(6):
        try:
            offset = partial.stat().st_size if partial.exists() else 0
            request = urllib.request.Request(url, headers={'Range': f'bytes={offset}-'} if offset else {})
            with urllib.request.urlopen(request, timeout=60) as response:
                if offset and response.status != 206:
                    offset = 0
                if offset and not response.headers.get('Content-Range', '').startswith(f'bytes {offset}-'):
                    raise RuntimeError('Unexpected download resume range')
                with partial.open('ab' if offset else 'wb') as stream:
                    last = time.monotonic()
                    while block := response.read(4 * 1024 * 1024):
                        stream.write(block)
                        offset += len(block)
                        if time.monotonic() - last > 20:
                            print(f'{path.name}: {offset / 2**20:.0f} / {expected_size / 2**20:.0f} MiB', flush=True)
                            last = time.monotonic()
            if partial.stat().st_size != expected_size:
                raise RuntimeError(f'Incomplete download: {path.name}')
            partial.replace(path)
            return
        except (OSError, RuntimeError) as exc:
            if attempt == 5:
                raise
            print(f'Retrying {path.name}: {type(exc).__name__}', flush=True)
            time.sleep(min(2 ** attempt, 10))


def download_parallel(url, path, expected_size):
    """Four independent byte ranges; preserve a previous sequential-download prefix."""
    path.parent.mkdir(parents=True, exist_ok=True)
    prefix = path.with_suffix(path.suffix + '.part')
    plan_path = path.with_suffix(path.suffix + '.segments.json')
    if plan_path.exists():
        plan = json.loads(plan_path.read_text())
        if plan['url'] != url or plan['size'] != expected_size:
            raise RuntimeError('Segment download manifest mismatch')
        prefix_size = plan['prefix_size']
    else:
        prefix_size = prefix.stat().st_size if prefix.exists() else 0
        plan_path.write_text(json.dumps({'url':url,'size':expected_size,'prefix_size':prefix_size}))
    if prefix_size > expected_size:
        raise RuntimeError('Invalid download prefix')
    block_size = 32 * 1024 * 1024
    parts = [(i,start,min(start+block_size,expected_size)) for i,start in enumerate(range(prefix_size,expected_size,block_size))]

    def fetch(part):
        i,start,end = part
        target = path.with_suffix(path.suffix + f'.segment-{i:04d}')
        size = end-start
        if target.exists() and target.stat().st_size == size:
            return target
        for attempt in range(6):
            try:
                req=urllib.request.Request(url,headers={'Range':f'bytes={start}-{end-1}'})
                with urllib.request.urlopen(req,timeout=60) as response:
                    if response.status != 206 or response.headers.get('Content-Range') != f'bytes {start}-{end-1}/{expected_size}':
                        raise RuntimeError('Server did not return the requested byte range')
                    with target.open('wb') as stream:
                        shutil.copyfileobj(response,stream,1024*1024)
                if target.stat().st_size != size:
                    raise RuntimeError('Incomplete model segment')
                return target
            except (OSError,RuntimeError):
                if attempt == 5:
                    raise
                time.sleep(min(2**attempt,10))

    with ThreadPoolExecutor(max_workers=4) as pool:
        complete=0
        for future in as_completed([pool.submit(fetch,part) for part in parts]):
            future.result()
            complete += 1
            print(f'Model segments verified for size: {complete}/{len(parts)}; retained prefix {prefix_size/2**20:.0f} MiB',flush=True)
    assembled = path.with_suffix(path.suffix + '.assembled')
    with assembled.open('wb') as output:
        if prefix_size:
            with prefix.open('rb') as stream:
                left=prefix_size
                while left:
                    block=stream.read(min(left,4*1024*1024))
                    if not block:
                        raise RuntimeError('Previous model prefix is incomplete')
                    output.write(block);left-=len(block)
        for i,_,_ in parts:
            with path.with_suffix(path.suffix+f'.segment-{i:04d}').open('rb') as stream:
                shutil.copyfileobj(stream,output,4*1024*1024)
    if assembled.stat().st_size != expected_size:
        raise RuntimeError('Assembled model has wrong size')
    assembled.replace(path)


def main():
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    url = f'https://huggingface.co/api/models/{MODEL_ID}/revision/{REVISION}?blobs=true'
    with urllib.request.urlopen(url, timeout=60) as response:
        metadata = json.load(response)
    if metadata['sha'] != REVISION:
        raise RuntimeError('Unexpected model revision')
    entries = {x['rfilename']: x for x in metadata['siblings']}
    manifest = {'model_id': MODEL_ID, 'revision': REVISION, 'files': {}}
    for name in FILES:
        info = entries[name]
        path = MODEL_DIR / name
        expected = info.get('lfs', {}).get('sha256')
        if not path.exists() or path.stat().st_size != info['size']:
            download(f'https://huggingface.co/{MODEL_ID}/resolve/{REVISION}/{name}', path, info['size'])
        actual = digest(path)
        if expected:
            if actual != expected:
                raise RuntimeError(f'Model SHA-256 mismatch: {name}')
        else:
            blob = path.read_bytes()
            git_hash = hashlib.sha1(b'blob ' + str(len(blob)).encode() + b'\0' + blob).hexdigest()
            if git_hash != info['blobId']:
                raise RuntimeError(f'Model Git blob mismatch: {name}')
        manifest['files'][name] = {'size': info['size'], 'sha256': actual}
        print(f'Verified {name}', flush=True)
    (MODEL_DIR / 'download_manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print(f'Pinned model is ready: {MODEL_DIR}', flush=True)


if __name__ == '__main__':
    main()
