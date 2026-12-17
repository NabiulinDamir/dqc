"""Объективная проверка склейки: чистота блоков по ground-truth цвету."""
import collections
import pathlib
import sys

sys.path.insert(0, '.')
from utils.Document import Document, BlockParsedType
from modules.parser.parsers.pdf_parser_new import PdfParser
from modules.classification.pipeline import get_classifier
from modules.blocks.merge import load_profiles, merge_spans

FILES = [str(p) for p in sorted(pathlib.Path('data/train/marked').glob('*.pdf'))]

profiles = load_profiles()
ml = get_classifier('ml')
marker = get_classifier('marker')

for path in FILES:
    doc = Document(path)
    doc.parse(PdfParser())
    doc.classify(marker)          # ground truth из цвета
    gt = {b.id: (b.classification_result.type.name
                 if b.classification_result and b.classification_result.type else None)
          for b in doc.blocks}
    doc.classify(ml)              # предсказания модели для склейки
    blocks = merge_spans(doc, profiles)

    by_id = {b.id: b for b in doc.blocks}
    pure = collections.Counter()
    total = collections.Counter()
    for block in blocks:
        spans = [by_id[i] for i in range(block.start_id, block.end_id + 1) if i in by_id]
        text_spans = [s for s in spans if s.parsed_type == BlockParsedType.TEXT]
        if not text_spans:
            continue
        matches = sum(1 for s in text_spans if gt.get(s.id) == block.type)
        pure[block.type] += matches
        total[block.type] += len(text_spans)

    print(f'\n=== {pathlib.Path(path).name}: блоков {len(blocks)} ===')
    for name, count in total.most_common():
        print(f'  {name:20} span-ов {count:5}  чистота {pure[name] / count:6.0%}')
    overall_pure = sum(pure.values())
    overall_total = sum(total.values())
    print(f'  ИТОГО чистота блоков: {overall_pure / overall_total:.0%}')
