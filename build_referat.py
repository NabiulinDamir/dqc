"""Отдельная страница «РЕФЕРАТ» по образцу ГОСТ 7.32.

Структура по образцу: заголовок, строка сведений о документе, ключевые слова
прописными, затем утверждения с полужирными подводками.
"""
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Mm, Pt

OUT = Path('Реферат.docx')
FONT = 'Times New Roman'
SIZE = 14

# Число страниц и количество источников нужно сверить с фактической работой:
# таблицы и источники взяты из курсовой (8 таблиц, 20 источников), а страницы
# без рендеринга DOCX не измерить.
PAGES = 47
TABLES = 8
SOURCES = 20

KEYWORDS = ('НАУЧНАЯ ДОКУМЕНТАЦИЯ, АВТОМАТИЗИРОВАННЫЙ НОРМОКОНТРОЛЬ, '
            'КЛАССИФИКАЦИЯ СТРУКТУРНЫХ БЛОКОВ, ПРИЗНАКИ ОФОРМЛЕНИЯ, '
            'ПОБАЙТОВОЕ КОДИРОВАНИЕ ТЕКСТА, РЕКУРРЕНТНАЯ НЕЙРОННАЯ СЕТЬ, '
            'РАЗМЕЧЕННЫЙ КОРПУС.')

# (полужирная подводка, остальной текст)
STATEMENTS = [
    ('Объектом исследования является',
     ' структура текстовой научной документации, включая выпускные '
     'квалификационные работы, диссертации, научные статьи и методические '
     'указания.'),
    ('Предметом исследования является',
     ' метод классификации структурных блоков научного документа на основе '
     'признаков оформления, геометрических параметров и текстового '
     'содержания.'),
    ('Целью работы является',
     ' повышение объективности и автоматизируемости нормоконтроля научной '
     'документации за счёт разработки метода классификации структурных '
     'блоков документа.'),
    ('Данные о методике формирования размеченного корпуса были получены',
     ' методом цветового размечения фрагментов документа: каждому классу '
     'структурного элемента соответствует свой цвет шрифта, а при разборе '
     'PDF-документа цвет однозначно сопоставляется с классом. Дополнительно '
     'построен синтетический размеченный корпус в формате выпускной '
     'квалификационной работы, покрывающий все двенадцать классов.'),
]

RESULT = (' разработана нейросетевая модель классификации структурных блоков, '
          'объединяющая побайтовое кодирование текстового содержания и '
          'двунаправленную рекуррентную сеть с долгой краткосрочной памятью; '
          'сформирован размеченный корпус из шести документов; проведена '
          'экспериментальная оценка: общая точность 86,9 % при макросредней '
          'F1-мере 0,58 на отложенных документах.')

SIGNIFICANCE = (' том, что классификация структурных блоков образует базовый '
                'слой конвейера автоматизированного нормоконтроля: без '
                'определения типа элемента невозможно проверить оформление '
                'заголовка, наличие ссылки на таблицу в тексте и полноту '
                'библиографического списка.')


def build():
    doc = Document()

    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin = Mm(30)
    section.right_margin = Mm(15)
    section.top_margin = Mm(20)
    section.bottom_margin = Mm(20)

    normal = doc.styles['Normal']
    normal.font.name = FONT
    normal.font.size = Pt(SIZE)
    normal.element.rPr.rFonts.set(qn('w:eastAsia'), FONT)
    pf = normal.paragraph_format
    pf.line_spacing = 1.5
    pf.first_line_indent = Cm(1.25)
    pf.space_after = Pt(0)
    pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    # РЕФЕРАТ
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.first_line_indent = Cm(0)
    title.paragraph_format.space_after = Pt(12)
    run = title.add_run('РЕФЕРАТ')
    run.bold = True
    run.font.name = FONT
    run.font.size = Pt(SIZE)

    # строка сведений о документе
    info = doc.add_paragraph()
    info.alignment = WD_ALIGN_PARAGRAPH.CENTER
    info.paragraph_format.first_line_indent = Cm(0)
    info.paragraph_format.space_after = Pt(12)
    run = info.add_run(f'Отчет {PAGES} с., {TABLES} табл., {SOURCES} источн.')
    run.font.name = FONT
    run.font.size = Pt(SIZE)

    # ключевые слова прописными
    keys = doc.add_paragraph()
    keys.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    keys.paragraph_format.first_line_indent = Cm(1.25)
    keys.paragraph_format.space_after = Pt(12)
    run = keys.add_run(KEYWORDS)
    run.font.name = FONT
    run.font.size = Pt(SIZE)

    # утверждения с полужирными подводками
    for lead, body in STATEMENTS:
        item = doc.add_paragraph()
        item.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        lead_run = item.add_run(lead)
        lead_run.bold = True
        lead_run.font.name = FONT
        lead_run.font.size = Pt(SIZE)
        body_run = item.add_run(body)
        body_run.font.name = FONT
        body_run.font.size = Pt(SIZE)

    # В результате:
    result = doc.add_paragraph()
    result.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    lead_run = result.add_run('В результате:')
    lead_run.bold = True
    lead_run.font.name = FONT
    lead_run.font.size = Pt(SIZE)
    result_run = result.add_run(RESULT)
    result_run.font.name = FONT
    result_run.font.size = Pt(SIZE)

    # Значимость работы
    sign = doc.add_paragraph()
    sign.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    lead_run = sign.add_run('Значимость работы заключается в')
    lead_run.bold = True
    lead_run.font.name = FONT
    lead_run.font.size = Pt(SIZE)
    sign_run = sign.add_run(SIGNIFICANCE)
    sign_run.font.name = FONT
    sign_run.font.size = Pt(SIZE)

    doc.save(str(OUT))
    print(f'сохранено: {OUT.resolve()}')


if __name__ == '__main__':
    build()

