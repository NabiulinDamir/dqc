"""Пакет постобработки структурных блоков документа.

Содержит псевдометки границ блоков для обучения классификатора
(labels.py) и, на следующих этапах, склейку span-ов в блоки с отбраковкой
ложных смен класса.
"""
from .labels import annotate_starts, group_lines
from .merge import StructuralBlock, build_profiles, load_profiles, merge_spans, save_profiles

__all__ = [
    'annotate_starts', 'group_lines',
    'StructuralBlock', 'build_profiles', 'merge_spans',
    'save_profiles', 'load_profiles',
]
