"""Offline Legal-BERT representations shared by corpus and future query encoding."""
from dataclasses import dataclass
import importlib.metadata
from pathlib import Path

import numpy as np

# Import before transformers to establish the same offline environment as BGE.
from databases.fr_extracted import embed_bge as common
from databases.fr_extracted.prepare_legalbert import MODEL_DIR, validate_files

DIMENSIONS = 768
MAX_TOKENS = 512


@dataclass
class Issue:
    ordinal: int
    text: str
    chunks: list[common.Chunk]

    @property
    def tokens(self):
        return sum(c.tokens for c in self.chunks)


@dataclass
class Case(common.Case):
    issues: list[Issue]


def project(rows, tokenizer):
    facts, issues = {}, {}
    for key, ordinal, text in rows['fact']:
        facts.setdefault(key, []).append((ordinal, text))
    for key, ordinal, question, _holding in rows['legal_issue']:
        issues.setdefault(key, []).append((ordinal, question))
    sha_index = common.manage.COLUMNS['judgment'].split().index('extraction_sha256')
    cases = []
    for row in sorted(rows['judgment']):
        key = row[0]
        narrative = [text for _, text in sorted(facts.get(key, []))]
        text, chunks = common.chunks_for_facts(narrative, tokenizer, MAX_TOKENS)
        questions = []
        for ordinal, question in sorted(issues.get(key, [])):
            _, spans = common.chunks_for_facts([question], tokenizer, MAX_TOKENS)
            questions.append(Issue(ordinal, question, spans))
        cases.append(Case(key, row[sha_index], text, chunks, questions))
    return cases


def normalized(vector):
    vector = common.vector_array(vector)
    norm = np.linalg.norm(vector.astype(np.float64))
    if vector.shape != (DIMENSIONS,) or not np.isfinite(norm) or norm <= 0:
        raise ValueError('Invalid Legal-BERT vector')
    return np.asarray(vector / norm, dtype=np.float32)


def aggregate(vectors, chunks):
    weights = [c.tokens for c in chunks]
    if not weights or len(weights) != len(vectors) or min(weights) <= 0:
        raise ValueError('Invalid Legal-BERT chunk weights')
    return normalized(np.average(np.asarray(vectors, dtype=np.float64), axis=0, weights=weights))


def masked_mean(hidden, attention_mask, special_tokens_mask):
    mask = attention_mask.bool() & ~special_tokens_mask.bool()
    counts = mask.sum(dim=1, keepdim=True)
    if (counts == 0).any():
        raise ValueError('No content tokens')
    return (hidden * mask.unsqueeze(-1)).sum(dim=1) / counts


def prepare(threads):
    from transformers import BertTokenizerFast

    files = validate_files()
    tokenizer = BertTokenizerFast.from_pretrained(str(MODEL_DIR), local_files_only=True)
    if tokenizer.num_special_tokens_to_add(pair=False) != 2 or tokenizer.model_max_length != MAX_TOKENS:
        raise RuntimeError('Unexpected Legal-BERT token budget')
    config = {
        'recipe': 'ordered-facts-newline-nonoverlap-sentence-first-independent-questions-v1',
        'chunk_pooling': 'attention-masked last-layer mean excluding special tokens, L2',
        'aggregation': 'content-token-weighted mean of normalized chunks, L2',
        'max_input_tokens': MAX_TOKENS, 'device': 'cpu', 'dtype': 'float32',
        'cpu_threads': threads, 'interop_threads': 1, 'attention': 'sdpa',
        'model_files_sha256': files,
        'encoder_sha256': common.digest(Path(__file__)),
        'chunker_module_sha256': common.digest(Path(common.__file__)),
        'packages': {n: importlib.metadata.version(n) for n in
                     ('torch', 'transformers', 'tokenizers', 'numpy', 'pgvector', 'psycopg')},
    }
    return tokenizer, config


class Encoder:
    def __init__(self, tokenizer, threads):
        import torch
        from transformers import BertModel

        torch.set_num_threads(threads)
        torch.set_num_interop_threads(1)
        self.torch, self.tokenizer = torch, tokenizer
        self.model, info = BertModel.from_pretrained(
            str(MODEL_DIR), local_files_only=True, weights_only=True, add_pooling_layer=False,
            dtype=torch.float32, attn_implementation='sdpa', output_loading_info=True)
        if any(info.get(key) for key in ('missing_keys', 'mismatched_keys', 'error_msgs')):
            raise RuntimeError(f'Incomplete Legal-BERT encoder: {info}')
        cfg = self.model.config
        if cfg.hidden_size != DIMENSIONS or cfg.max_position_embeddings != MAX_TOKENS:
            raise RuntimeError('Unexpected Legal-BERT configuration')
        self.model.to('cpu').eval()

    def encode(self, chunk):
        inputs = self.tokenizer(chunk.text, return_tensors='pt', return_special_tokens_mask=True,
                                truncation=False, padding=False)
        length = inputs['input_ids'].shape[1]
        if length > MAX_TOKENS or length != chunk.tokens + 2:
            raise ValueError('Legal-BERT input length mismatch')
        special = inputs.pop('special_tokens_mask')
        with self.torch.inference_mode():
            hidden = self.model(**inputs).last_hidden_state
            pooled = masked_mean(hidden, inputs['attention_mask'], special)
        return normalized(pooled[0].numpy())

    def encode_issue(self, issue):
        return aggregate([self.encode(c) for c in issue.chunks], issue.chunks)
