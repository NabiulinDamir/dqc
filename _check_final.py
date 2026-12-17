import sys; sys.path.insert(0,'.')
from utils.Document import Document, BlockParsedType
from modules.parser.parsers.pdf_parser_new import PdfParser
from modules.classification.pipeline import get_classifier
from modules.blocks.merge import load_profiles, merge_spans

by_doc = {}
for name in ['дипломпдф', 'диплом (незакончил)']:
    doc = Document(f'data/input/{name}.pdf')
    doc.parse(PdfParser())
    doc.classify(get_classifier('ml'))
    blocks = merge_spans(doc, load_profiles())
    by_id = {b.id: b for b in doc.blocks}

    def text_of(block):
        parts = []
        for i in range(block.start_id, block.end_id + 1):
            b = by_id.get(i)
            if b is not None and b.parsed_type == BlockParsedType.TEXT:
                parts.append((getattr(b.parsed_data.data, 'text', '') or '').strip())
        return ' '.join(parts)

    print(f'=== {name}: блоков {len(blocks)} ===')
    checks = {
        'заголовок с переносом (3. Разработка...)': lambda t: t.startswith('3. Разработка клиентской части'),
        'оглавление 2.2 с переносом': lambda t: t.startswith('2.2 Сценарии использования'),
        'оглавление ПРИЛОЖЕНИЕ Д': lambda t: t.startswith('ПРИЛОЖЕНИЕ Д'),
        'оглавление ПРИЛОЖЕНИЕ Е': lambda t: t.startswith('ПРИЛОЖЕНИЕ Е'),
        'список 8.1 Вкладки': lambda t: t.startswith('8.1 Вкладки'),
        'список 8) Список заданий': lambda t: t.startswith('8) Список заданий'),
    }
    for label, cond in checks.items():
        hits = [b for b in blocks if cond(text_of(b))]
        for b in hits[:1]:
            print(f'  {label:42} -> тип {b.type:18} span-ов {b.span_count} | {text_of(b)[:64]!r}')
        if not hits:
            print(f'  {label:42} -> НЕ НАЙДЕНО')
