"""Пакет классификации документов.

Поддерживаются подходы:
- marker: разметка по цвету шрифта (учительская разметка);
- ml: нейросетевой классификатор (CharCNN + BiLSTM), ml_classifer_2;
- rule_based: заглушка правил (сигнатура пока несовместима с pipeline).

ml_classifer.py (v1, TF-IDF) больше не импортируется на уровне пакета:
он тянет за собой pymorphy3/nltk/torch, из-за чего пакет не загружался,
хотя рабочая версия v2 этих зависимостей не требует.
"""

from .base import BaseClassifier, ClassificationResult
from .rule_based import RuleBasedClassifier
from .ml_classifer_2 import MlClassifier

__all__ = [
    "BaseClassifier",
    "ClassificationResult",
    "RuleBasedClassifier",
    "MlClassifier",
]
