from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
from typing import Optional, List, Dict, Tuple
from pathlib import Path
import numpy as np

from utils.BlockClassificationResult import BlockClassificationResult

# ============================================================
# region Классы
# ============================================================

from enum import Enum
from typing import Dict, Optional


class BlockParsedType(Enum):
    UNKNOWN     = "unknown"
    TEXT        = "text"  # Обычный параграф
    TABLE       = "table"  # Таблица целиком
    TABLE_CELL  = "table_cell"  # Одна физическая ячейка таблицы
    IMAGE       = "image"  # Рисунок


@dataclass
class TextTypography():
    font_name: Optional[str]    = None  # Название шрифта
    font_size: Optional[float]  = None  # Размер шрифта
    color: Optional[str]        = None  # Цвет текста (например, в формате HEX)

@dataclass
class BlockGeometry():
    left: Optional[float]    = None  # Координата X (например, левый верхний угол)
    top: Optional[float]     = None  # Координата Y (например, левый верхний угол)
    right: Optional[float]   = None  # Координата X (например, правый нижний угол)
    bottom: Optional[float]  = None  # Координата Y (например,

    # margin_left: Optional[float]     = None
    # margin_top: Optional[float]      = None
    # margin_right: Optional[float]    = None
    # margin_bottom: Optional[float]   = None

@dataclass
class PageParameters():
    number: Optional[int]       = None  # Номер страницы
    width: Optional[float]   = None  # Ширина страницы
    height: Optional[float]  = None  # Высота страницы

@dataclass
class TextBlockData():
    # Текст
    text: Optional[str]         = None # Текст блока
    typography: Optional[TextTypography] = None

@dataclass
class ImageBlockData():  
    # Картинки
    saved_path: Optional[str]   = None  # Путь к сохраненной картинке
    width: Optional[float]   = None  # Ширина картинки
    height: Optional[float]  = None  # Высота картинки
    ext: Optional[str] = None

@dataclass
class TableCell():
    """Физическая ячейка таблицы.

    Объединённые ячейки задаются диапазоном строк и колонок:
    row=(0,1) - ячейка на две строки, col=(0,2) - на три колонки.
    """
    row: Tuple[int, int] = (0, 0)
    col: Tuple[int, int] = (0, 0)
    geometry: Optional[BlockGeometry] = None
    block_id: Optional[int] = None    # id блока-ячейки в плоском списке блоков
    is_header: bool = False           # входит в строку заголовков
    is_empty: bool = False            # пустая или прочерк

    @property
    def row_span(self) -> int:
        return self.row[1] - self.row[0] + 1

    @property
    def col_span(self) -> int:
        return self.col[1] - self.col[0] + 1

    @property
    def is_merged(self) -> bool:
        return self.row_span > 1 or self.col_span > 1


@dataclass
class TableBlockData():
    cells: List[TableCell] = None
    row_count: int = 0            # размер сетки по данным детектора
    col_count: int = 0
    header_rows: int = 0          # сколько верхних строк - шапка
    has_grid: bool = False        # обведена ли линиями
    detected_by: str = "lines"    # lines | grid - откуда взята таблица
    number: Optional[str] = None          # номер из подписи: «3», «2.1»
    inferred_number: Optional[str] = None # ожидаемый номер по порядку, если подписи нет
    caption_id: Optional[int] = None      # id блока подписи
    caption_inside_table: bool = False    # подпись попала внутрь прямоугольника таблицы
    first_reference_id: Optional[int] = None  # id первой ссылки в тексте
    is_continuation: bool = False         # «Продолжение таблицы N»

    @property
    def rows(self) -> int:
        if self.row_count:
            return self.row_count
        if not self.cells:
            return 0
        return max(cell.row[1] for cell in self.cells) + 1

    @property
    def cols(self) -> int:
        if self.col_count:
            return self.col_count
        if not self.cells:
            return 0
        return max(cell.col[1] for cell in self.cells) + 1

    @property
    def merged_count(self) -> int:
        return sum(1 for c in (self.cells or []) if c.is_merged)

@dataclass
class ParsedBlockData():
    data: Optional[TextBlockData | ImageBlockData | TableBlockData]  = None  # Данные блока
    geometry: Optional[BlockGeometry]                  = None # Геометрические параметры
    page_parameters: Optional[PageParameters]          = None # Данные страницы

@dataclass
class NormalizeTextBlockData():
    # Тектовые
    # text_vector: Optional[np.ndarray]                  = None  # Текстовый вектор
    has_capital_start: Optional[int]                   = None  # !Начинается ли с заглавной буквы
    proportion_capital_letters: Optional[float]        = None  # !Доля заглавных букв в тексте
    # Типографические      
    has_italic: Optional[int]                          = None  # !Наличие курсива
    has_blood: Optional[int]                           = None  # !Наличие жирного начертания
    relative_font_size: Optional[float]                = None  # !Размер шрифта относительно других блоков
    # relative_margin_top: Optional[float]               = None  # Относительный отступ снизу до сл. строки
    # relative_margin_bottom: Optional[float]            = None  # Относительный отступ сверху до пр. строки
    # relative_margin_left: Optional[float]              = None  # Относительный отступ слева до пр блока или до каря страницы
    
    # Геометрические       
    relative_space_left: Optional[float]               = None  # !Относительный отступ слева 0.5 - середина страницы
    relative_space_rigth: Optional[float]              = None  # !Относительный отступ справа 0.5 - середина страницы
    relative_space_top: Optional[float]                = None  # !Позиция относительно страницы 0.5 - середина
    relative_height: Optional[float]                   = None  # !Высота относительно страницы ---
    relative_width: Optional[float]                    = None  # !Ширина относительно страницы ---

    # Оформление строки/абзаца. Считаются на уровне строки (всем span-ам
    # строки присваивается значение строки), поэтому это признаки не блока,
    # а его позиции в абзаце — то, что нужно для различения заголовков,
    # подписей, формул и обычного текста.
    alignment: Optional[int]                           = None  # 0 - влево, 1 - по центру, 2 - вправо, 3 - по ширине
    relative_indent_left: Optional[float]              = None  # !Отступ строки от левой границы текстовой области; для первой строки абзаца это отступ первой строки
    relative_indent_right: Optional[float]             = None  # !Отступ строки от правой границы текстовой области
    relative_line_spacing: Optional[float]             = None  # !Межстрочный разрыв относительно медианного по документу
    is_paragraph_start: Optional[int]                  = None  # !Начинает ли строка новый абзац
    has_list_marker: Optional[int]                     = None  # !Начинается ли строка со знака маркера списка («1)», «—», «[3]»)

    # position_in_line: Optional[int]                    = None  # !Позиция в строке
    # position_in_page: Optional[int]                    = None  # !Позиция строки в документе
    # Контекстные      
    # prev_block_style_similarity: Optional[float]       = None  # Относительная схожесть с предыдущим блоком по стилевым параметрам
    # prev_block_classified_type: Optional[int]          = None  # !Классифицированный тип предыдущего блока (2 - заголовок)
    # prev_block_parsed_type: Optional[int]              = None  # !Реальный тип предыдущего блока (2 - картинка)
    # next_block_parsed_type: Optional[int]              = None  # !Реальный тип следующего блока (2 - картинка)
    

    def to_vector(self) -> np.ndarray:
        from dataclasses import fields
        scalars = [
            getattr(self, f.name) if getattr(self, f.name) is not None else 0.0
            for f in fields(self)
            if 'vector' not in f.name
        ]
        vectors = [
            np.array(getattr(self, f.name))
            for f in fields(self)
            if 'vector' in f.name and getattr(self, f.name) is not None
        ]
        return np.concatenate([scalars] + vectors) if vectors else np.array(scalars)

@dataclass
class DocumentBlock():
    id: Optional[int]                                           = None
    classification_result: Optional[BlockClassificationResult]  = None # Классифицированный тип блока
    parsed_type: Optional[BlockParsedType]                      = None # Реальный тип блока
    parsed_data: Optional[ParsedBlockData]                      = None # Данные для проверки на соответствие правилам
    normalized_data: Optional[NormalizeTextBlockData]           = None # Данные для классификации текста

class Document():
    name: Optional[str]         = None
    path: str                           # Путь к файлу документа (Обязателен)
    blocks: List[DocumentBlock] = []    # Список блоков документа

    def __init__(self, path: str):
        path_obj = Path(path)
        self.name = path_obj.stem
        self.path = path
        self.blocks = []

    def parse(self, parser):
        self.blocks = parser.parse(self.path) 

    def classify(self, classifier):
        classifier.classify(self.blocks)

    def markup(self, marker, output_path: str):
        marker.markup(self.blocks, self.path, output_path)


