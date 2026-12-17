"""Проверка псевдометок is_start из modules/blocks/labels.py на корпусе."""
import collections
import pathlib
import sys

sys.path.insert(0, '.')
from utils.Document import Document
from modules.parser.parsers.pdf_parser_new import PdfParser
from modules.classification.pipeline import get_classifier
from modules.blocks.labels import annotate_starts, group_lines

FILES = ([str(p) for p in sorted(pathlib.Path('data/train/marked').glob('*.pdf'))]
         + [str(p) for p in sorted(pathlib.Path('data/input').glob('*.pdf'))])

for path in FILES:
    doc = Document(path)
    doc.parse(PdfParser())
    doc.classify(get_classifier('marker'))
    labels = annotate_starts(doc.blocks)
    lines = group_lines(doc.blocks)

    total = collections.Counter()
    starts = collections.Counter()
    for _, line in lines:
        first = line[0][1]
        result = first.classification_result
        label = (result.type.name if result and result.type else 'NONE')
        total[label] += 1
        if labels.get(first.id, 0):
            starts[label] += 1

    print(f'\n=== {pathlib.Path(path).name} ===')
    print(f'{"класс":20} {"строк":>6} {"начал":>6} {"доля":>7}')
    for label, count in total.most_common():
        print(f'{label:20} {count:6} {starts[label]:6} {starts[label] / count:7.0%}')
