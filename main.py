import argparse
import json
import sys
import time
from pathlib import Path
from typing import List
import torch
import numpy as np
import random
import webbrowser
import os

from utils.Document import DocumentBlock, Document
from utils.utils import CustomEncoder

# Настройка путей проекта
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from modules.parser.pipeline import get_parser
from modules.classification.pipeline import get_classifier
from modules.markup.pipeline import get_marker


def main():
    parser = argparse.ArgumentParser(description="Главный запускной файл системы")
    parser.add_argument(
        "file_path",
        nargs="?",
        default=str(PROJECT_ROOT / "data/input" / "дипломпдф.pdf"),
        help="Путь к документу",
    )
    parser.add_argument(
        "--output-dir",
        default=str(PROJECT_ROOT / "data/output"),
        help="Путь для сохранения результатов",
    )
    parser.add_argument(
        '--train',
        action='store_true',
        help='Запустит обучение модели на всех документах в data/train'
    )
    parser.add_argument(
        '--test',
        action='store_true',
        help='Запустит ntcn модели на всех документах в data/test'
    )
    parser.add_argument(
        '--parse',
        action='store_true',
        help='Распарсит все документы в parser_result.json из data/input '
    )
    parser.add_argument(
        '--classify',
        action='store_true',
        help='Классифицирует ml классификатором данные из classify_result.json'
    )
    parser.add_argument(
        '--mark',
        action='store_true',
        help='Маркирует документы data/input из classify_result.json'
    )
    parser.add_argument(
        '--blocks',
        action='store_true',
        help='Склеивает span-ы в структурные блоки и сохраняет blocks_result.json'
    )

    set_seed(42)
    args = parser.parse_args()
    start_time = time.time()

    if args.train:
        train_ml_classifer("data/train") 

    if args.test:
        test_ml_classifer("data/test")

    all_documents: List[Document] = get_docs_from_folder("data/input")

    if args.parse:
        file_path = args.output_dir + "/parser_result.json"
        parse_all_documents(all_documents, file_path)

    if args.classify:
        file_path = args.output_dir + "/classify_result.json"
        classify_all_documents(all_documents, file_path)

    if args.mark:
        file_path = args.output_dir
        mark_all_documents(all_documents, file_path, open_after=True)

    if args.blocks:
        file_path = args.output_dir + "/blocks_result.json"
        build_structural_blocks(all_documents, file_path)

    print(f"[TIMING] Общее время выполнения: {time.time() - start_time:.2f} с")


def build_structural_blocks(all_documents: List[Document], save_path: str):
    """Разбор, классификация и склейка span-ов в структурные блоки."""
    from modules.blocks.merge import (
        build_profiles, load_profiles, merge_spans, save_profiles,
    )

    profiles = load_profiles()
    if profiles is None:
        print("[INFO] Профили классов не найдены — строю по размеченному корпусу")
        marked = get_docs_from_folder("data/train/marked")
        marker_classifer = get_classifier("marker")
        for document in marked:
            document.parse(get_parser(document.path))
            document.classify(marker_classifer)
        profiles = build_profiles(marked)
        save_profiles(profiles)

    start_time = time.time()
    print("[INFO] Склейка span-ов в структурные блоки")
    classifier = get_classifier("ml")
    marker = get_marker()
    output_dir = Path(save_path).parent
    results = []
    for document in all_documents:
        document.parse(get_parser(document.path))
        document.classify(classifier)
        blocks = merge_spans(document, profiles)

        blocks_path = output_dir / f"{document.name}_blocks.pdf"
        marker.markup_blocks(document, blocks, document.path, str(blocks_path))
        print(f"  маркировка блоков: {blocks_path.name}")

        text_spans = sum(1 for block in document.blocks
                         if block.parsed_type.name == 'TEXT')
        corrections = sum(block.corrections for block in blocks)
        multi = sum(1 for block in blocks if block.span_count > 1)
        print(f"  {document.name}: span-ов {text_spans}, блоков {len(blocks)} "
              f"(многоспаных {multi}, отброшено смен класса {corrections})")
        for block in blocks[:10]:
            print(f"     {block.type:20} id {block.start_id:>5}-{block.end_id:>5} "
                  f"span-ов {block.span_count:>3}  отброшено {block.corrections}")
        results.append({'name': document.name, 'blocks': blocks})

    save_json(Path(save_path), results)
    print(f"[TIMING] Склейка завершена за {time.time() - start_time:.2f} с")


def parse_all_documents(all_documents: List[Document], save_path: str):
    start_time = time.time()
    print("[INFO] Начало парсинга")
    for document in all_documents:
        document.parse(get_parser(document.path))
    save_json(Path(save_path), all_documents)
    print(f"[TIMING] Парсинг завершен за {time.time() - start_time:.2f} с")


def classify_all_documents(all_documents: List[Document], save_path: str):
    start_time = time.time()
    print("[INFO] Начало классификации")
    for document in all_documents:
        document.classify(get_classifier("ml"))
    save_json(Path(save_path), all_documents)
    print(f"[TIMING] Классификация завершена за {time.time() - start_time:.2f} с")


def mark_all_documents(all_documents: List[Document], save_path: str, open_after: bool = False):
    start_time = time.time()
    print("[INFO] Начало маркировки")
    for index, document in enumerate(all_documents):
        file_path = save_path + f"/{document.name}_classify.pdf"
        document.markup(marker= get_marker(), output_path= file_path)
        # if open_after: webbrowser.open(f"file:///{os.path.abspath(file_path)}")
    print(f"[TIMING] Маркировка завершена за {time.time() - start_time:.2f} с")


def train_ml_classifer(folder: str):
    start_time = time.time()
    print("[INFO] Начало обучения")
    start_time = time.time()
    all_documents = get_docs_from_folder(folder + "/marked")
    marker_classifer = get_classifier("marker")
    ml_classifer = get_classifier("ml")

    for document in all_documents:
        document.parse(get_parser(document.path))
        document.classify(marker_classifer)

    save_json(Path("data/output/train_blocks_classiffy.json"), all_documents)
    ml_classifer.train(all_documents)

    print(f"[TIMING] Обучение завершено за {time.time() - start_time:.2f} с")

def test_ml_classifer(folder: str):
    start_time = time.time()
    print("[INFO] Начало тестирования")
    all_documents = get_docs_from_folder(folder)
    marker_classifer = get_classifier("marker")
    ml_classifer = get_classifier("ml")
    for document in all_documents:
        document.parse(get_parser(document.path))
        document.classify(marker_classifer)
    
    ml_classifer.test(all_documents)

    print(f"[TIMING] Тестирование завершено за {time.time() - start_time:.2f} с")


def get_docs_from_folder(path: str) -> List[Document]:
    result: List[Document] = []
    folder_marker = Path(path)
    pdf_files = list(folder_marker.glob("*.pdf"))
    if(len(pdf_files) < 1): print("[WARN] Дирректория input пустая")
    for file in pdf_files:
        new_document = Document(file)
        result.append(new_document)
    return result


def save_json(path: str | Path, data):
    target_path = Path(path)
    # Создаем папку, если её нет (например, data/output/)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    
    with target_path.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=4, cls=CustomEncoder)


def set_seed(seed=42):
    """Фиксирует все сиды для воспроизводимости результатов."""
    # 1. Стандартные модули Python
    random.seed(seed)
    
    # 2. NumPy (используется в парсере и ML)
    np.random.seed(seed)
    
    # 3. PyTorch
    torch.manual_seed(seed)
    
    # 4. PyTorch для GPU (если есть видеокарта)
    if torch.cuda.is_available():
        torch.cuda.manual_seed(seed)
        torch.cuda.manual_seed_all(seed)
        
    # 5. Отключаем недетерминированные алгоритмы cuDNN (может немного замедлить, но даст точное повторение)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False
    
    # 6. Переменная окружения для полной детерминированности
    os.environ['PYTHONHASHSEED'] = str(seed)

if __name__ == "__main__":
    main()
