from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Iterable, Optional

try:
    import torch
    from torch.utils.data import Dataset
except Exception:
    torch = None
    Dataset = object

from backend.schemas import CandidateFood, ParsedIntent


SPECIAL_TOKENS = ["<pad>", "<unk>"]


def parse_style_tags(style_tags_json: Optional[str]) -> list[str]:
    if not style_tags_json:
        return []

    try:
        value = json.loads(style_tags_json)
        if isinstance(value, list):
            return [str(x).strip() for x in value if str(x).strip()]
    except Exception:
        pass

    return [x.strip() for x in style_tags_json.split(",") if x.strip()]


def dedupe_keep_order(items: Iterable[str]) -> list[str]:
    seen = set()
    result = []
    for item in items:
        text = str(item).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


def normalize_text(text: str) -> str:
    return " ".join(text.replace("\n", " ").split())


def tokenize_text(text: str) -> list[str]:
    cleaned = normalize_text(text)
    return [ch for ch in cleaned if not ch.isspace()]


def build_context_text(intent: ParsedIntent, recent_categories: list[str], user_text: str) -> str:
    fields = [
        f"用户输入 {user_text.strip()}",
        f"餐别 {intent.meal_time or 'unknown'}",
        f"情绪 {intent.emotion or 'none'}",
        f"偏好 {' '.join(intent.prefer_tags) if intent.prefer_tags else 'none'}",
        f"避开 {' '.join(intent.avoid_tags) if intent.avoid_tags else 'none'}",
        f"最近常吃 {' '.join(recent_categories) if recent_categories else 'none'}",
        f"备注 {intent.comment or user_text.strip()}",
    ]

    if intent.budget_max is not None:
        fields.append(f"预算上限 {intent.budget_max:.0f}")
    else:
        fields.append("预算上限 none")

    return normalize_text(" ; ".join(fields))


def build_candidate_text(food: CandidateFood) -> str:
    tags = " ".join(parse_style_tags(food.style_tags_json)) or "none"
    description = food.description or ""
    return normalize_text(
        f"菜名 {food.food_name} ; 类别 {food.category} ; 餐别 {food.meal_type} ; "
        f"标签 {tags} ; 描述 {description}"
    )


def build_numeric_features(
    food: CandidateFood,
    intent: ParsedIntent,
    recent_categories: list[str],
) -> list[float]:
    tags = parse_style_tags(food.style_tags_json)
    budget_max = float(intent.budget_max) if intent.budget_max is not None else 0.0
    budget_gap = budget_max - float(food.price) if intent.budget_max is not None else 0.0
    repeat_count = float(recent_categories.count(food.category))
    prefer_overlap = float(sum(1 for tag in intent.prefer_tags if tag in tags))
    avoid_overlap = float(sum(1 for tag in intent.avoid_tags if tag in tags or tag == food.category))

    return [
        float(food.price) / 100.0,
        budget_max / 100.0,
        budget_gap / 100.0,
        1.0 if intent.meal_time == food.meal_type else 0.0,
        float(food.is_hot_food),
        1.0 if "热食" in intent.prefer_tags and food.is_hot_food == 1 else 0.0,
        1.0 if "冷食" in intent.avoid_tags and food.is_hot_food == 0 else 0.0,
        1.0 if food.category in intent.avoid_tags else 0.0,
        repeat_count / 5.0,
        prefer_overlap / 5.0,
        avoid_overlap / 5.0,
        1.0 if intent.emotion == "reward" else 0.0,
        1.0 if intent.emotion == "overtime" else 0.0,
        1.0 if intent.emotion == "lazy" else 0.0,
        1.0 if intent.emotion == "healthy" else 0.0,
        1.0 if intent.emotion == "comfort" else 0.0,
    ]


@dataclass
class RankerSample:
    context_text: str
    candidate_text: str
    numeric_features: list[float]
    label: float
    group_id: Optional[str] = None
    source: Optional[str] = None


class CharVocab:
    def __init__(self, stoi: Optional[dict[str, int]] = None):
        self.stoi = stoi or {token: idx for idx, token in enumerate(SPECIAL_TOKENS)}
        self.itos = {idx: token for token, idx in self.stoi.items()}

    @property
    def pad_idx(self) -> int:
        return self.stoi["<pad>"]

    @property
    def unk_idx(self) -> int:
        return self.stoi["<unk>"]

    def __len__(self) -> int:
        return len(self.stoi)

    def fit(self, texts: Iterable[str]) -> None:
        for text in texts:
            for token in tokenize_text(text):
                if token not in self.stoi:
                    idx = len(self.stoi)
                    self.stoi[token] = idx
                    self.itos[idx] = token

    def encode(self, text: str, max_len: int) -> list[int]:
        tokens = tokenize_text(text)[:max_len]
        encoded = [self.stoi.get(token, self.unk_idx) for token in tokens]
        if len(encoded) < max_len:
            encoded.extend([self.pad_idx] * (max_len - len(encoded)))
        return encoded

    def to_dict(self) -> dict[str, int]:
        return dict(self.stoi)

    @classmethod
    def from_dict(cls, data: dict[str, int]) -> "CharVocab":
        return cls(stoi={str(k): int(v) for k, v in data.items()})


class FoodDecisionDataset(Dataset):
    def __init__(self, samples: list[RankerSample], vocab: CharVocab, max_len: int = 96):
        self.samples = samples
        self.vocab = vocab
        self.max_len = max_len

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int) -> dict[str, torch.Tensor]:
        if torch is None:
            raise RuntimeError("torch is required to materialize FoodDecisionDataset tensors")

        sample = self.samples[idx]
        return {
            "context_ids": torch.tensor(
                self.vocab.encode(sample.context_text, self.max_len),
                dtype=torch.long,
            ),
            "candidate_ids": torch.tensor(
                self.vocab.encode(sample.candidate_text, self.max_len),
                dtype=torch.long,
            ),
            "numeric_features": torch.tensor(sample.numeric_features, dtype=torch.float32),
            "label": torch.tensor(sample.label, dtype=torch.float32),
        }


def samples_to_vocab(samples: list[RankerSample]) -> CharVocab:
    vocab = CharVocab()
    vocab.fit([sample.context_text for sample in samples])
    vocab.fit([sample.candidate_text for sample in samples])
    return vocab
