"""Замена длинного тире «—» (U+2014) на короткое «–» (U+2013) в DOCX.

Правится существующий файл по месту, без перегенерации: в документе есть
ручные правки, которые перезапись затёрла бы. Проходят все части: обычные
параграфы, таблицы (включая вложенные), колонтитулы всех типов.
"""
import sys
from pathlib import Path

from docx import Document

LONG_DASH = '\u2014'   # длинное тире
SHORT_DASH = '\u2013'  # короткое тире


def iter_paragraphs(container):
    """Параграфы документа, таблиц (рекурсивно) и колонтитулов."""
    for paragraph in container.paragraphs:
        yield paragraph

    for table in container.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from iter_paragraphs(cell)


def iter_sections(document):
    for section in document.sections:
        for part in (section.header, section.footer,
                     section.first_page_header, section.first_page_footer,
                     section.even_page_header, section.even_page_footer):
            if part is not None and part.paragraphs:
                yield from part.paragraphs


def replace_in_paragraph(paragraph):
    count = 0
    for run in paragraph.runs:
        if LONG_DASH in run.text:
            count += run.text.count(LONG_DASH)
            run.text = run.text.replace(LONG_DASH, SHORT_DASH)
    return count


def main():
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else \
        Path('Курсовая_метод_классификации.docx')

    document = Document(str(target))

    replaced = 0
    for paragraph in iter_paragraphs(document):
        replaced += replace_in_paragraph(paragraph)
    for paragraph in iter_sections(document):
        replaced += replace_in_paragraph(paragraph)

    document.save(str(target))

    check = Document(str(target))
    left = sum(p.text.count(LONG_DASH) for p in iter_paragraphs(check))
    print(f'{target.name}: заменено {replaced}, осталось длинных тире: {left}')


if __name__ == '__main__':
    main()

