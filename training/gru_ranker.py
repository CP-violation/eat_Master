import json
from pathlib import Path

import torch
from torch import nn

from training.dataset import CharVocab


class GRURanker(nn.Module):
    def __init__(
        self,
        vocab_size: int,
        numeric_dim: int,
        embedding_dim: int = 64,
        hidden_dim: int = 64,
        dropout: float = 0.15,
        pad_idx: int = 0,
    ):
        super().__init__()
        self.embedding = nn.Embedding(vocab_size, embedding_dim, padding_idx=pad_idx)
        self.context_gru = nn.GRU(embedding_dim, hidden_dim, batch_first=True)
        self.candidate_gru = nn.GRU(embedding_dim, hidden_dim, batch_first=True)
        self.mlp = nn.Sequential(
            nn.Linear(hidden_dim * 2 + numeric_dim, hidden_dim),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim, 1),
        )

    def _encode_sequence(self, token_ids: torch.Tensor, gru: nn.GRU) -> torch.Tensor:
        embedded = self.embedding(token_ids)
        _, hidden = gru(embedded)
        return hidden[-1]

    def forward(
        self,
        context_ids: torch.Tensor,
        candidate_ids: torch.Tensor,
        numeric_features: torch.Tensor,
    ) -> torch.Tensor:
        context_vec = self._encode_sequence(context_ids, self.context_gru)
        candidate_vec = self._encode_sequence(candidate_ids, self.candidate_gru)
        features = torch.cat([context_vec, candidate_vec, numeric_features], dim=1)
        logits = self.mlp(features).squeeze(1)
        return logits


def save_checkpoint(
    model: GRURanker,
    vocab: CharVocab,
    model_path: str,
    vocab_path: str,
    numeric_dim: int,
    max_len: int,
) -> None:
    model_path_obj = Path(model_path)
    vocab_path_obj = Path(vocab_path)
    model_path_obj.parent.mkdir(parents=True, exist_ok=True)
    vocab_path_obj.parent.mkdir(parents=True, exist_ok=True)

    torch.save(
        {
            "state_dict": model.state_dict(),
            "numeric_dim": numeric_dim,
            "max_len": max_len,
            "vocab_size": len(vocab),
            "pad_idx": vocab.pad_idx,
        },
        model_path_obj,
    )

    vocab_path_obj.write_text(
        json.dumps(vocab.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_checkpoint(model_path: str, vocab_path: str, device: str = "cpu") -> tuple[GRURanker, CharVocab, int]:
    checkpoint = torch.load(model_path, map_location=device)
    vocab_data = json.loads(Path(vocab_path).read_text(encoding="utf-8"))
    vocab = CharVocab.from_dict(vocab_data)

    model = GRURanker(
        vocab_size=checkpoint["vocab_size"],
        numeric_dim=checkpoint["numeric_dim"],
        pad_idx=checkpoint["pad_idx"],
    )
    model.load_state_dict(checkpoint["state_dict"])
    model.to(device)
    model.eval()
    return model, vocab, int(checkpoint["max_len"])
