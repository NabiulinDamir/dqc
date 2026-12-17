from typing import Any, Dict, List


from .rule_based import RuleBasedClassifier
from .ml_classifer_2 import MlClassifier
from .marker import MarkerClassifier

from utils.Document import DocumentBlock

def get_classifier(method: str):
    match(method):
        case "marker":
            return MarkerClassifier()
        case "ml":
            return MlClassifier()
        case "rule_based":
            return RuleBasedClassifier()
        case _:
            # Молча подставлять RuleBasedClassifier нельзя: у него сигнатура
            # classify(prev, curr, next), а Document.classify передаёт список
            # блоков — опечатка в имени метода превратилась бы в невнятный
            # TypeError далеко от места ошибки.
            raise ValueError(
                f"Неизвестный метод классификации: {method!r}. "
                f"Доступны: marker, ml, rule_based"
            )


def classify_blocks(blocks: List[DocumentBlock], method: str) -> List[DocumentBlock]:
    # Классифицируем все блоки в документе попарно.
    if not blocks: return []

    classifier = get_classifier(method)
    classifed_blocks = classifier.classify(blocks)

    return classifed_blocks


