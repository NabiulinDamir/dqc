from base import BaseRule, ValidationError
from utils.Document import DocumentBlock, BlockParsedType
from utils.BlockClassificationResult import BlockClassifiedType
from typing import List

# class AfterImage(BaseRule):
#     id: str = "00000001"
#     @property
#     def validate(self, block: DocumentBlock, all_blocks: List[DocumentBlock]) -> bool:
#         errors = []

#         curr_block = block
#         do: 
#             if curr_block.id - 1 < 0: return False
#             curr_block = all_blocks[curr_block.id - 1]
#             if curr_block.parsed_type == BlockParsedType.IMAGE: return True
#         while curr_block.parsed_type != BlockParsedType.TEXT
        