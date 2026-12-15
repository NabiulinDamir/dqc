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
    TABLE       = "table"  # Строка таблицы (упрощенно)
    IMAGE       = "image"  # Подпись к рисунку/таблице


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
    row: Tuple[int, int] = (0, 0)         # Используй кортеж вместо списка
    col: Tuple[int, int] = (0, 0)          
    geometry: Optional[BlockGeometry]  = None 
    text_blocks: List[DocumentBlock] = None

@dataclass
class TableBlockData():
    cells: List[TableCell]

    @property
    def rows(self) -> int:
        if not self.cells:
            return 0
        return max(cell.row_end for cell in self.cells) + 1

    @property
    def cols(self) -> int:
        if not self.cells:
            return 0
        return max(cell.col_end for cell in self.cells) + 1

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


