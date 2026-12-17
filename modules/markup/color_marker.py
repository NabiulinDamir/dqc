from dataclasses import dataclass, field
from typing import Dict, List
import pymupdf
from utils.Document import (
    DocumentBlock,
    Document
)
from utils.BlockClassificationResult import BlockClassifiedType

@dataclass
class ColorMarker:
    def markup(self, blocks: List[DocumentBlock], file_path: str, output_path: str):
        doc = pymupdf.open(file_path)

        for block in blocks:

            page = doc[block.parsed_data.page_parameters.number - 1]
            geometry = block.parsed_data.geometry
            label = block.classification_result.type.value if block.classification_result and block.classification_result.type else "none"
                
            
            rect = pymupdf.Rect(
                geometry.left,
                geometry.top,
                geometry.right,
                geometry.bottom,
            )

            is_start = block.classification_result and block.classification_result.is_start

            rectangle_color = get_color_by_label(label)
            
            page.draw_rect(rect, color=rectangle_color, width=1.5)

            if is_start:
                page.draw_line(
                    p1=(geometry.left, geometry.bottom + 1.5),
                    p2=(geometry.right, geometry.bottom + 1.5),
                    color=(1, 0, 0),
                    width=1.5
                )

            page.insert_text(
                point=(geometry.right, geometry.top),
                text=str(label) + ('_start' if is_start else ''),
                fontsize=10,
                color=(1, 0, 0),   # RGB от 0 до 1 (красный)
                fontname="helv"    
            )

        doc.save(output_path)
        doc.close()

        return doc

    def markup_blocks(self, document: Document, blocks, file_path: str,
                      output_path: str):
        """Рисует один прямоугольник на структурный блок, а не на span-ы.

        Блок может переходить через границу страницы, поэтому его span-ы
        группируются по страницам и для каждой группы рисуется свой
        прямоугольник.
        """
        doc = pymupdf.open(file_path)
        by_id = {block.id: block for block in document.blocks}

        for block in blocks:
            spans = [by_id[index]
                     for index in range(block.start_id, block.end_id + 1)
                     if index in by_id]
            if not spans:
                continue

            color = get_color_by_label(block.type)
            by_page: Dict[int, List] = {}
            for span in spans:
                page_number = span.parsed_data.page_parameters.number
                by_page.setdefault(page_number, []).append(span)

            for page_number, page_spans in by_page.items():
                page = doc[page_number - 1]
                left = min(s.parsed_data.geometry.left for s in page_spans)
                top = min(s.parsed_data.geometry.top for s in page_spans)
                right = max(s.parsed_data.geometry.right for s in page_spans)
                bottom = max(s.parsed_data.geometry.bottom for s in page_spans)

                page.draw_rect(pymupdf.Rect(left, top, right, bottom),
                               color=color, width=1.2)
                page.insert_text(
                    point=(right - 60, top - 2),
                    text=f"{block.type} [{block.span_count}]",
                    fontsize=8, color=(1, 0, 0), fontname="helv",
                )

        doc.save(output_path)
        doc.close()
        return doc


def get_color_by_label(label: str) -> tuple[float, float, float]:
    hex_color = BlockClassifiedType.get_color(label)
    if hex_color is None:
        return (0,0,0)
    
    hex_color = hex_color.lstrip('#')

    r = int(hex_color[0:2], 16) / 255.0
    g = int(hex_color[2:4], 16) / 255.0
    b = int(hex_color[4:6], 16) / 255.0
    
    return (r, g, b)
