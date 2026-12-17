"""Псевдометки «начало блока» для обучения второго выхода модели.

Метка определяется комбинацией трёх сигналов, потому что ни один из них
не покрывает все случаи в отдельности:

* атомарные классы (подписи, заголовки, пункты содержания, колонтитул,
  формула) — каждая строка является началом блока: геометрия на них
  сигнала не даёт (измерено: CONTENT_ITEM 1 % начал, TABLE_CAPTION 12 %);
* многострочные классы (текст, библиография, листинг) — начало по
  геометрии: абзацный отступ после законченной строки или большой
  вертикальный разрыв;
* списки — начало по маркеру: отступ есть у всех строк пункта, поэтому
  геометрия пометила бы началом каждую строку;
* смена класса относительно предыдущей строки — всегда новое начало,
  независимо от геометрии.

Метка проставляется только первому span-у строки-начала; у остальных
span-ов строки is_start = 0.
"""
import re
from collections import defaultdict

LINE_TOL = 2.5            # допуск группировки span-ов в строку, пункты
FILL_PARAGRAPH_END = 0.90  # строка короче этой доли ширины — предыдущая закончена
GAP_FACTOR = 1.35          # разрыв больше медианного во столько раз — новый абзац
INDENT_TOL = 0.03          # отступ от левой границы текстовой области
LIST_RETURN_TOL = 5.0      # на столько pt левый край должен возвратиться назад,
                           # чтобы строка считалась новым пунктом списка

# Маркер с текстом после него: «1) текст», «8.1) текст», «— текст», «а) текст».
# Символ ⎯ (U+23AF) добавлен отдельно: именно им набраны пункты в корпусе.
MARKER_RE = re.compile(
    r'^\s*(?:⎯|[-–—•·]|\d+(?:\.\d+)*[.)]|[a-zA-Zа-яА-ЯёЁ][.)]|\[[^\]\n]{1,6}\])\s'
)
# Одиночный знак маркера без текста: «⎯», «—», «•», «1)», «[3]».
# Встречается, когда знак выделен в отдельный span (отдельный пункт списка).
BARE_MARKER_RE = re.compile(
    r'^\s*(?:⎯|[-–—•·]|\d+(?:\.\d+)*[.)]|[a-zA-Zа-яА-ЯёЁ][.)]|\[[^\]\n]{1,6}\])\s*$'
)


def is_marker_text(text: str, bare: bool = False) -> bool:
    """Является ли текст span-а маркером списка.

    bare=False — только форма «маркер + пробел + текст» (консервативна,
    применима и к TEXT: дефис в середине предложения сюда не попадёт).
    bare=True  — дополнительно одиночный короткий знак (классы списков),
    где отдельный span-«⎯» — это именно маркер пункта.
    """
    if not text:
        return False
    if MARKER_RE.match(text):
        return True
    return bare and bool(BARE_MARKER_RE.match(text))

# классы-атомы: строка всегда начало блока
ATOMIC_CLASSES = frozenset({
    'TABLE_CAPTION', 'IMAGE_CAPTION', 'LISTING_CAPTION',
    'FOOTER', 'FORMULA',
})
# списки: начало по маркеру, геометрия не используется
LIST_CLASSES = frozenset({'NUMBER_LIST_ITEM', 'MARKER_LIST_ITEM'})
# многострочные: начало по геометрии
MULTILINE_CLASSES = frozenset({'TEXT', 'LITERATURE_ITEM', 'LISTING'})
# листинг не имеет абзацного отступа, правило отступа к нему не применяется
NO_INDENT_RULE = frozenset({'LISTING'})

# Номер раздела/пункта в начале строки: «1.1.4 Анализ», «8.1 Вкладки», «2 Проект».
# Перенос строки заголовка или пункта содержания номера не содержит —
# по нему продолжение отличается от нового элемента.
NUMBERED_RE = re.compile(r'^\s*\d+(?:\.\d+)*[.)]?\s+\S')
# Строка из одних цифр/точек/тире — номер страницы или заполнитель оглавления.
BARE_LINE_RE = re.compile(r'^[\d\s.…•—–-]+$')
# Точечный заполнитель строки оглавления («......», «……»).
LEADER_RE = re.compile(r'\.{4,}|…{2,}')


def group_lines(blocks):
    """Группирует span-ы в строки по близости вертикальных центров."""
    by_page = defaultdict(list)
    for block in blocks:
        geometry = block.parsed_data.geometry
        by_page[block.parsed_data.page_parameters.number].append(
            ((geometry.top + geometry.bottom) / 2, geometry, block))

    lines = []
    for page_no in sorted(by_page):
        current, current_center = [], None
        for center, geometry, block in sorted(by_page[page_no], key=lambda item: item[0]):
            if current and abs(center - current_center) <= LINE_TOL:
                current.append((geometry, block))
            else:
                if current:
                    lines.append((page_no, current))
                current = [(geometry, block)]
                current_center = center
        if current:
            lines.append((page_no, current))
    return lines


def text_area(lines):
    """Границы текстовой области по перцентилям границ строк."""
    lefts = sorted(geometry.left for _, line in lines for geometry, _ in line)
    rights = sorted(geometry.right for _, line in lines for geometry, _ in line)
    text_left = lefts[int(len(lefts) * 0.10)]
    text_right = rights[int(len(rights) * 0.90)]
    return text_left, max(text_right - text_left, 1.0)


def line_class(line):
    """Класс строки по ground-truth цвету её первого span-а."""
    result = line[0][1].classification_result
    if result is None or result.type is None:
        return None
    return result.type.name


def fill_ratio(line, text_left, text_width):
    left = min(geometry.left for geometry, _ in line)
    right = max(geometry.right for geometry, _ in line)
    return (right - left) / text_width


def median_gap(lines):
    gaps = []
    for index in range(1, len(lines)):
        previous_bottom = max(geometry.bottom for geometry, _ in lines[index - 1][1])
        top = min(geometry.top for geometry, _ in lines[index][1])
        if top > previous_bottom:
            gaps.append(top - previous_bottom)
    if not gaps:
        return 8.0
    gaps.sort()
    return gaps[len(gaps) // 2]


def annotate_starts(blocks):
    """Возвращает {id блока: 0/1} для текстовых span-ов."""
    lines = group_lines(blocks)
    text_left, text_width = text_area(lines)
    reference_gap = median_gap(lines)

    labels = {}
    previous_class = None
    for index, (_, line) in enumerate(lines):
        current_class = line_class(line)
        top = min(geometry.top for geometry, _ in line)
        left = min(geometry.left for geometry, _ in line)
        indent = (left - text_left) / text_width
        fill = fill_ratio(line, text_left, text_width)

        previous_bottom = None
        previous_fill = None
        previous_left = None
        previous_last_bare = False
        if index > 0:
            previous_line = lines[index - 1][1]
            previous_bottom = max(geometry.bottom for geometry, _ in previous_line)
            previous_fill = fill_ratio(previous_line, text_left, text_width)
            previous_left = min(geometry.left for geometry, _ in previous_line)
            last_span = max(previous_line, key=lambda item: item[0].right)[1]
            last_text = (getattr(last_span.parsed_data.data, 'text', '') or '').strip()
            previous_last_bare = bool(last_text) and bool(re.fullmatch(r'\d+', last_text))

        is_atomic = current_class in ATOMIC_CLASSES
        is_list = current_class in LIST_CLASSES
        geometry_paragraph = (
            previous_bottom is not None
            and top - previous_bottom > reference_gap * GAP_FACTOR
        ) or (
            previous_fill is not None
            and previous_fill < FILL_PARAGRAPH_END
            and indent > INDENT_TOL
            and current_class not in NO_INDENT_RULE
        )
        first_text = getattr(line[0][1].parsed_data.data, 'text', '') or ''
        # для списков учитываем и одиночный знак маркера («⎯» в отдельном span)
        marker = is_marker_text(first_text, bare=is_list)
        class_changed = previous_class is not None and previous_class != current_class

        if is_atomic:
            start = True
        elif current_class == 'HEADING':
            # Заголовок склеивается по строкам: продолжение переноса номера
            # раздела не содержит, а отдельный заголовок — содержит или
            # отделён разрывом. Иначе каждая строка заголовка = свой блок.
            numbered = bool(NUMBERED_RE.match(first_text))
            big_gap = (previous_bottom is not None
                       and top - previous_bottom > reference_gap * GAP_FACTOR)
            start = (index == 0 or class_changed
                     or previous_class != 'HEADING' or numbered or big_gap)
        elif current_class == 'CONTENT_ITEM':
            # Пункт содержания: новый начинается с номера («1.1.4 Анализ») или
            # с заглавного слова при наличии точечного заполнителя
            # («ЗАКЛЮЧЕНИЕ ......», «ПРИЛОЖЕНИЕ Д ......»). Перенос предыдущего
            # пункта — строчная буква без номера («учебных материалов ... 154»),
            # одиночные цифры/точки — тоже продолжение.
            stripped = first_text.strip()
            bare = bool(BARE_LINE_RE.match(stripped))
            numbered = bool(NUMBERED_RE.match(first_text))
            leader_entry = (
                bool(LEADER_RE.search(stripped))
                and stripped[:1].isalpha()
                and stripped[:1].isupper()
            )
            start = (index == 0 or class_changed
                     or (not bare
                         and (numbered or leader_entry or previous_last_bare)))
        elif is_list:
            # Новый пункт начинается там, где строка возвращается левее
            # предыдущей: маркер стоит у поля списка, а строки-продолжения
            # имеют висячий отступ вправо. Абсолютный отступ сюда не годится —
            # само поле списка может быть отступлено от текстовой области.
            # Вложенные номера («8.1 Вкладки») тоже начинают новый пункт.
            returned_to_margin = (
                previous_left is not None
                and left < previous_left - LIST_RETURN_TOL
            )
            numbered = bool(NUMBERED_RE.match(first_text))
            start = (marker or numbered or class_changed or index == 0
                     or returned_to_margin)
        else:
            # Многострочные классы: начало абзаца — строка с абзацного отступа
            # (пользовательское определение) либо большой разрыв / маркер.
            indent_rule = (indent > INDENT_TOL
                           and current_class not in NO_INDENT_RULE)
            start = (index == 0 or geometry_paragraph or indent_rule
                     or marker or class_changed)

        # Метка «начало» присваивается только ПЕРВОМУ span-у строки-начала.
        # Остальные span-ы строки (и все span-ы строк-продолжений) — 0.
        # Иначе модель учится дробить каждую строку на отдельные блоки:
        # merge_spans разрезает блок на каждом span-е с is_start=1.
        for idx, (geometry, block) in enumerate(line):
            labels[block.id] = 1 if (start and idx == 0) else 0
        previous_class = current_class

    return labels
