import os
import sys
from collections import defaultdict
from math import log2

import torch

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)

from training.build_samples import build_ranker_samples
from training.dataset import FoodDecisionDataset
from training.gru_ranker import load_checkpoint
from backend.config import settings


def evaluate_ranker() -> dict[str, float]:
    model, vocab, max_len = load_checkpoint(
        settings.ranker_model_path,
        settings.ranker_vocab_path,
    )
    samples = build_ranker_samples()
    dataset = FoodDecisionDataset(samples, vocab=vocab, max_len=max_len)

    correct = 0
    total = 0
    positive_probs = []
    negative_probs = []
    grouped_items: dict[str, list[tuple[float, float]]] = defaultdict(list)

    with torch.no_grad():
        for sample, item in zip(samples, dataset):
            logits = model(
                item["context_ids"].unsqueeze(0),
                item["candidate_ids"].unsqueeze(0),
                item["numeric_features"].unsqueeze(0),
            )
            prob = float(torch.sigmoid(logits).item())
            pred = 1.0 if prob >= 0.5 else 0.0
            label = float(item["label"].item())
            correct += int(pred == label)
            total += 1
            if label == 1.0:
                positive_probs.append(prob)
            else:
                negative_probs.append(prob)
            group_id = sample.group_id or f"singleton-{total - 1}"
            grouped_items[group_id].append((prob, label))

    ranking_groups = [items for items in grouped_items.values() if any(label > 0 for _, label in items) and len(items) > 1]
    mrr = _compute_mrr(ranking_groups)
    ndcg_at_3 = _compute_ndcg_at_k(ranking_groups, k=3)

    return {
        "samples": float(total),
        "ranking_groups": float(len(ranking_groups)),
        "accuracy": round(correct / max(1, total), 4),
        "positive_mean_prob": round(sum(positive_probs) / max(1, len(positive_probs)), 4),
        "negative_mean_prob": round(sum(negative_probs) / max(1, len(negative_probs)), 4),
        "mrr": round(mrr, 4),
        "ndcg_at_3": round(ndcg_at_3, 4),
    }


def _compute_mrr(groups: list[list[tuple[float, float]]]) -> float:
    if not groups:
        return 0.0

    reciprocal_ranks = []
    for items in groups:
        ranked = sorted(items, key=lambda item: item[0], reverse=True)
        rr = 0.0
        for index, (_, label) in enumerate(ranked, start=1):
            if label > 0:
                rr = 1.0 / index
                break
        reciprocal_ranks.append(rr)
    return sum(reciprocal_ranks) / max(1, len(reciprocal_ranks))


def _compute_ndcg_at_k(groups: list[list[tuple[float, float]]], k: int) -> float:
    if not groups:
        return 0.0

    values = []
    for items in groups:
        ranked = sorted(items, key=lambda item: item[0], reverse=True)
        dcg = 0.0
        for index, (_, label) in enumerate(ranked[:k], start=1):
            dcg += (2 ** label - 1) / log2(index + 1)

        ideal = sorted((label for _, label in items), reverse=True)
        idcg = 0.0
        for index, label in enumerate(ideal[:k], start=1):
            idcg += (2 ** label - 1) / log2(index + 1)

        values.append(dcg / idcg if idcg > 0 else 0.0)

    return sum(values) / max(1, len(values))


if __name__ == "__main__":
    print(evaluate_ranker())
