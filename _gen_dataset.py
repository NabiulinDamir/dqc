"""Генератор синтетического размеченного корпуса в стиле ВКР.

Выход: PDF с A4, полями 30/15/20/20 мм, Times New Roman 14, интервалом 1.5 и
абзацным отступом 1.25 см. Класс блока задаётся цветом шрифта из палитры
проекта, поэтому разметка читается обратно MarkerClassifier-ом.

Строка печатается одним span-ом на run (а не по словам): в реальных Word-PDF
на строку приходится примерно один span, и несоответствие гранулярности
отравило бы обучение.

В рисунках используются настоящие растровые изображения из
extracted_images/, а таблицы строятся с прорисованными линиями - чтобы
find_tables() и get_images() работали по-настоящему, а не на заглушках.
"""
import random
import sys
from pathlib import Path

import pymupdf as fitz

sys.path.insert(0, '.')
from utils.BlockClassificationResult import BlockClassifiedType, _CLASS_TO_COLORS

# Цвета берём из палитры проекта, а не дублируем: разметка обязана читаться
# ровно тем же MarkerClassifier, который работает с реальными документами.
PAL = {cls.name: color.lstrip('#') for cls, color in _CLASS_TO_COLORS.items()}
assert len(PAL) == len(BlockClassifiedType), 'палитра не покрывает все классы'

FONTS = {
    (False, False): ('TNR', 'C:/Windows/Fonts/times.ttf'),
    (True, False): ('TNRB', 'C:/Windows/Fonts/timesbd.ttf'),
    (False, True): ('TNRI', 'C:/Windows/Fonts/timesi.ttf'),
    (True, True): ('TNRBI', 'C:/Windows/Fonts/timesbi.ttf'),
}
MONO_CANDIDATES = [
    ('CONS', 'C:/Windows/Fonts/consola.ttf'),
    ('COUR', 'C:/Windows/Fonts/cour.ttf'),
    ('COUR', 'C:/Windows/Fonts/times.ttf'),
]

MM = 72 / 25.4
PAGE_W, PAGE_H = fitz.paper_size('a4')
MARGIN_LEFT, MARGIN_RIGHT, MARGIN_TOP, MARGIN_BOTTOM = 30 * MM, 15 * MM, 20 * MM, 20 * MM
BODY_LEFT = MARGIN_LEFT
BODY_RIGHT = PAGE_W - MARGIN_RIGHT
BODY_TOP = MARGIN_TOP
BODY_BOTTOM = PAGE_H - MARGIN_BOTTOM
INDENT = 1.25 * 28.35  # ~1.25 см в пунктах
LEADING = 1.5
FONT_SIZE = 14.0

rng = random.Random(42)

FM = {key: fitz.Font(fontfile=value[1]) for key, value in FONTS.items()}
MONO_NAME, MONO_FILE = next((name, path) for name, path in MONO_CANDIDATES
                            if Path(path).exists())
FM_MONO = fitz.Font(fontfile=MONO_FILE)


def rgb(hex_color):
    return (int(hex_color[0:2], 16) / 255,
            int(hex_color[2:4], 16) / 255,
            int(hex_color[4:6], 16) / 255)


class Renderer:
    """Рисует страницы A4 и абзацы, сохраняя гранулярность span-ов Word.

    Одна строка = один span (при смене начертания - несколько), поэтому
    парсер не увидит десятков коротких «блоков» на строку, как в пословной
    вставке. Это принципиально: реальная разметка корпуса получена именно
    из Word-PDF, и модель учится на такой гранулярности.
    """

    def __init__(self, out_path):
        self.doc = fitz.open()
        self.out_path = Path(out_path)
        self.page = None
        self.page_no = 0
        self.y = BODY_TOP + 16
        self.space = FM[(False, False)].text_length(' ', fontsize=FONT_SIZE)
        self.headings = []
        self.pages = {}
        self.captions = {'tables': [], 'figures': [], 'listings': []}

    def new_page(self):
        self.page = self.doc.new_page(width=PAGE_W, height=PAGE_H)
        self.page_no += 1
        self.y = BODY_TOP + 16

    def ensure(self, needed):
        if self.page is None or self.y + needed > BODY_BOTTOM - 18:
            self.new_page()

    def font(self, bold, italic, mono=False):
        return FM_MONO if mono else FM[(bold, italic)]

    def emit(self, text, x, y, size, style, color, mono=False):
        if not text:
            return
        name, path = (MONO_NAME, MONO_FILE) if mono else FONTS[style]
        self.page.insert_text((x, y), text, fontsize=size,
                              fontname=name, fontfile=path, color=color)

    def para(self, cls, segments, size=FONT_SIZE, align='justify', indent=INDENT,
             left=0.0, gap_after=6, mono=False, bold_all=False):
        color = rgb(PAL[cls])
        leading = size * 1.15 * LEADING

        words = []
        for run_id, (word_text, bold, italic) in enumerate(segments):
            for word in word_text.split(' '):
                if word:
                    words.append([word, bold or bold_all, italic, run_id])

        # В реальном корпусе Word режет строку на run-ы, поэтому блок - это чаще
        # всего одно-два слова (медианная ширина 150 pt против 490 pt у целой
        # строки, 44 % блоков односложные). Попытка воспроизвести это замера
        # показала: PyMuPDF склеивает соседние вставки в один span даже с
        # зазором, а зазор ещё и выталкивает строку за правое поле. Поэтому
        # строка печатается одним span-ом, а расхождение гранулярности зафиксировано
        # в отчёте - его надо закрывать на стороне парсера или разметки, а не рендера.
        lines, current = [], []
        x = BODY_LEFT + left + indent
        for word in words:
            width = self.font(word[1], word[2], mono).text_length(word[0], fontsize=size)
            if current and x + width > BODY_RIGHT - left:
                lines.append(current)
                current = []
                x = BODY_LEFT + left
            current.append(word)
            x += width + self.space
        if current:
            lines.append(current)

        for line_no, line in enumerate(lines):
            self.ensure(leading)
            start_x = BODY_LEFT + left + (indent if line_no == 0 else 0)

            gaps = max(len(line) - 1, 1)
            # Естественная ширина строки вместе с межсловными пробелами: без
            # них extra завышался, и выключенная по ширине строка вылезала за
            # правое поле на ~40 pt.
            natural = sum(
                self.font(word[1], word[2], mono).text_length(word[0], fontsize=size)
                for word in line) + gaps * self.space
            extra = (BODY_RIGHT - start_x - natural) / gaps
            justified = align == 'justify' and line_no < len(lines) - 1
            total_extra = (int(round(extra * gaps / self.space))
                           if justified and extra > 0 else 0)
            base, remainder = divmod(total_extra, gaps)

            x = start_x
            buffer, buffer_run, buffer_x, buffer_style = '', None, start_x, None
            for position, word in enumerate(line):
                key = (word[1], word[2])
                if buffer_run is not None and word[3] != buffer_run:
                    self.emit(buffer, buffer_x, self.y, size, buffer_style, color, mono)
                    buffer, buffer_run, buffer_style, buffer_x = '', None, None, x
                if buffer_run is None:
                    buffer_run, buffer_style, buffer_x = word[3], key, x
                buffer += word[0]
                pad = base + (1 if position < remainder else 0)
                if position != gaps:
                    buffer += ' ' * (1 + pad)
                x += self.font(key[0], key[1], mono).text_length(word[0], fontsize=size)
                x += self.space * (1 + pad)
            if buffer:
                self.emit(buffer, buffer_x, self.y, size, buffer_style, color, mono)
            self.y += leading

        self.y += gap_after

    def text(self, content, **kwargs):
        self.para('TEXT', [(content, False, False)], **kwargs)

    def heading(self, content, level=1, size=None, align='center'):
        sizes = {1: 16, 2: 14, 3: 14}
        self.para('HEADING', [(content, True, False)], size=size or sizes[level],
                  align=align, indent=0 if level == 1 else INDENT, gap_after=10)
        self.headings.append((content, level))
        # номер страницы нужен оглавлению: записываем до переноса на следующую
        self.pages[content] = self.page_no

    def figure(self, image_path, width_pt, height_pt):
        self.ensure(height_pt + 40)
        x0 = BODY_LEFT + (BODY_RIGHT - BODY_LEFT - width_pt) / 2
        rect = fitz.Rect(x0, self.y, x0 + width_pt, self.y + height_pt)
        self.page.insert_image(rect, filename=str(image_path))
        self.y = rect.y1 + 4

    def image_caption(self, content):
        self.para('IMAGE_CAPTION', [(content, False, False)], align='center',
                  indent=0, gap_after=12)
        self.captions['figures'].append(content)

    def table_caption(self, content):
        self.para('TABLE_CAPTION', [(content, False, False)], align='left',
                  indent=0, gap_after=6)
        self.captions['tables'].append(content)

    def listing_caption(self, content):
        self.para('LISTING_CAPTION', [(content, False, False)], align='left',
                  indent=0, gap_after=4)
        self.captions['listings'].append(content)

    def listing(self, lines):
        for line in lines:
            self.para('LISTING', [(line, False, False)], size=11, align='left',
                      indent=0, left=INDENT, gap_after=1, mono=True)
        self.y += 8

    def formula(self, segments, number):
        self.ensure(44)
        self.para('FORMULA', list(segments) + [('   ', False, False), (f'({number})', False, False)],
                  align='center', indent=0, gap_after=12)

    def literature(self, content):
        self.para('LITERATURE_ITEM', [(content, False, False)], align='justify',
                  indent=0, left=INDENT, gap_after=4)

    def toc_item(self, content, page_number, key=None):
        # Точечный заполнитель считаем по остатку строки: иначе строка с
        # точками не влезает и переносится, и оглавление рассыпается на
        # три строки (заголовок, точки, номер) вместо одной.
        size = FONT_SIZE
        word_space = FM[(False, False)].text_length(' ', fontsize=size)
        dot_space = FM[(False, False)].text_length('.', fontsize=size)
        used = (FM[(False, False)].text_length(content, fontsize=size)
                + 2 * word_space
                + FM[(False, False)].text_length(str(page_number), fontsize=size))
        available = BODY_RIGHT - BODY_LEFT - used
        dots = '.' * max(4, int(available / dot_space))
        self.para('CONTENT_ITEM', [(f'{content} {dots} {page_number}', False, False)],
                  align='left', indent=0, gap_after=2)
        if key:
            self.pages[key] = self.page_no

    def numbered(self, marker, content):
        self.para('NUMBER_LIST_ITEM', [(marker, False, False), (content, False, False)],
                  align='justify', indent=0, left=INDENT, gap_after=3)

    def marker(self, marker, content):
        self.para('MARKER_LIST_ITEM', [(marker, False, False), (content, False, False)],
                  align='justify', indent=0, left=INDENT, gap_after=3)

    def table(self, rows, col_ratios, header=True, merge_last_row=False):
        """Таблица с прорисованными границами - find_tables её найдёт.

        merge_last_row имитирует объединённую ячейку на всю ширину: она нужна
        для проверки того, что парсер корректно строит сетку и считает
        объединённые ячейки (row_span / col_span).
        """
        total = BODY_RIGHT - BODY_LEFT
        col_x = [BODY_LEFT]
        cursor = BODY_LEFT
        for ratio in col_ratios[:-1]:
            cursor += total * ratio
            col_x.append(cursor)
        col_x.append(BODY_RIGHT)

        row_h = 20
        self.ensure(row_h * len(rows) + 20)
        top = self.y + 4

        for r, row in enumerate(rows):
            baseline = top + r * row_h + 14
            if merge_last_row and r == len(rows) - 1:
                self.emit(row[0], (col_x[0] + col_x[-1]) / 2 - 40, baseline, 12,
                          (False, False), rgb(PAL['TEXT']))
                continue
            for c, cell in enumerate(row):
                style = (True, False) if (header and r == 0) else (False, False)
                width = self.font(*style).text_length(cell, fontsize=12)
                x = col_x[c] + (col_x[c + 1] - col_x[c] - width) / 2
                self.emit(cell, x, baseline, 12, style, rgb(PAL['TEXT']))

        for r in range(len(rows) + 1):
            y_line = top + r * row_h
            self.page.draw_line((BODY_LEFT, y_line), (BODY_RIGHT, y_line),
                                color=(0, 0, 0), width=0.7)
        for c in range(len(col_x)):
            if merge_last_row and rows[-1] and len(rows[-1]) == 1:
                # внутри объединённой строки вертикальных линий нет
                self.page.draw_line((col_x[c], top), (col_x[c], top + (len(rows) - 1) * row_h),
                                    color=(0, 0, 0), width=0.7)
                if c < len(col_x) - 1:
                    self.page.draw_line((col_x[c], top + (len(rows) - 1) * row_h),
                                        (col_x[c], top + len(rows) * row_h),
                                        color=(0, 0, 0), width=0.7)
            else:
                self.page.draw_line((col_x[c], top), (col_x[c], top + len(rows) * row_h),
                                    color=(0, 0, 0), width=0.7)
        self.y = top + len(rows) * row_h + 12

    def footers(self):
        """Номера страниц как FOOTER. На титульном листе номера нет."""
        for index in range(1, self.doc.page_count):
            page = self.doc[index]
            label = str(index + 1)
            width = FM[(False, False)].text_length(label, fontsize=FONT_SIZE)
            page.insert_text(((PAGE_W - width) / 2, BODY_BOTTOM + 14), label,
                             fontsize=FONT_SIZE, fontname=FONTS[(False, False)][0],
                             fontfile=FONTS[(False, False)][1], color=rgb(PAL['FOOTER']))

    def save(self):
        self.footers()
        try:
            self.doc.subset_fonts()
        except Exception:
            pass
        self.doc.save(str(self.out_path), garbage=3, deflate=True)
        self.doc.close()


# ---------------------------------------------------------------------------
# Банк текстов. Слоты заполняются фразами, согласованными по падежу, поэтому
# предложения остаются читабельными, а комбинации не повторяются быстро.
# ---------------------------------------------------------------------------

GEN = [
    'разрабатываемой модели', 'предложенного подхода', 'анализа предметной области',
    'сравнительной оценки методов', 'классификации структурных элементов',
    'извлекаемых признаков', 'экспериментальных исследований', 'построенной системы',
    'рассматриваемого документа', 'выбранного алгоритма', 'разработанного модуля',
    'полученных результатов', 'исследуемого корпуса', 'описанной методики',
    'выявленных закономерностей', 'формализованного описания', 'проектируемой архитектуры',
    'реализованного интерфейса', 'проверки качества разметки', 'сравнения подходов',
]

NOM = [
    'разрабатываемая модель', 'предложенный подход', 'полученные результаты',
    'рассматриваемый документ', 'построенная система', 'выбранный алгоритм',
    'разработанный программный модуль', 'описанная методика', 'исследуемый корпус',
    'проектируемая архитектура', 'реализованный интерфейс', 'выявленные закономерности',
    'формализованное описание', 'используемое оборудование', 'сравнительная оценка',
    'рассматриваемая задача', 'полученная выборка', 'предложенная схема обработки',
]

ACC = [
    'структурный элемент документа', 'признаки оформления', 'качество классификации',
    'точность распознавания', 'последовательность блоков', 'связи между блоками',
    'количественные оценки', 'результаты сравнения', 'описание предметной области',
    'требования нормоконтроля', 'архитектуру системы', 'алгоритм обработки',
    'морфологические признаки', 'геометрические параметры блока', 'корпус размеченных документов',
    'состав нормоконтролируемых элементов', 'правила проверки оформления', 'объём выборки',
]

INF = [
    'распознавать', 'классифицировать', 'оценивать', 'сравнивать', 'формализовать',
    'извлекать', 'проверять', 'обобщать', 'уточнять', 'сопоставлять',
    'ограничивать применение', 'повышать точность', 'снижать трудоёмкость',
    'обеспечивать сопоставимость', 'контролировать соответствие', 'выявлять соответствия',
]

LOC = [
    'таблице 1', 'таблице 2', 'таблице 3', 'рисунке 1', 'рисунке 2', 'рисунке 3',
    'разделе 2.1', 'разделе 2.3', 'разделе 3.2', 'приложении А', 'приложении Б',
    'главе 1', 'главе 2', 'главе 3',
]

TEMPLATES = [
    'Результаты {gen} представлены в {loc}.',
    'Для {gen} необходимо {inf} {acc}.',
    '{nom} позволяет {inf} {acc}.',
    'В {loc} приведено описание {gen}.',
    'Цель {gen} заключается в том, чтобы {inf} {acc}.',
    '{nom} основан на {gen}.',
    'Данный подход обеспечивает {inf} {acc} на приемлемом уровне.',
    'Следует отметить существенную роль {gen} при {inf} {acc}.',
    '{nom} применяется наряду с {gen} для повышения устойчивости решения.',
    'Полученные в {loc} данные подтверждают необходимость {inf} {acc}.',
    'Практическая ценность {gen} состоит в возможности {inf} {acc}.',
    'Ограничения {gen} выражаются в сложности {inf} {acc}.',
    '{nom} рассматривается как основа для {inf} {acc}.',
    'В рамках {gen} была выполнена попытка {inf} {acc}.',
    'Сопоставление {gen} с альтернативами даёт основание {inf} {acc}.',
    'Для {inf} {acc} использовались {gen}.',
    '{nom} включает этапы {inf} {acc} и последующей проверки.',
    'Дополнительно выполняется {inf} {acc} на подготовительном этапе.',
    'Оценка {gen} показывает устойчивость решения при {inf} {acc}.',
    'Переход к {gen} возможен при условии {inf} {acc}.',
    '{nom} не требует ручного вмешательства при {inf} {acc}.',
    'Ошибка {gen} проявляется при {inf} {acc} некорректно оформленных фрагментов.',
    'Существенное влияние на {gen} оказывает качество {inf} {acc}.',
    'В отличие от {gen}, {nom} допускает {inf} {acc}.',
    'Дальнейшее развитие {gen} связано с {inf} {acc}.',
    'Автоматизация {gen} снижает риск ошибки при {inf} {acc}.',
    '{nom} допускает расширение за счёт {inf} {acc}.',
    'Проверка {gen} выполнена в {loc}.',
    'Итоги {gen} обобщены в {loc}.',
    'Методика {gen} предполагает предварительное {inf} {acc}.',
]


def pick(*banks):
    return [rng.choice(bank) for bank in banks]


def make_paragraph(min_sentences=3, max_sentences=6):
    count = rng.randint(min_sentences, max_sentences)
    sentences = []
    for _ in range(count):
        template = rng.choice(TEMPLATES)
        slots = {}
        for name in ('gen', 'nom', 'acc', 'inf', 'loc'):
            if '{' + name + '}' in template:
                bank = {'gen': GEN, 'nom': NOM, 'acc': ACC,
                        'inf': INF, 'loc': LOC}[name]
                slots[name] = rng.choice(bank)
        sentences.append(template.format(**slots))
    return ' '.join(sentences)


IMAGE_DIR = Path('extracted_images')


def image_pool(count=6):
    """Реальные PNG из корпуса. Дубликаты допустимы: для модели важна
    геометрия блока и сам факт рисунка, а не содержимое картинки."""
    files = sorted(IMAGE_DIR.glob('*.png')) or sorted(IMAGE_DIR.glob('*.jpg'))
    if not files:
        raise FileNotFoundError(f'нет изображений в {IMAGE_DIR}')
    return [files[(index * 7) % len(files)] for index in range(count)]


CHAPTERS = [
    ('1 АНАЛИЗ ПРЕДМЕТНОЙ ОБЛАСТИ', [
        '1.1 Классификация существующих методов анализа документов',
        '1.2 Анализ нормативной базы оформления научной документации',
        '1.3 Требования нормоконтроля к структуре документа',
        '1.4 Сравнительный анализ подходов',
        '1.5 Обзор существующих программных средств',
        '1.6 Выводы по первой главе',
    ]),
    ('2 МАТЕМАТИЧЕСКАЯ МОДЕЛЬ ДОКУМЕНТА', [
        '2.1 Формализация признакового описания структурного блока',
        '2.2 Концептуальная модель документа как графа блоков',
        '2.3 Метод классификации структурных элементов научной документации',
        '2.4 Итоговая математическая модель',
        '2.5 Методика разметки обучающего корпуса',
        '2.6 Выводы по второй главе',
    ]),
    ('3 ПРОГРАММНАЯ РЕАЛИЗАЦИЯ СИСТЕМЫ', [
        '3.1 Архитектура программного модуля',
        '3.2 Реализация конвейера обработки документа',
        '3.3 Средства визуализации результатов проверки',
        '3.4 Экспериментальная оценка качества',
        '3.5 Руководство пользователя',
        '3.6 Выводы по третьей главе',
    ]),
]


def toc_plan():
    plan = [('ВВЕДЕНИЕ', 1)]
    for title, subs in CHAPTERS:
        plan.append((title, 1))
        plan.extend((sub, 2) for sub in subs)
    plan += [('ЗАКЛЮЧЕНИЕ', 1), ('СПИСОК ИСТОЧНИКОВ', 1),
             ('ПРИЛОЖЕНИЕ А', 1), ('ПРИЛОЖЕНИЕ Б', 1)]
    return plan


def build_front_matter(r):
    """Титульный лист, задание, реферат, содержание, сокращения."""
    r.new_page()
    for line, size, bold, gap in [
        ('МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ РОССИЙСКОЙ ФЕДЕРАЦИИ', 12, True, 6),
        ('ФЕДЕРАЛЬНОЕ ГОСУДАРСТВЕННОЕ БЮДЖЕТНОЕ ОБРАЗОВАТЕЛЬНОЕ УЧРЕЖДЕНИЕ', 12, True, 2),
        ('ВЫСШЕГО ОБРАЗОВАНИЯ', 12, True, 14),
        ('«Пермский национальный исследовательский политехнический университет»', 14, True, 22),
        ('Кафедра информационных технологий и автоматизированных систем', 12, False, 8),
        ('ВЫПУСКНАЯ КВАЛИФИКАЦИОННАЯ РАБОТА', 16, True, 10),
    ]:
        r.para('TEXT', [(line, bold, False)], align='center', indent=0, size=size, gap_after=gap)
    r.para('TEXT', [('на тему: «Разработка модели классификации структурных блоков научной '
                     'документации для автоматизированного нормоконтроля»', True, False)],
           align='center', indent=0, size=14, gap_after=26)
    for line in ['Студент: Набиулин Дамир Равилевич', 'Группа: РИС-25-1м',
                 'Научный руководитель: к.т.н., доцент']:
        r.para('TEXT', [(line, False, False)], align='right', indent=0, size=12, gap_after=4)
    r.para('TEXT', [('Пермь — 2026', False, False)], align='center', indent=0, size=14, gap_after=6)

    r.new_page()
    r.para('TEXT', [('З А Д А Н И Е', True, False)], align='center', indent=0, size=16, gap_after=12)
    r.para('TEXT', [('на выполнение выпускной квалификационной работы магистранта', False, False)],
           align='center', indent=0, size=12, gap_after=12)
    for line in ['Фамилия, имя, отчество: Набиулин Дамир Равилевич',
                 'Группа: РИС-25-1м',
                 'Начало выполнения работы: 01.09.2025']:
        r.para('TEXT', [(line, False, False)], align='left', indent=0, size=12, gap_after=4)
    r.para('TEXT', [('1. Наименование темы: «Разработка модели классификации структурных блоков '
                     'научной документации для автоматизированного нормоконтроля»', False, False)],
           align='justify', indent=0, gap_after=6)
    r.para('TEXT', [('2. Цель работы: повышение объективности и эффективности нормоконтроля '
                     'научной документации за счёт разработки модели классификации '
                     'структурных блоков документа.', False, False)],
           align='justify', indent=0, gap_after=8)
    r.para('TEXT', [('3. Задачи работы:', True, False)], align='left', indent=0, gap_after=4)
    for index, task in enumerate([
        'Провести анализ нормативных документов, регламентирующих оформление научной документации.',
        'Выделить и систематизировать формализуемые признаки структурного блока документа.',
        'Разработать модель классификации структурных блоков научного документа.',
        'Сформировать размеченный корпус документов для обучения и оценки качества модели.',
        'Провести экспериментальную оценку модели и сравнить её с базовыми методами.',
        'Разработать программный модуль автоматизированного нормоконтроля.',
    ], start=1):
        r.numbered(f'{index}.', task)

    r.new_page()
    r.para('TEXT', [('Р Е Ф Е Р А Т', True, False)], align='center', indent=0, size=16, gap_after=12)
    r.para('TEXT', [(f'Отчет {rng.randint(48, 72)} с., {rng.randint(6, 14)} рис., '
                     f'{rng.randint(4, 11)} табл., {rng.randint(18, 34)} источн.', False, True)],
           align='center', indent=0, size=12, gap_after=12)
    r.text('Ключевые слова: научная документация, нормоконтроль, классификация блоков, '
           'структурный анализ, признаки оформления, машинное обучение.')
    r.text(make_paragraph(4, 7))

    r.new_page()
    r.para('TEXT', [('С О Д Е Р Ж А Н И Е', True, False)], align='center', indent=0, size=16, gap_after=12)
    return r


def build_toc(r, toc_pages):
    for title, _level in toc_plan():
        r.toc_item(title, (toc_pages or {}).get(title, 0))


def build_section_lists(r, captions, numbers=None):
    """Список таблиц и список иллюстраций.

    По ГОСТ 7.32 они входят в состав научной работы, поэтому уместны в ВКР.
    Заодно дают дополнительные блоки CONTENT_ITEM - класса, которого в
    реальном корпусе мало.
    """
    numbers = numbers or {}

    tables = captions.get('tables') or []
    if tables:
        r.new_page()
        r.para('TEXT', [('С П И С О К  Т А Б Л И Ц', True, False)],
               align='center', indent=0, size=14, gap_after=10)
        for index in range(1, len(tables) + 1):
            r.toc_item(f'Таблица {index} – {tables[index - 1]}',
                       numbers.get(f'table:{index}', 0), key=f'table:{index}')

    figures = captions.get('figures') or []
    if figures:
        r.new_page()
        r.para('TEXT', [('С П И С О К  И Л Л Ю С Т Р А Ц И Й', True, False)],
               align='center', indent=0, size=14, gap_after=10)
        for index in range(1, len(figures) + 1):
            r.toc_item(f'Рисунок {index} – {figures[index - 1]}',
                       numbers.get(f'figure:{index}', 0), key=f'figure:{index}')


def build_abbreviations(r):
    r.new_page()
    r.para('TEXT', [('ПЕРЕЧЕНЬ СОКРАЩЕНИЙ И ОБОЗНАЧЕНИЙ', True, False)],
           align='center', indent=0, size=14, gap_after=10)
    for abbreviation, meaning in [
        ('АС', 'автоматизированная система'),
        ('ВКР', 'выпускная квалификационная работа'),
        ('ГОСТ', 'государственный стандарт'),
        ('НИР', 'научно-исследовательская работа'),
        ('ПО', 'программное обеспечение'),
        ('СММ', 'структурно-морфологическая модель'),
        ('ФГОС ВО', 'федеральный государственный образовательный стандарт высшего образования'),
        ('ЧР', 'число разделов'),
    ]:
        r.numbered(f'{abbreviation} —', meaning)


FIGURE_TITLES = [
    'Схема архитектуры программного модуля',
    'Блок-схема алгоритма классификации структурных блоков',
    'График зависимости точности от объёма обучающей выборки',
    'Диаграмма распределения классов в размеченном корпусе',
    'Схема взаимодействия модулей системы нормоконтроля',
    'Форма отчёта о результатах автоматической проверки',
    'График сравнения базовых методов и предложенной модели',
    'Схема преобразования документа в последовательность блоков',
]

TABLE_TITLES = [
    'Сравнение подходов структуризации документов',
    'Признаковое описание структурного блока документа',
    'Результаты экспериментальной оценки модели',
    'Соответствие элементов документа реквизитам ГОСТ',
    'Характеристики размеченного корпуса документов',
    'Состав нормоконтролируемых требований',
]

TABLE_METHODS = ['Правила', 'RandomForest', 'CharCNN + BiLSTM', 'CRF', 'SVM', 'LogReg']

CODE_SAMPLES = [
    [
        'def classify_blocks(document):',
        '    blocks = parse_document(document)',
        '    features = build_feature_matrix(blocks)',
        '    return model.predict(features)',
    ],
    [
        'class MarkerClassifier:',
        '    def classify(self, blocks):',
        '        for block in blocks:',
        '            block.type = self._map_color(block.color)',
        '        return blocks',
    ],
    [
        'def build_feature_matrix(blocks):',
        '    rows = [normalize(b.features) for b in blocks]',
        '    return np.stack(rows, axis=0)',
    ],
    [
        '@app.get("/api/check")',
        'def check_document(path: str):',
        '    report = run_normocontrol(path)',
        '    return jsonify(report.to_dict())',
    ],
]

FORMULA_SAMPLES = [
    [('E', False, True), ('AF', False, True), (' = Σ ', False, True),
     ('i', False, True), (' w', False, True), ('i', False, True),
     (' · x', False, True), ('i', False, True)],
    [('P(y|x)', False, True), (' = softmax(W · h(x) + b)', False, True)],
    [('F1', False, True), (' = 2 · P · R / (P + R)', False, True)],
    [('D = {b', False, True), ('1', False, True), (', b', False, True), ('2', False, True),
     (', …, b', False, True), ('n', False, True), ('}', False, True)],
    [('L = - Σ y', False, True), ('i', False, True), (' log p', False, True),
     ('i', False, True)],
]


class Counters:
    def __init__(self):
        self.figure = 0
        self.table = 0
        self.formula = 0
        self.listing = 0


def place_figure(r, images, counter, index=None):
    """Вставляет реальный PNG и подпись к нему."""
    path = images[(index if index is not None else counter.figure) % len(images)]
    pixmap = fitz.Pixmap(str(path))
    ratio = pixmap.height / pixmap.width if pixmap.width else 0.6
    width = rng.uniform(0.55, 0.85) * (BODY_RIGHT - BODY_LEFT)
    height = width * ratio
    if height > 260:
        height = 260
        width = height / ratio
    counter.figure += 1
    r.figure(path, width, height)
    r.image_caption(f'Рисунок {counter.figure} – {rng.choice(FIGURE_TITLES)}')


def place_table(r, counter):
    counter.table += 1
    r.table_caption(f'Таблица {counter.table} – {rng.choice(TABLE_TITLES)}')
    header = ['Показатель', 'Значение 1', 'Значение 2', 'Значение 3']
    rows = [header]
    for _ in range(rng.randint(3, 6)):
        rows.append([rng.choice(TABLE_METHODS),
                     f'{rng.uniform(0.5, 0.99):.2f}',
                     f'{rng.uniform(0.5, 0.99):.2f}',
                     f'{rng.uniform(0.5, 0.99):.2f}'])
    r.table(rows, [0.34, 0.22, 0.22, 0.22])


def place_formula(r, counter):
    counter.formula += 1
    r.formula(rng.choice(FORMULA_SAMPLES), counter.formula)


def place_listing(r, counter):
    counter.listing += 1
    r.listing_caption(f'Листинг {counter.listing} – Фрагмент реализации модуля')
    r.listing(rng.choice(CODE_SAMPLES))


def build_introduction(r):
    r.heading('ВВЕДЕНИЕ', 1)
    r.text('Современные требования к оформлению научной документации закреплены в нормативных '
           'актах и предписывают строгую структуру документа, единые шрифтовые и ге'
           'ометрические параметры, а также корректность нумерации и ссылочного аппарата.')
    r.text(make_paragraph(4, 7))
    r.text('Объектом исследования является структура текстовой научной документации, '
           'включая выпускные квалификационные работы, диссертации, научные статьи и '
           'методические указания.')
    r.text('Предметом исследования является метод классификации структурных блоков '
           'научного документа на основе признаков оформления и текстового содержания.')
    r.text('Целью работы является повышение объективности и автоматизируемости '
           'нормоконтроля научной документации за счёт разработки модели классификации '
           'структурных блоков документа.')
    r.text('Для достижения поставленной цели определены следующие задачи:', bold_all=True)
    for index, task in enumerate([
        'проанализировать существующие методы структуризации текстовых документов;',
        'формализовать признаковое описание структурного блока документа;',
        'разработать модель классификации структурных блоков;',
        'сформировать размеченный корпус документов и методику его разметки;',
        'провести экспериментальную оценку качества модели и сравнение с базовыми методами;',
        'разработать программный модуль автоматизированного нормоконтроля.',
    ], start=1):
        r.numbered(f'{index}.', task)
    r.text(make_paragraph(3, 5))
    r.text('К нормоконтролируемым требованиям относится:')
    for _ in range(rng.randint(3, 5)):
        r.marker('—', rng.choice(SHORT_ITEMS))
    r.text('Методы исследования: структурно-морфологический анализ, методы машинного '
           'обучения, экспериментальное оценивание качества классификации.')

SUBTOPICS = [
    'Постановка задачи',
    'Методика решения',
    'Описание алгоритма',
    'Анализ результатов',
    'Область применения',
    'Ограничения подхода',
    'Сравнение с аналогами',
    'Требования к входным данным',
    'Достоинства и недостатки',
    'Перспективы развития',
    # длинные названия переносятся на вторую строку — модель учится
    # склеивать перенесённый заголовок в один блок
    'Анализ текущего состояния процесса публикации учебных материалов',
    'Разработка клиентской части модуля публикации материалов и организации',
    'Сравнительная характеристика образовательных платформ по формализуемым',
]

SHORT_ITEMS = [
    'корректность нумерации разделов',
    'соответствие шрифтовых параметров требованиям',
    'наличие ссылочного аппарата',
    'полнота библиографического списка',
    'единство терминологии по всему тексту',
    'оформление подписей таблиц и рисунков',
    'отсутствие пропусков в нумерации страниц',
    'соответствие структуры утверждённой теме',
]


def make_sentence():
    template = rng.choice(TEMPLATES)
    slots = {}
    for name in ('gen', 'nom', 'acc', 'inf', 'loc'):
        if '{' + name + '}' in template:
            slots[name] = rng.choice({'gen': GEN, 'nom': NOM, 'acc': ACC,
                                      'inf': INF, 'loc': LOC}[name])
    return template.format(**slots)


def build_chapter(r, title, subs, images, counter):
    """Глава. Акцент на редких классах: каждый раздел даёт заголовки уровня 3,
    таблицы, рисунки, формулы, листинги и списки, а сплошного текста намеренно
    мало - в реальном корпусе TEXT и так доминирует, а учить модель нужно на
    редких классах, которых по одному-два примера не выучивается."""
    r.heading(title, 1)
    r.text(make_paragraph(2, 4))

    for sub in subs:
        r.heading(sub, 2)
        r.text(make_paragraph(2, 3))

        number = sub.split()[0]
        for depth in range(rng.randint(2, 3)):
            r.heading(f'{number}.{depth + 1} {rng.choice(SUBTOPICS)}', 3)
            r.text(make_paragraph(2, 3))

        for _ in range(rng.randint(2, 3)):
            place_table(r, counter)
            r.text(make_paragraph(1, 3))

        for _ in range(rng.randint(2, 3)):
            place_figure(r, images, counter)
            r.text(make_paragraph(1, 3))

        for _ in range(rng.randint(2, 4)):
            place_formula(r, counter)
            r.text(make_paragraph(1, 2))

        for _ in range(rng.randint(2, 3)):
            place_listing(r, counter)
            r.text(make_paragraph(1, 3))

        for _ in range(rng.randint(2, 4)):
            r.marker('—', rng.choice(SHORT_ITEMS))

        for index in range(rng.randint(2, 4)):
            r.numbered(f'{index + 1}.', rng.choice(SHORT_ITEMS))


def build_conclusion(r):
    r.heading('ЗАКЛЮЧЕНИЕ', 1)
    r.text('В ходе выполнения работы решены все поставленные задачи и получены '
           'следующие результаты.')
    for index, result in enumerate([
        'проведён анализ существующих методов структуризации текстовых документов, '
        'выявлены их ограничения при работе с неструктурированной документацией;',
        'формализовано признаковое описание структурного блока документа;',
        'разработана модель классификации структурных блоков научного документа;',
        'сформирован размеченный корпус документов и методика его разметки;',
        'проведена экспериментальная оценка качества модели и сравнение с базовыми методами;',
        'разработан программный модуль автоматизированного нормоконтроля.',
    ], start=1):
        r.numbered(f'{index}.', result)
    r.text(make_paragraph(3, 6))
    r.text('В качестве направлений дальнейшей работы следует выделить:')
    for _ in range(rng.randint(3, 5)):
        r.marker('—', rng.choice(SHORT_ITEMS))
    r.text('Дальнейшее развитие работы связано с расширением размеченного корпуса и '
           'применением последовательных моделей к более крупным документам.')


def build_bibliography(r):
    r.heading('СПИСОК ИСТОЧНИКОВ', 1)
    surnames = ['Иванов', 'Петров', 'Сидоров', 'Смирнов', 'Кузнецов', 'Попов',
                'Соколов', 'Лебедев', 'Козлов', 'Новиков', 'Морозов', 'Волков']
    topics = [
        'Методы автоматического анализа текстовых документов',
        'Структурный анализ научной документации',
        'Автоматическая разметка гипертекстовых документов',
        'Классификация структурных элементов документа',
        'Признаковое описание блоков научного текста',
        'Машинное обучение в задачах нормоконтроля',
        'Обработка естественного языка при анализе документов',
    ]
    journals = ['Программные системы', 'Вестник политехнического университета',
                'Известия вузов. Прикладная информатика',
                'Научно-технические ведомства', 'Прикладная математика и информатика']
    for number in range(1, 41):
        surname, topic = rng.choice(surnames), rng.choice(topics)
        kind = rng.random()
        if kind < 0.55:
            entry = (f'{number}. {surname} И. И. {topic} // {rng.choice(journals)}. '
                     f'— {rng.randint(2015, 2024)}. — Т. {rng.randint(10, 25)}, '
                     f'№ {rng.randint(1, 6)}. — С. {rng.randint(20, 90)}–{rng.randint(91, 140)}.')
        elif kind < 0.85:
            entry = (f'{number}. {surname} И. И. {topic}: монография. — '
                     f'{rng.choice(["М.", "СПб.", "Пермь"])}: '
                     f'{rng.choice(["Наука", "Политехника", "Лань"])}, '
                     f'{rng.randint(2014, 2023)}. — {rng.randint(180, 420)} с.')
        else:
            entry = (f'{number}. ГОСТ Р 7.0.97—2016. Система стандартов по информации, '
                     f'библиотечному и издательскому делу. — М.: Стандартинформ, '
                     f'{rng.randint(2016, 2020)}. — {rng.randint(60, 120)} с.')
        r.literature(entry)


def build_appendices(r, images, counter):
    r.heading('ПРИЛОЖЕНИЕ А', 1)
    r.text('Здесь приведены материалы, дополняющие основную часть работы.')
    place_listing(r, counter)
    place_table(r, counter)
    r.text(make_paragraph(3, 5))

    r.heading('ПРИЛОЖЕНИЕ Б', 1)
    r.text(make_paragraph(3, 6))
    place_figure(r, images, counter)
    place_table(r, counter)


def run_pass(out_path, toc_pages=None, captions=None, list_pages=None, seed=42):
    """Один проход сборки.

    Возвращает {'pages': ..., 'captions': ...}: номера страниц нужны оглавлению
    и спискам таблиц/иллюстраций, подписи - самим спискам.
    """
    rng.seed(seed)  # проходы обязаны давать идентичный текст, иначе номера
                    # страниц разойдутся
    images = image_pool(6)
    counter = Counters()

    r = Renderer(out_path)
    build_front_matter(r)
    build_toc(r, toc_pages)
    build_section_lists(r, captions or {}, list_pages)
    build_abbreviations(r)
    build_introduction(r)
    for title, subs in CHAPTERS:
        build_chapter(r, title, subs, images, counter)
    build_conclusion(r)
    build_bibliography(r)
    build_appendices(r, images, counter)
    r.save()
    return {'pages': dict(r.pages),
            'captions': {key: list(values) for key, values in r.captions.items()}}


def main():
    out_path = Path('data/train/marked/ВКР (синтетика, разметка).pdf')
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name('_pass.pdf')

    # 1 проход: списков ещё нет - собираем подписи и номера разделов
    first = run_pass(tmp)
    # 2 проход: списки появились, но их номера пока заглушки
    second = run_pass(tmp, toc_pages=first['pages'], captions=first['captions'])
    # 3 проход: номера в списках становятся настоящими
    run_pass(out_path, toc_pages=second['pages'], captions=second['captions'],
             list_pages=second['pages'])
    tmp.unlink(missing_ok=True)

    doc = fitz.open(str(out_path))
    print(f'страниц: {doc.page_count}, размер: {out_path.stat().st_size // 1024} КБ')
    doc.close()


if __name__ == '__main__':
    main()