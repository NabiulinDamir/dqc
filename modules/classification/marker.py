import re

from typing import List, Callable, Any
from dataclasses import dataclass


from utils.Document import (
    DocumentBlock,
    TextBlockData,
    BlockParsedType
)
from utils.BlockClassificationResult import BlockClassifiedType, BlockClassificationResult


class MarkerClassifier:
    """Классификатор блоков документации."""


    def classify(self, blocks: List[DocumentBlock]) -> List[DocumentBlock]:
        for index, block in enumerate(blocks):
            color = "#922384"
            if isinstance(block.parsed_data.data, TextBlockData):
                if block.parsed_data.data.typography:
                    color = block.parsed_data.data.typography.color
            else:
                # Для таблиц, изображений и других нетекстовых блоков
                # можно вернуть дефолт или определить цвет по типу блока
                pass

            block.classification_result = BlockClassificationResult(
                type=BlockClassifiedType.get_by_color(color.upper()),
                confidence=1.0,
                is_start=1 if self.is_start_of_block(block) else 0
            )
        
        return blocks

    def is_start_of_block(self, block: DocumentBlock) -> bool:
        """Определяет, является ли блок началом нового блока."""
        if(block.parsed_type == BlockParsedType.TEXT):
            return self.is_numbered_list_marker(block)
        return False



    def is_numbered_list_marker(self, block: DocumentBlock) -> bool:
        """Определяет, является ли блок элементом нумерованного списка."""
        text = block.parsed_data.data.text.strip()
        pattern = r"^(\d+|[a-zA-Zа-яА-Я])[\.\)]\s+"
        
        return bool(re.match(pattern, text))





