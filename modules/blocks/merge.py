"""Склейка span-ов в структурные блоки с отбраковкой ложных смен класса.

Модель предсказывает тип и флаг «начало» для каждого span-а, но предсказание
шумное: внутрь текста может попасть фрагмент листинга или подписи. Поэтому
смена класса принимается только при согласии трёх сигналов:

* уверенность: confidence span-а выше порога;
* устойчивость: новый класс держится на следующем span-е (одиночный
  всплеск — шум классификации, а не смена);
* правдоподобность геометрии: признаки span-а ближе к профилю своего
  класса, чем к профилю предыдущего (профили строятся по размеченному
  корпусу).

Таблицы и рисунки считаются жёсткими границами: текст до и после них не
склеивается.
"""
import json
import os
from dataclasses import dataclass
from typing import Dict, List, Optional

import numpy as np

from utils.Document import Document, BlockParsedType
from .labels import group_lines

CONF_THRESHOLD = 0.5     # минимальная уверенность для принятия смены класса
PLAUSIBILITY_MARGIN = 0.8  # во сколько раз профиль нового класса должен быть лучше

# Классы, внутри которых абзац отделяется отступом новой строки.
PARAGRAPH_CLASSES = frozenset({'TEXT', 'LITERATURE_ITEM'})
INDENT_SPLIT_TOL = 0.04  # отступ, с которого строка считается началом абзаца

def starts_lowercase(block) -> bool:
    """Строка начинается со строчной буквы — это продолжение предыдущего
    блока. Абзац, пункт списка и заголовок начинаются с заглавной буквы,
    цифры или знака маркера; строчная буква в начале строки в кириллической
    типографике встречается только как перенос предыдущего блока.
    """
    text = (getattr(block.parsed_data.data, 'text', '') or '').strip()
    for ch in text:
        if ch.isspace():
            continue
        return ch.isalpha() and ch.islower()
    return False

PROFILES_PATH = 'modules/classification/model/block_profiles.json'


@dataclass
class StructuralBlock:
    """Структурный блок: ссылка на первый и последний span-ы, не сами span-ы."""
    start_id: int
    end_id: int
    type: str
    span_count: int
    confidence: float
    corrections: int = 0


def build_profiles(docs) -> Dict[str, np.ndarray]:
    """Среднее и отклонение скалярных признаков по каждому классу корпуса."""
    accum: Dict[str, List[np.ndarray]] = {}
    for doc in docs:
        for block in doc.blocks:
            result = block.classification_result
            if (block.parsed_type != BlockParsedType.TEXT or result is None
                    or result.type is None or block.normalized_data is None):
                continue
            accum.setdefault(result.type.name, []).append(
                np.asarray(block.normalized_data.to_vector(), dtype=np.float32))

    profiles = {}
    for name, vectors in accum.items():
        matrix = np.stack(vectors)
        profiles[name] = (matrix.mean(axis=0), matrix.std(axis=0) + 1e-6)
    return profiles


def _plausibility(features, predicted, current, profiles) -> bool:
    """Признаки span-а должны объясняться его классом лучше, чем текущим."""
    if profiles is None or predicted not in profiles or current not in profiles:
        return True
    mean_new, std_new = profiles[predicted]
    mean_cur, std_cur = profiles[current]
    score_new = float(np.mean(np.abs((features - mean_new) / std_new)))
    score_cur = float(np.mean(np.abs((features - mean_cur) / std_cur)))
    return score_new < score_cur * PLAUSIBILITY_MARGIN


def merge_spans(doc: Document, profiles: Optional[Dict[str, np.ndarray]] = None,
                conf_threshold: float = CONF_THRESHOLD) -> List[StructuralBlock]:
    """Склеивает span-ы в структурные блоки по порядку чтения."""
    blocks: List[StructuralBlock] = []

    start_span = None
    block_type = None
    count = 0
    confidences: List[float] = []
    corrections = 0

    def close():
        nonlocal start_span, block_type, count, confidences, corrections
        if start_span is not None:
            blocks.append(StructuralBlock(
                start_id=start_span.id,
                end_id=last_id,
                type=block_type,
                span_count=count,
                confidence=min(confidences) if confidences else 0.0,
                corrections=corrections,
            ))
        start_span = None
        block_type = None
        count = 0
        confidences = []
        corrections = 0

    last_id = None
    sequence = list(doc.blocks)

    # Граница блока может приходиться только на начало визуальной строки:
    # абзац, пункт списка и заголовок начинаются с новой строки. Разрез
    # посередине строки рвал бы одну строку на несколько блоков.
    line_heads = set()
    for _, line in group_lines(doc.blocks):
        head = min(line, key=lambda item: item[0].left)[1]
        line_heads.add(head.id)

    for index, block in enumerate(sequence):
        result = block.classification_result
        is_text = (block.parsed_type == BlockParsedType.TEXT
                   and result is not None and result.type is not None)

        if not is_text:
            # таблица или рисунок — жёсткая граница между текстовыми блоками
            close()
            last_id = block.id
            continue

        predicted = result.type.name
        confidence = float(result.confidence or 0.0)
        features = (np.asarray(block.normalized_data.to_vector(), dtype=np.float32)
                    if block.normalized_data is not None else None)
        is_head = block.id in line_heads

        if start_span is None:
            start_span, block_type = block, predicted
            count, confidences, corrections = 1, [confidence], 0
            last_id = block.id
            continue

        # Перенос строки с продолжением (строчная буква в начале) того же
        # класса не может начинать блок — каким бы уверенным ни был
        # предсказанный «старт». Для другого класса правило не применяется:
        # строки листинга («return …») тоже начинаются со строчной.
        if is_head and predicted == block_type and starts_lowercase(block):
            count += 1
            confidences.append(confidence)
            last_id = block.id
            continue

        # Абзац отделяется отступом: строка с абзацного отступа внутри
        # текстового блока начинает новый абзац.
        nd = block.normalized_data
        paragraph_indent = (
            is_head
            and predicted in PARAGRAPH_CLASSES
            and nd is not None
            and (nd.relative_indent_left or 0.0) > INDENT_SPLIT_TOL
        )
        if (is_head and result.is_start) or (
                paragraph_indent and block_type in PARAGRAPH_CLASSES):
            close()
            start_span, block_type = block, predicted
            count, confidences, corrections = 1, [confidence], 0
            last_id = block.id
            continue

        if predicted == block_type:
            count += 1
            confidences.append(confidence)
            last_id = block.id
            continue

        # кандидат на смену класса: проверяем три сигнала
        next_block = sequence[index + 1] if index + 1 < len(sequence) else None
        persistent = (
            next_block is not None
            and next_block.parsed_type == BlockParsedType.TEXT
            and next_block.classification_result is not None
            and next_block.classification_result.type is not None
            and not next_block.classification_result.is_start
            and next_block.classification_result.type.name == predicted
        )
        plausible = (features is None or _plausibility(
            features, predicted, block_type, profiles))

        if confidence >= conf_threshold and persistent and plausible and is_head:
            close()
            start_span, block_type = block, predicted
            count, confidences, corrections = 1, [confidence], 0
            last_id = block.id
        else:
            # смена класса отброшена как шум: span остаётся в текущем блоке
            corrections += 1
            count += 1
            confidences.append(confidence)
            last_id = block.id

    close()
    return blocks


def save_profiles(profiles: Dict[str, tuple], path: str = PROFILES_PATH) -> None:
    payload = {name: {'mean': mean.tolist(), 'std': std.tolist()}
               for name, (mean, std) in profiles.items()}
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as handle:
        json.dump(payload, handle)


def load_profiles(path: str = PROFILES_PATH) -> Optional[Dict[str, tuple]]:
    if not os.path.exists(path):
        return None
    with open(path, 'r', encoding='utf-8') as handle:
        payload = json.load(handle)
    return {name: (np.array(value['mean'], dtype=np.float32),
                   np.array(value['std'], dtype=np.float32))
            for name, value in payload.items()}
