import random
import os
import sys
from collections import Counter

import torch
from torch import nn
from torch.utils.data import DataLoader, random_split

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)

from backend.config import settings
from training.build_samples import build_ranker_samples
from training.dataset import FoodDecisionDataset, samples_to_vocab
from training.gru_ranker import GRURanker, save_checkpoint


def _set_seed(seed: int = 42) -> None:
    random.seed(seed)
    torch.manual_seed(seed)


def train_ranker(
    epochs: int = 12,
    batch_size: int = 16,
    learning_rate: float = 1e-3,
) -> dict[str, float]:
    _set_seed()
    samples = build_ranker_samples()
    if len(samples) < 8:
        raise RuntimeError("训练样本不足，至少需要 8 条已接受/已拒绝的推荐记录。")
    source_counter = Counter(sample.source or "unknown" for sample in samples)
    group_ids = {sample.group_id for sample in samples if sample.group_id}

    vocab = samples_to_vocab(samples)
    dataset = FoodDecisionDataset(samples, vocab=vocab)
    train_size = max(1, int(len(dataset) * 0.8))
    val_size = len(dataset) - train_size

    if val_size == 0:
        train_size = len(dataset) - 1
        val_size = 1

    train_dataset, val_dataset = random_split(
        dataset,
        [train_size, val_size],
        generator=torch.Generator().manual_seed(42),
    )

    train_loader = DataLoader(train_dataset, batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(val_dataset, batch_size=batch_size, shuffle=False)

    numeric_dim = len(samples[0].numeric_features)
    model = GRURanker(vocab_size=len(vocab), numeric_dim=numeric_dim, pad_idx=vocab.pad_idx)
    optimizer = torch.optim.Adam(model.parameters(), lr=learning_rate)
    criterion = nn.BCEWithLogitsLoss()

    best_val_loss = float("inf")
    best_train_acc = 0.0
    best_val_acc = 0.0

    for _ in range(epochs):
        model.train()
        train_correct = 0
        train_total = 0

        for batch in train_loader:
            optimizer.zero_grad()
            logits = model(
                batch["context_ids"],
                batch["candidate_ids"],
                batch["numeric_features"],
            )
            loss = criterion(logits, batch["label"])
            loss.backward()
            optimizer.step()

            preds = (torch.sigmoid(logits) >= 0.5).float()
            train_correct += int((preds == batch["label"]).sum().item())
            train_total += int(batch["label"].numel())

        model.eval()
        val_loss_sum = 0.0
        val_correct = 0
        val_total = 0
        with torch.no_grad():
            for batch in val_loader:
                logits = model(
                    batch["context_ids"],
                    batch["candidate_ids"],
                    batch["numeric_features"],
                )
                loss = criterion(logits, batch["label"])
                val_loss_sum += float(loss.item()) * int(batch["label"].numel())
                preds = (torch.sigmoid(logits) >= 0.5).float()
                val_correct += int((preds == batch["label"]).sum().item())
                val_total += int(batch["label"].numel())

        avg_val_loss = val_loss_sum / max(1, val_total)
        train_acc = train_correct / max(1, train_total)
        val_acc = val_correct / max(1, val_total)

        if avg_val_loss <= best_val_loss:
            best_val_loss = avg_val_loss
            best_train_acc = train_acc
            best_val_acc = val_acc
            save_checkpoint(
                model,
                vocab,
                settings.ranker_model_path,
                settings.ranker_vocab_path,
                numeric_dim=numeric_dim,
                max_len=dataset.max_len,
            )

    return {
        "samples": float(len(samples)),
        "groups": float(len(group_ids)),
        "direct_samples": float(source_counter.get("direct_feedback", 0)),
        "snapshot_samples": float(
            source_counter.get("accepted_snapshot_positive", 0)
            + source_counter.get("accepted_snapshot_negative", 0)
        ),
        "pairwise_session_samples": float(
            source_counter.get("session_accept_positive", 0)
            + source_counter.get("session_rejected_negative", 0)
        ),
        "train_accuracy": round(best_train_acc, 4),
        "val_accuracy": round(best_val_acc, 4),
        "val_loss": round(best_val_loss, 4),
    }


if __name__ == "__main__":
    metrics = train_ranker()
    print(metrics)
