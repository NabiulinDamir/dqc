"""Сравнение синтетики с реальным корпусом по гранулярности блоков."""
import collections
import sys

sys.path.insert(0, '.')
from utils.Document import Document
from modules.parser.parsers.pdf_parser_new import PdfParser
from modules.classification.pipeline import get_classifier

FILES = [
    ('синтетика', 'data/train/marked/ВКР (синтетика, разметка).pdf'),
    ('реальный диплом', 'data/input/дипломпдф.pdf'),
    ('реальный размеченный', 'data/train/marked/диплом (разметка).pdf'),
]

for label, path in FILES:
    doc = Document(path)
    doc.parse(PdfParser())
    try:
        doc.classify(get_classifier('marker'))
    except Exception as exc:
        print(f'{label}: классификация не выполнена ({exc})')

    blocks = doc.blocks
    text = [b for b in blocks if str(b.parsed_type).endswith('TEXT')]
    lengths = sorted(len(b.parsed_data.data.text or '') for b in text)
    unlabeled = [b for b in blocks if not (b.classification_result and b.classification_result.type)]
    unlabeled_types = collections.Counter(str(b.parsed_type).split('.')[-1] for b in unlabeled)
    pages = max((b.parsed_data.page_parameters.number for b in blocks), default=1)

    print(f'\n=== {label} ===')
    print(f'  блоков {len(blocks)}, страниц {pages}, на страницу {len(blocks) / pages:.1f}')
    print(f'  текстовых {len(text)}, длина: медиана {lengths[len(lengths) // 2]}, '
          f'75-й перцентиль {lengths[int(len(lengths) * 0.75)]}, макс {lengths[-1]}')
    print(f'  без класса: {len(unlabeled)} {dict(unlabeled_types)}')
    tables = [b for b in blocks if str(b.parsed_type).endswith('TABLE')]
    figures = [b for b in blocks if str(b.parsed_type).endswith('IMAGE')]
    print(f'  таблиц {len(tables)}, рисунков {len(figures)}')

    total_chars = sum(len(b.parsed_data.data.text or '') for b in text)
    mean_len = total_chars / max(len(text), 1)
    print(f'  знаков всего {total_chars}, на страницу {total_chars / pages:.0f}, '
          f'средняя длина блока {mean_len:.1f}')
    words = [len((b.parsed_data.data.text or '').split()) for b in text]
    print(f'  слов в блоке: медиана {sorted(words)[len(words) // 2]}, '
          f'однословных {sum(1 for w in words if w == 1)} из {len(words)}')

