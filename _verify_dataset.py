"""Проверка синтетического корпуса через конвейер проекта.

Смысл проверки не в «файл открылся», а в том, что парсер и MarkerClassifier
читают разметку ровно так, как задумано: все классы обнаруживаются, таблицы
и рисунки находятся, а текст не рассыпается на неадекватные по длине блоки.
"""
import collections
import sys

sys.path.insert(0, '.')
from utils.Document import Document
from modules.parser.parsers.pdf_parser_new import PdfParser
from modules.classification.marker import MarkerClassifier
from modules.classification.pipeline import get_classifier

PDF = 'data/train/marked/ВКР (синтетика, разметка).pdf'

doc = Document(PDF)
doc.parse(PdfParser())
doc.classify(get_classifier('marker'))

blocks = doc.blocks
types = collections.Counter(str(b.parsed_type).split('.')[-1] for b in blocks)
classes = collections.Counter(
    (b.classification_result.type.name if b.classification_result and b.classification_result.type else 'НЕТ КЛАССА')
    for b in blocks)
pages = {b.parsed_data.page_parameters.number for b in blocks}

print(f'блоков: {len(blocks)}   страниц: {max(pages)}   блоков на страницу: {len(blocks) / max(pages):.1f}')
print('типы блоков:', dict(types))
print('\nклассы:')
for name, count in classes.most_common():
    print(f'   {name:20} {count}')

text_blocks = [b for b in blocks if str(b.parsed_type).endswith('TEXT')]
labeled = [b for b in text_blocks if b.classification_result and b.classification_result.type]
print(f'\nтекстовых блоков: {len(text_blocks)}, с классом: {len(labeled)} '
      f'({len(labeled) / max(len(text_blocks), 1):.1%})')

print('\nдлина текстовых блоков (символов): '
      f'медиана {sorted(len(b.parsed_data.data.text or "") for b in text_blocks)[len(text_blocks) // 2]}, '
      f'макс {max(len(b.parsed_data.data.text or "") for b in text_blocks)}')

tables = [b for b in blocks if str(b.parsed_type).endswith('TABLE')]
cells = [b for b in blocks if str(b.parsed_type).endswith('TABLE_CELL')]
merged = sum(1 for t in tables for c in t.parsed_data.data.cells if c.is_merged)
detected = collections.Counter(t.parsed_data.data.detected_by for t in tables)
print(f'\nтаблиц: {len(tables)} (из них без рамок: {detected.get("grid", 0)}), '
      f'ячеек: {len(cells)}, объединённых: {merged}')

figures = [b for b in blocks if str(b.parsed_type).endswith('IMAGE')]
print(f'рисунков (IMAGE): {len(figures)}')

missing = set(classes) - {'НЕТ КЛАССА'}
expected = {'TEXT', 'HEADING', 'NUMBER_LIST_ITEM', 'MARKER_LIST_ITEM', 'TABLE_CAPTION',
            'IMAGE_CAPTION', 'FORMULA', 'FOOTER', 'CONTENT_ITEM', 'LISTING',
            'LISTING_CAPTION', 'LITERATURE_ITEM'}
print('\nпокрытие классов:', f'{len(missing & expected)}/{len(expected)}')
print('не найдено:', sorted(expected - missing) or 'нет')
print('лишние (не из схемы):', sorted(missing - expected) or 'нет')
