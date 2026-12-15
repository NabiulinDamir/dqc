import time
from typing import Any, Dict, List, Optional

from ..document import (
    DocumentBlock,
    Document
)

# ============================================================
# region MlClassifier
# ============================================================

class MlClassifier():

    def __init__(self):
        super().__init__(name="ml")
        self.model = None
        self.encoder = None
        self.path_classifer = None





    def train(self, docs: List[Document]) -> None:
        return None

    def classify_blocks(self, blocks: List[DocumentBlock]) -> List[DocumentBlock]:
        return None
        

    def test(self, docs: List[Document]) -> None:
        return None
        
# ============================================================
# region BiLSTM
# ============================================================
import os
import json
import torch
import torch.nn as nn
import numpy as np

class BiLSTM(nn.Module):
    def __init__(
        self,
        num_classes: int,
        scalars_dim: int,
        hidden_dim: int = 64,
        char_out_dim: int = 128,
        char_emb_dim: int = 32,
        max_chars: int = 80,
        dropout: float = 0.3,
    ):
        super().__init__()

# ============================================================
# region CharCNNEncoder
# ============================================================

class CharCNNEncoder(nn.Module):

    def __init__(
        self,
        max_chars: int = 80,
        char_emb_dim: int = 32,
        out_dim: int = 128,
        kernel_sizes: tuple = (3, 5, 7),
        dropout: float = 0.2,
    ):
        super().__init__()
        self.max_chars = max_chars
        self.out_dim = out_dim

        # Байтовый словарь: 0 = PAD, 1..255 = байты
        self.char_emb = nn.Embedding(256, char_emb_dim, padding_idx=0)

        # По одной свёртке на каждое ядро
        per_kernel = out_dim // len(kernel_sizes)
        self.convs = nn.ModuleList([
            nn.Conv1d(char_emb_dim, per_kernel, kernel_size=k, padding=k // 2)
            for k in kernel_sizes
        ])
        # Добиваем размерность, если out_dim не делится нацело
        self._pad_dim = out_dim - per_kernel * len(kernel_sizes)
        self.dropout = nn.Dropout(dropout)