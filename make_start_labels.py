"""Правилоориентированная расстановка меток «начало блока» для датасета.

Читает размеченный корпус data/train/marked, разбирает и классифицирует его
по цвету (MarkerClassifier), затем правилом (modules.blocks.labels) проставляет
метку is_start каждому текстовому span-у. Результат сохраняется в
data/train/start_labels.json и используется обучением (MlClassifier.train).

Метка is_start=1 означает «этот span начинает структурный блок»:
  * атомарные классы (заголовок, подписи, формула, колонтитул, пункт содержания)
    — каждая строка является началом;
  * списки — начало по маркеру пункта или возврату левого края к поля списка;
  * многострочные — начало по абзацному отступу / разрыву / смене класса.

Запуск:  python make_start_labels.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, ".")

from utils.Document import Document, BlockParsedType
from modules.parser.parsers.pdf_parser_new import PdfParser
from modules.classification.pipeline import get_classifier
from modules.blocks.labels import annotate_starts

TRAIN_DIR = "data/train/marked"
OUT_PATH = "data/train/start_labels.json"


def main() -> None:
    classifier = get_classifier("marker")
    result = {}

    for path in sorted(Path(TRAIN_DIR).glob("*.pdf")):
        doc = Document(str(path))
        doc.parse(PdfParser())
        doc.classify(classifier)

        labels = annotate_starts(doc.blocks)
        text_ids = [
            block.id for block in doc.blocks
            if block.parsed_type == BlockParsedType.TEXT
            and block.classification_result is not None
        ]
        doc_labels = {str(span_id): int(labels.get(span_id, 0)) for span_id in text_ids}
        result[doc.name] = doc_labels

        starts = sum(doc_labels.values())
        share = starts / max(len(text_ids), 1)
        print(f"{doc.name}: текстовых span-ов {len(text_ids)}, "
              f"начал {starts} ({share:.1%})")

    with open(OUT_PATH, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=1)

    total = sum(len(labels) for labels in result.values())
    total_starts = sum(sum(labels.values()) for labels in result.values())
    print(f"\nСохранено: {OUT_PATH}")
    print(f"Документов: {len(result)} | span-ов: {total} | начал: {total_starts} "
          f"({total_starts / max(total, 1):.1%})")


if __name__ == "__main__":
    main()