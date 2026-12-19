#!/usr/bin/env python3
"""Generate Legal-BERT embeddings and pass augmented arrays to Neo4j ingestion.

By default this reads knowledge_graph/validated_data/samplecase.json, adds
embeddings in memory, and calls ingestion.py directly. No intermediate JSON
embedding file is written.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL = "nlpaueb/legal-bert-base-uncased"
# Hugging Face's Safetensors conversion of the default Legal-BERT checkpoint.
DEFAULT_WEIGHTS_REVISION = "418b58a010be042386a2ad50f350a9881ef3c578"


def load_case(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ValueError(f"Input file does not exist: {path}")
    if path.stat().st_size == 0:
        raise ValueError(
            f"Input file is empty: {path}. Put the validated case JSON in validated_data first."
        )
    try:
        with path.open("r", encoding="utf-8") as stream:
            data = json.load(stream)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Input is not valid JSON ({path}, line {exc.lineno}, column {exc.colno}): {exc.msg}"
        ) from exc
    if not isinstance(data, dict):
        raise ValueError("The case JSON root must be an object.")
    for key in ("entities", "facts", "fact_relationships", "citations"):
        if not isinstance(data.get(key), list):
            raise ValueError(f"Expected '{key}' to be an array in the case JSON.")
    return data


def collect_embedding_targets(case: dict[str, Any]
                              ) -> tuple[list[dict[str, Any]], list[str]]:
    """Collect mutable objects and descriptions in a stable, explicit order."""
    targets: list[dict[str, Any]] = []
    texts: list[str] = []

    def add(target: dict[str, Any], text: Any, field: str, location: str) -> None:
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{location} must contain a non-empty string.")
        targets.append({"object": target, "field": field, "location": location})
        texts.append(text.strip())

    for index, entity in enumerate(case["entities"]):
        if not isinstance(entity, dict):
            raise ValueError(f"entities[{index}] must be an object.")
        entity_id = entity.get("entity_id", index)
        add(entity, entity.get("description"), "entity_embedding",
            f"entities[{index}] ({entity_id}).description")

    for index, fact in enumerate(case["facts"]):
        if not isinstance(fact, dict):
            raise ValueError(f"facts[{index}] must be an object.")
        fact_id = fact.get("fact_id", index)
        add(fact, fact.get("description"), "fact_embedding",
            f"facts[{index}] ({fact_id}).description")
        participants = fact.get("participants", [])
        if not isinstance(participants, list):
            raise ValueError(f"facts[{index}].participants must be an array.")
        for participant_index, participant in enumerate(participants):
            if not isinstance(participant, dict):
                raise ValueError(
                    f"facts[{index}].participants[{participant_index}] must be an object."
                )
            role = participant.get("raw_role", participant_index)
            add(participant, participant.get("role_description"), "role_embedding",
                f"facts[{index}].participants[{participant_index}] ({role}).role_description")
    return targets, texts


def select_device(torch: Any) -> str:
    if torch.cuda.is_available():
        return "cuda"
    mps = getattr(getattr(torch, "backends", None), "mps", None)
    if mps is not None and mps.is_available():
        return "mps"
    return "cpu"


def create_embeddings(texts: list[str], model_name: str, batch_size: int,
                      max_length: int) -> list[list[float]]:
    try:
        import torch
        from transformers import AutoConfig, AutoModel, AutoTokenizer
    except ImportError as exc:
        raise RuntimeError(
            "Embedding dependencies are missing. Install them with: "
            "python -m pip install -r requirements.txt"
        ) from exc

    device = select_device(torch)
    tokenizer = AutoTokenizer.from_pretrained(model_name)
    if model_name == DEFAULT_MODEL:
        model = AutoModel.from_pretrained(
            model_name,
            config=AutoConfig.from_pretrained(model_name),
            revision=DEFAULT_WEIGHTS_REVISION,
            use_safetensors=True,
        )
    else:
        model = AutoModel.from_pretrained(model_name)
    model.eval()
    model.to(device)

    vectors: list[list[float]] = []
    with torch.inference_mode():
        for start in range(0, len(texts), batch_size):
            batch = texts[start:start + batch_size]
            encoded = tokenizer(
                batch,
                padding=True,
                truncation=True,
                max_length=max_length,
                return_tensors="pt",
            )
            encoded = {key: value.to(device) for key, value in encoded.items()}
            output = model(**encoded)
            token_embeddings = output.last_hidden_state
            mask = encoded["attention_mask"].unsqueeze(-1).to(token_embeddings.dtype)
            pooled = (token_embeddings * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-9)
            vectors.extend(pooled.cpu().float().tolist())
    return vectors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input", type=Path,
        default=BASE_DIR / "validated_data" / "samplecase.json",
        help="Validated case JSON (default: validated_data/samplecase.json)",
    )
    parser.add_argument(
        "--vocabulary", type=Path,
        default=BASE_DIR / "Vocabulary_V1.json",
        help="Relationship and citation vocabulary (default: Vocabulary_V1.json)",
    )
    parser.add_argument("--env-file", type=Path, default=BASE_DIR / ".env",
                        help="Neo4j connection settings (default: .env)")
    parser.add_argument("--model", default=DEFAULT_MODEL,
                        help=f"Hugging Face model ID (default: {DEFAULT_MODEL})")
    parser.add_argument("--batch-size", type=int, default=8,
                        help="Number of texts embedded per model batch")
    parser.add_argument("--max-length", type=int, default=512,
                        help="Maximum token count per text; longer descriptions are truncated")
    args = parser.parse_args(argv)

    if args.batch_size < 1 or args.max_length < 1:
        print("--batch-size and --max-length must be positive integers.", file=sys.stderr)
        return 2
    try:
        case = load_case(args.input)
        targets, texts = collect_embedding_targets(case)
        vectors = create_embeddings(texts, args.model, args.batch_size, args.max_length)
        if len(targets) != len(vectors):
            raise RuntimeError("The model returned a different number of embeddings than inputs.")
        for target, vector in zip(targets, vectors):
            target["object"][target["field"]] = vector
        embedded_arrays = {
            "facts": case["facts"],
            "entities": case["entities"],
        }
        vocabulary = json.loads(args.vocabulary.read_text(encoding="utf-8"))
        from ingestion import ingest_case
        payload = ingest_case(embedded_arrays, case, vocabulary, args.env_file)
    except Exception as exc:
        print(f"Pipeline failed: {exc}", file=sys.stderr)
        return 2

    print(f"Case: {case.get('case_id', '(unknown)')}")
    print(f"Entities embedded: {len(case['entities'])}")
    print(f"Facts embedded: {len(case['facts'])}")
    print(f"Participant roles embedded: "
          f"{sum(len(f.get('participants', [])) for f in case['facts'])}")
    print(f"Relationships retained: {len(case['fact_relationships'])}")
    print(f"Citations retained: {len(case['citations'])}")
    print(f"Model: {args.model}")
    print("Embedding arrays passed to ingestion.py in memory.")
    print(f"Database: {payload['database']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
