import sys; sys.path.insert(0,'.')
from utils.Document import Document, BlockParsedType
from modules.parser.parsers.pdf_parser_new import PdfParser
from modules.classification.pipeline import get_classifier
from modules.blocks.merge import load_profiles, merge_spans

doc = Document('data/input/дипломпдф.pdf')
doc.parse(PdfParser())
doc.classify(get_classifier('ml'))
profiles = load_profiles()
blocks = merge_spans(doc, profiles)
by_id = {b.id: b for b in doc.blocks}

def text_of(block):
    parts = []
    for i in range(block.start_id, block.end_id + 1):
        b = by_id.get(i)
        if b is not None and b.parsed_type == BlockParsedType.TEXT:
            parts.append((getattr(b.parsed_data.data, 'text', '') or '').strip())
    return ' '.join(parts)

import collections
cnt = collections.Counter(b.type for b in blocks)
multi = collections.Counter()
for b in blocks:
    if b.span_count > 1:
        multi[b.type] += 1
print('ВСЕГО блоков:', len(blocks))
for t, c in cnt.most_common():
    print(f'  {t:20} {c:5}  многоспаных {multi[t]}')

bare_content = [b for b in blocks if b.type == 'CONTENT_ITEM' and text_of(b).replace(' ','').isdigit()]
print('CONTENT_ITEM из одних цифр (номер страницы как блок):', len(bare_content))

wrapped_content = [b for b in blocks if b.type == 'CONTENT_ITEM' and b.span_count > 1]
print('CONTENT_ITEM со склеенным переносом:', len(wrapped_content))
for b in wrapped_content[:3]:
    print('   ', text_of(b)[:80])

wrapped_heading = [b for b in blocks if b.type == 'HEADING' and b.span_count > 1]
print('HEADING со склеенным переносом:', len(wrapped_heading))
for b in wrapped_heading[:3]:
    print('   ', text_of(b)[:80])

# абзацы вводной: от заголовка ВВЕДЕНИЕ до следующего заголовка
idx = None
for i, b in enumerate(blocks):
    if b.type == 'HEADING' and text_of(b).strip().upper().startswith('ВВЕДЕНИЕ'):
        idx = i; break
if idx is not None:
    end = idx + 1
    while end < len(blocks) and blocks[end].type != 'HEADING':
        end += 1
    para = [b for b in blocks[idx+1:end] if b.type == 'TEXT']
    print('TEXT-блоков во вводной (абзацев):', len(para))

# пункт маркированного списка не должен глотать текст
swallowed = 0
for b in blocks:
    if b.type == 'MARKER_LIST_ITEM':
        txt = text_of(b)
        # текст пункта короткий; длинный абзац внутри = поглощение
        if len(txt) > 120:
            swallowed += 1
print('MARKER_LIST_ITEM с поглощённым текстом (>120 зн.):', swallowed)
