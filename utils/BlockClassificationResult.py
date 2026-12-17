from dataclasses import dataclass
from typing import Optional, Dict, Union
from enum import Enum

class BlockClassifiedType(Enum):
    TEXT                = "text"
    HEADING             = "heading"
    NUMBER_LIST_ITEM    = "number_list_item"
    MARKER_LIST_ITEM    = "marker_list_item"
    TABLE_CAPTION       = "table_caption"
    IMAGE_CAPTION       = "image_caption"
    FORMULA             = "formula"
    FOOTER              = "footer"
    CONTENT_ITEM        = "content_item"
    LISTING             = "listing"
    LISTING_CAPTION     = "listing_caption"
    LITERATURE_ITEM     = "literature_item"

    @classmethod
    def index(cls, enum_value: Union["BlockClassifiedType", str]) -> int:
        try:
            if isinstance(enum_value, str):
                enum_value = cls(enum_value)
            return _CACHED_MEMBERS.index(enum_value)
        except ValueError:
            return 0

    @classmethod
    def get_color(cls, enum_value: Union["BlockClassifiedType", str]) -> Optional[str]:
        try:
            if isinstance(enum_value, str):
                enum_value = cls(enum_value)
            return _CLASS_TO_COLORS.get(enum_value)
        except (ValueError, TypeError):
            return None

    @classmethod
    def from_index(cls, idx: int) -> "BlockClassifiedType":
        """Возвращает класс по его индексу (0-based).

        UNKNOWN в списке классов нет (его удаление зафиксировало размерность
        выхода у уже обученных моделей), поэтому вне диапазона отдаём базовый
        TEXT — симметрично index(), который на ошибку возвращает 0.
        """
        if 0 <= idx < len(_CACHED_MEMBERS):
            return _CACHED_MEMBERS[idx]
        return _CACHED_MEMBERS[0]

    @classmethod
    def get_by_color(cls, color: str) -> Optional["BlockClassifiedType"]:
        return _COLORS_TO_CLASS.get(color)


# Словари и кэшированные данные объявляем ниже, так как 
# они используют класс BlockClassifiedType

_COLORS_TO_CLASS: Dict[str, BlockClassifiedType] = {
    "#1F3864": BlockClassifiedType.HEADING,
    "#46FF3F": BlockClassifiedType.FOOTER,
    "#21D6DF": BlockClassifiedType.FORMULA,
    "#EE0000": BlockClassifiedType.MARKER_LIST_ITEM,
    "#FFC000": BlockClassifiedType.NUMBER_LIST_ITEM,
    "#ED7D31": BlockClassifiedType.IMAGE_CAPTION,
    "#7030A0": BlockClassifiedType.TABLE_CAPTION,
    "#000000": BlockClassifiedType.TEXT,
    "#106616": BlockClassifiedType.CONTENT_ITEM,
    "#DF21BB": BlockClassifiedType.LISTING,
    "#8D4294": BlockClassifiedType.LISTING_CAPTION,
    "#0070C0": BlockClassifiedType.LITERATURE_ITEM,
}

_CLASS_TO_COLORS: Dict[BlockClassifiedType, str] = {
    cls: color for color, cls in _COLORS_TO_CLASS.items()
}

# Кэшируем кортеж элементов для мгновенного поиска по индексу O(1) аллокаций
_CACHED_MEMBERS = tuple(BlockClassifiedType)

@dataclass
class BlockClassificationResult():
    type: Optional[BlockClassifiedType]  = None
    confidence: Optional[float]          = 0.0
    is_start: Optional[int]              = 0

