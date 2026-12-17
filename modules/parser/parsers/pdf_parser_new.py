import pymupdf
import json
import os
import re
import statistics
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from utils.Document import (
    DocumentBlock,
    ParsedBlockData,
    TextTypography,
    BlockGeometry,
    PageParameters,
    NormalizeTextBlockData,
    TextBlockData,
    ImageBlockData,
    TableCell,
    TableBlockData,
    BlockParsedType
)
from modules.blocks.labels import is_marker_text

class PdfParser:

    def __init__(self):
        self.pt_to = 25.4 / 72
        # self.HEADER_ZONE_LIMIT_MM = 15.0
        # self.FOOTER_ZONE_LIMIT_MM = 270.0
        self.tmp_font_sizes = []
        self.tmp_left_paddings = []

        self.doc = None

    def parse(self, pdf_path: str):
        """Парсит PDF на текстовые блоки, таблицы и изображения в порядке чтения."""
        self.doc = pymupdf.open(pdf_path)

        # ___________ 1. Извлечение блоков и группировка в строки ___________
        pages_lines: List[Tuple[PageParameters, List[List[DocumentBlock]]]] = []

        for page_id in range(self.doc.page_count):
            page = self.doc.load_page(page_id)

            page_params = PageParameters(
                number=page_id + 1,
                width=round(page.rect.width, 1),
                height=round(page.rect.height, 1)
            )

            page_blocks: List[DocumentBlock] = []

            self.extract_text_from_page(
                page=page,
                page_blocks=page_blocks,
                page_params=page_params,
            )

            self.extract_images_from_page(
                page=page,
                page_blocks=page_blocks,
                page_params=page_params,
            )

            self.extract_tables_from_page(
                page=page,
                page_blocks=page_blocks,
                page_params=page_params,
            )

            # Таблицы без рамок: find_tables их не видит, а ГОСТ сетку не требует
            self._detect_borderless_tables(
                page=page,
                page_blocks=page_blocks,
                page_params=page_params,
            )

            # Пустая страница раньше роняла парсер на sorted_blocks[0].
            if not page_blocks:
                continue

            pages_lines.append((page_params, self._group_into_lines(page_blocks)))

        self.doc.close()

        # ___________ 2. Медианные метрики оформления по документу ___________
        stats = self._collect_layout_stats(pages_lines)

        # ___________ 3. Нумерация и признаки в порядке чтения ___________
        all_blocks = self._assign_ids_and_features(pages_lines, stats)

        # ___________ 4. Связи таблиц с подписями и ссылками ___________
        self._link_tables(all_blocks)

        return all_blocks

    # ------------------------------------------------------------
    # region Строки и метрики оформления
    # ------------------------------------------------------------

    Y_TOLERANCE = 2.5          # допуск группировки по центру Y, пункты
    FILL_PARAGRAPH_END = 0.90  # короче этой доли ширины — предыдущий абзац закончился
    SPACING_PARAGRAPH = 1.35   # разрыв больше этой доли медианного — новый абзац

    @classmethod
    def _line_bounds(cls, line: List[DocumentBlock]) -> Tuple[float, float, float, float]:
        """Границы строки как объединение bbox её блоков."""
        geo = [b.parsed_data.geometry for b in line]
        return (
            min(g.left for g in geo),
            min(g.top for g in geo),
            max(g.right for g in geo),
            max(g.bottom for g in geo),
        )

    @classmethod
    def _reading_key(cls, block: DocumentBlock) -> float:
        """Позиция блока в порядке чтения.

        Таблицу ставим по верхнему краю, а не по центру: иначе её блок попадал
        бы в середину собственных ячеек и разрывал последовательность чтения.
        """
        geo = block.parsed_data.geometry
        if block.parsed_type == BlockParsedType.TABLE:
            return geo.top
        return (geo.top + geo.bottom) / 2

    def _group_into_lines(self, page_blocks: List[DocumentBlock]) -> List[List[DocumentBlock]]:
        """Группирует блоки страницы в строки по близости центров по Y."""
        def center_y(block: DocumentBlock) -> float:
            return self._reading_key(block)

        sorted_blocks = sorted(page_blocks, key=center_y)

        lines: List[List[DocumentBlock]] = []
        current_line = [sorted_blocks[0]]
        current_y = center_y(sorted_blocks[0])

        for block in sorted_blocks[1:]:
            y = center_y(block)
            if abs(y - current_y) <= self.Y_TOLERANCE:
                current_line.append(block)
            else:
                lines.append(current_line)
                current_line = [block]
                current_y = y

        if current_line:
            lines.append(current_line)

        for line in lines:
            line.sort(key=lambda b: b.parsed_data.geometry.left)

        return lines

    def _collect_layout_stats(self, pages_lines) -> Dict[str, float]:
        """Медианы по всему документу: кегль, границы текстовой области, интервал.

        Считаются ДО присвоения признаков. Раньше медиана бралась из накопленного
        префикса страниц, из-за чего relative_font_size на 5-й и на 160-й странице
        нормировался по-разному.
        """
        line_lefts: List[float] = []
        line_rights: List[float] = []
        line_gaps: List[float] = []

        for _, lines in pages_lines:
            prev_bottom = None
            for line in lines:
                left, top, right, bottom = self._line_bounds(line)
                line_lefts.append(left)
                line_rights.append(right)
                if prev_bottom is not None and top > prev_bottom:
                    line_gaps.append(top - prev_bottom)
                prev_bottom = bottom

        def median(values, default):
            return sorted(values)[len(values) // 2] if values else default

        def percentile(values, share, default):
            # Границы текстовой области по перцентилям, а не по медиане: из-за
            # коротких строк (списки, подписи, таблицы, формулы) медиана уезжает
            # внутрь блока и весь текст кажется имеющим отступы.
            if not values:
                return default
            ordered = sorted(values)
            idx = min(len(ordered) - 1, max(0, int(round(share * (len(ordered) - 1)))))
            return ordered[idx]

        text_left = percentile(line_lefts, 0.10, 60.0)
        text_right = percentile(line_rights, 0.90, 540.0)

        return {
            "font_size": median(self.tmp_font_sizes, 12) or 12,
            "text_left": text_left,
            "text_right": text_right,
            "text_width": max(text_right - text_left, 1.0),
            "line_spacing": median(line_gaps, 8.0) or 8.0,
        }

    @classmethod
    def _paragraph_alignment(cls, para: List[Dict], tol: float) -> int:
        """Выравнивание абзаца: 0 - влево, 1 - по центру, 2 - вправо, 3 - по ширине.

        Определяется по абзацу, а не по отдельной строке: одиночная строка с
        красной строкой геометрически неотличима от прижатой вправо, а последняя
        строка абзаца всегда короче остальных и по правому краю не ориентируется.
        """
        body = para[:-1] if len(para) > 1 else para

        left_flush = sum(1 for m in body if m["indent_left"] <= tol) / len(body)
        right_flush = sum(1 for m in body if m["indent_right"] <= tol) / len(body)

        edge_left = min(m["indent_left"] for m in para)
        edge_right = min(m["indent_right"] for m in para)
        center_offset = sorted(m["center"] for m in para)[len(para) // 2]

        if left_flush >= 0.6 and right_flush >= 0.6:
            return 3
        if left_flush >= 0.6:
            return 0
        if right_flush >= 0.6 and edge_left > 0.15:
            return 2
        if edge_left > 0.03 and edge_right > 0.03 and center_offset <= 0.03:
            return 1
        return 0

    def _assign_ids_and_features(self, pages_lines, stats: Dict[str, float]) -> List[DocumentBlock]:
        """Проставляет id блоков в порядке чтения и признаки оформления."""
        all_blocks: List[DocumentBlock] = []

        font_size_ref = stats["font_size"]
        text_left = stats["text_left"]
        text_right = stats["text_right"]
        text_width = stats["text_width"]
        line_spacing = stats["line_spacing"]

        # Допуск «выровнена по границе»: ~2 % ширины текстовой области
        tol = max(2.0, 0.02 * text_width) / text_width

        block_id = 0

        for _, lines in pages_lines:
            # 1. Метрика каждой строки
            metrics: List[Dict] = []
            for line in lines:
                left, top, right, bottom = self._line_bounds(line)
                metrics.append({
                    "line": line,
                    "top": top,
                    "bottom": bottom,
                    "indent_left": (left - text_left) / text_width,
                    "indent_right": (text_right - right) / text_width,
                    "fill": max(right - left, 1.0) / text_width,
                    "center": abs(
                        (left + right) / 2 - (text_left + text_right) / 2) / text_width,
                    "non_text": any(b.parsed_type != BlockParsedType.TEXT for b in line),
                    "gap": line_spacing,
                    "para_start": False,
                })

            # 2. Межстрочный разрыв и признак начала абзаца
            for idx, m in enumerate(metrics):
                if idx > 0:
                    gap = m["top"] - metrics[idx - 1]["bottom"]
                    m["gap"] = gap if gap > 0 else line_spacing
                # Картинка или таблица всегда разрывает абзац: иначе подпись к
                # рисунку унаследует выравнивание текста над ним.
                m["para_start"] = (
                    idx == 0
                    or m["non_text"]
                    or metrics[idx - 1]["non_text"]
                    or metrics[idx - 1]["fill"] < self.FILL_PARAGRAPH_END
                    or m["gap"] > line_spacing * self.SPACING_PARAGRAPH
                )

            # 3. Склейка строк в абзацы — нужна только для выравнивания;
            #        блоки при этом остаются плоским списком.
            paragraphs: List[List[Dict]] = []
            for m in metrics:
                if m["para_start"] or not paragraphs:
                    paragraphs.append([m])
                else:
                    paragraphs[-1].append(m)

            for para in paragraphs:
                alignment = self._paragraph_alignment(para, tol)
                for m in para:
                    m["alignment"] = alignment

            # 4. Присвоение признаков блокам
            for m in metrics:
                for block in m["line"]:
                    block.id = block_id
                    block_id += 1

                    if block.parsed_type == BlockParsedType.TEXT:
                        nd = block.normalized_data
                        nd.relative_font_size = round(
                            block.parsed_data.data.typography.font_size / font_size_ref, 2)
                        nd.alignment = m["alignment"]
                        nd.relative_indent_left = round(m["indent_left"], 3)
                        nd.relative_indent_right = round(m["indent_right"], 3)
                        nd.relative_line_spacing = round(min(m["gap"] / line_spacing, 3.0), 2)
                        nd.is_paragraph_start = int(m["para_start"])
                        nd.has_list_marker = int(is_marker_text(
                            getattr(block.parsed_data.data, 'text', '') or '',
                            bare=True))

                    all_blocks.append(block)

        return all_blocks
 

    # def getTextBlocks(self, page) -> List[DocumentBlock]:

# endregion
# ============================================================
# region Текст
# ============================================================
    def extract_text_from_page(
        self,
        page: pymupdf.Page,
        page_blocks: List[DocumentBlock],
        page_params: PageParameters,
    ):
        page_dict = page.get_text("dict")
        for block in page_dict.get("blocks", []):

            for line in block.get("lines", []):

                for span_idx, span in enumerate(line.get("spans", [])):

                    t_text = _clean_text(span.get("text", ""))

                    if not t_text: continue

                    t_size = round(span.get("size"), 1)
                    t_font = span.get("font", "")
                    t_color = _get_hex(span.get("color", 0))

                    self.tmp_font_sizes.append(t_size)
                    self.tmp_left_paddings.append(span.get("bbox", 0)[0])

                    p_left     = span.get("bbox", 0)[0]
                    p_right    = span.get("bbox", 0)[2]
                    p_top      = span.get("bbox", 0)[1]
                    p_bottom   = span.get("bbox", 0)[3]


                    typography_params = TextTypography(
                        font_name=t_font,
                        font_size=t_size,
                        color=t_color,
                    )

                    structure_block = DocumentBlock(
                        id=None,                            # Устанавливается позже на сортировке
                        parsed_type=BlockParsedType.TEXT,
                        parsed_data=ParsedBlockData(
                            data=TextBlockData(
                                text=t_text,
                                typography= typography_params,
                            ), 
                            geometry=BlockGeometry(
                                left   = p_left,
                                right  = p_right,
                                top    = p_top,
                                bottom = p_bottom,
                            ),
                            page_parameters=page_params,
                        ),
                        normalized_data=NormalizeTextBlockData(
                            has_italic=(typography_params.font_name is not None and "Italic" in typography_params.font_name) and 1 or 0,
                            has_blood=(typography_params.font_name is not None and "Bold" in typography_params.font_name) and 1 or 0,
                            has_capital_start=(t_text[0].isalpha() and t_text[0].isupper()) and 1 or 0,
                            proportion_capital_letters=round(sum(c.isupper() for c in t_text) / max(1, sum(c.isalpha() for c in t_text)), 2),
                            relative_space_left = round(p_left / page_params.width, 2),
                            relative_space_rigth= round(p_right / page_params.width, 2),
                            relative_space_top = round(p_top / page_params.height, 2),
                            relative_height=round((p_bottom - p_top) / page_params.height, 3),
                            relative_width=round((p_right - p_left) / page_params.width, 3),
                            relative_font_size= None,  # Устанавливается позже на сортировке
                        ),
                    )
                    page_blocks.append(structure_block)


# endregion
# ============================================================
# region Изображения
# ============================================================

    def extract_images_from_page(   
        self,
        page: pymupdf.Page,
        page_blocks: List[DocumentBlock],
        page_params: PageParameters,
    ):
        images = page.get_images(full=True)
        for img_idx, img in enumerate(images):
            try:
                xref = img[0]
                base_image = self.doc.extract_image(xref)

                image_rects = page.get_image_rects(xref)

                # output_dir = "extracted_images"
                # os.makedirs(output_dir, exist_ok=True)
                # image_filename = (
                #     f"page_{page_params.number + 1}_img_{img_idx}.{base_image['ext']}"
                # )
                # image_path = os.path.join(output_dir, image_filename)

                # with open(image_path, "wb") as f:
                #     f.write(base_image["image"])

                block = DocumentBlock(
                    parsed_type=BlockParsedType.IMAGE,
                    parsed_data=ParsedBlockData(
                        data=ImageBlockData(
                            width=base_image["width"],
                            height=base_image["height"],
                            ext=base_image["ext"],
                            saved_path="image_path",
                        ),
                        geometry=BlockGeometry(
                            left=int(image_rects[0].x0),
                            right=int(image_rects[0].x1),
                            top=int(image_rects[0].y0),
                            bottom=int(image_rects[0].y1),
                        ),
                        page_parameters=page_params
                    ),
                    normalized_data=NormalizeTextBlockData()
                )

                page_blocks.append(block)

            except Exception as e:
                print(f"[ERROR] - Ошибка парсинга изображения: {e}")
                continue
        
# endregion
# ============================================================
# region Таблицы
# ============================================================

    
    def extract_tables_from_page(
        self,
        page: pymupdf.Page,
        page_blocks: List[DocumentBlock],
        page_params: PageParameters,
    ):
        """Разбирает таблицы на блоки-ячейки, сохраняя таблицу как один блок.

        Таблица остаётся узлом графа (parsed_type=TABLE), но её содержимое не
        выбрасывается из плоского списка, а превращается в блоки TABLE_CELL:
        у ячейки появляются id, геометрия, типографика и признаки. Без этого
        нормоконтроль теряет примерно четверть документа - столько span-ов
        живут внутри таблиц.

        Объединённые ячейки (2x1, 1x3 и т. п.) задаются диапазоном
        row=(r0, r1), col=(c0, c1): логические позиции, попавшие в один
        физический прямоугольник, считаются одной ячейкой.
        """
        try:
            tabs = page.find_tables(strategy="lines")
        except Exception as e:
            print(f"[ERROR] find_tables на стр. {page_params.number}: {e}")
            return

        if not tabs or not tabs.tables:
            return

        for tab in tabs.tables:
            try:
                self._extract_one_table(page, tab, page_blocks, page_params)
            except Exception as e:
                print(f"[ERROR] Ошибка парсинга таблицы на стр. {page_params.number}: {e}")

    def _extract_one_table(self, page, tab, page_blocks, page_params):
        table_data = tab.extract()
        if not table_data:
            return

        n_rows = len(table_data)
        n_cols = max(len(r) for r in table_data) or 1
        t_x0, t_y0, t_x1, t_y1 = tab.bbox
        cell_boxes = [c for c in tab.cells if c]
        if not cell_boxes:
            return

        # 1. Логическая сетка -> физическая ячейка (объединения склеиваются)
        exp_w = (t_x1 - t_x0) / n_cols
        exp_h = (t_y1 - t_y0) / n_rows

        bbox_to_positions: Dict[tuple, List[Tuple[int, int]]] = defaultdict(list)
        for r_idx in range(n_rows):
            for c_idx in range(n_cols):
                ex0 = t_x0 + c_idx * exp_w
                ey0 = t_y0 + r_idx * exp_h
                best_bbox, best_overlap = None, 0.0
                for phys in cell_boxes:
                    px0, py0, px1, py1 = phys
                    ox = max(0.0, min(ex0 + exp_w, px1) - max(ex0, px0))
                    oy = max(0.0, min(ey0 + exp_h, py1) - max(ey0, py0))
                    if ox * oy > best_overlap:
                        best_overlap = ox * oy
                        best_bbox = phys
                if best_bbox is not None:
                    bbox_to_positions[tuple(best_bbox)].append((r_idx, c_idx))

        # 2. Одна физическая ячейка = один блок. Текст берётся строками из
        #    прямоугольника, а не из tab.extract(): так сохраняются перенос
        #    внутри ячейки и настоящая геометрия строк для выравнивания.
        items: List[Tuple[TableCell, DocumentBlock, List[Dict]]] = []

        for bbox_tuple, positions in bbox_to_positions.items():
            rows = [p[0] for p in positions]
            cols = [p[1] for p in positions]
            lines = self._cell_lines(page, bbox_tuple)
            geometry = BlockGeometry(
                left=bbox_tuple[0], top=bbox_tuple[1],
                right=bbox_tuple[2], bottom=bbox_tuple[3],
            )

            text = self._cell_text(lines)
            if not text:
                first_r, first_c = min(rows), min(cols)
                if first_r < n_rows and first_c < len(table_data[first_r]):
                    val = table_data[first_r][first_c]
                    text = str(val).strip() if val else ""

            block = DocumentBlock(
                id=None,
                parsed_type=BlockParsedType.TABLE_CELL,
                parsed_data=ParsedBlockData(
                    data=TextBlockData(
                        text=text,
                        typography=self._dominant_typography(lines),
                    ),
                    geometry=geometry,
                    page_parameters=page_params,
                ),
                normalized_data=NormalizeTextBlockData(),
            )

            cell = TableCell(
                row=(min(rows), max(rows)),
                col=(min(cols), max(cols)),
                geometry=geometry,
                is_empty=not text or text in {"-", "—", "–"},
            )
            items.append((cell, block, lines))

        items.sort(key=lambda it: (it[0].row[0], it[0].col[0]))
        cells = [it[0] for it in items]

        # 3. Шапка и признаки ячеек. Кегль нормируем по таблице, а не по
        #    документу: в таблицах он обычно мельче основного текста.
        header_rows = self._detect_header_rows(page, (t_x0, t_y0, t_x1, t_y1), items)
        for cell, _, _ in items:
            cell.is_header = cell.row[0] < header_rows
        sizes = [
            block.parsed_data.data.typography.font_size
            for _, block, _ in items
            if block.parsed_data.data.typography
            and block.parsed_data.data.typography.font_size
        ]
        size_ref = sorted(sizes)[len(sizes) // 2] if sizes else 0

        for cell, block, lines in items:
            self._fill_cell_features(cell, block, lines, page_params, size_ref)

        table_block = DocumentBlock(
            id=None,
            parsed_type=BlockParsedType.TABLE,
            parsed_data=ParsedBlockData(
                data=TableBlockData(
                    cells=cells,
                    row_count=n_rows,
                    col_count=n_cols,
                    header_rows=header_rows,
                    has_grid=self._has_grid(page, (t_x0, t_y0, t_x1, t_y1)),
                    detected_by="lines",
                ),
                geometry=BlockGeometry(
                    left=int(t_x0), top=int(t_y0),
                    right=int(t_x1), bottom=int(t_y1),
                ),
                page_parameters=page_params,
            ),
            normalized_data=NormalizeTextBlockData(),
        )

        # 4. Таблица и её ячейки уходят в общий плоский список
        page_blocks.append(table_block)
        page_blocks.extend(block for _, block, _ in items)

        # 5. Поглощённые span-ы убираем; картинки и вложенные таблицы не трогаем
        page_blocks[:] = [
            b for b in page_blocks
            if b is table_block
            or b.parsed_type is not BlockParsedType.TEXT
            or not _point_in_bbox(
                (b.parsed_data.geometry.left + b.parsed_data.geometry.right) / 2,
                (b.parsed_data.geometry.top + b.parsed_data.geometry.bottom) / 2,
                [t_x0, t_y0, t_x1, t_y1],
            )
        ]

    # ------------------------------------------------------------
    # region Ячейки: содержимое, признаки, шапка
    # ------------------------------------------------------------

    @staticmethod
    def _cell_lines(page, bbox_tuple) -> List[Dict]:
        """Строки текста внутри прямоугольника ячейки, с геометрией и типографикой."""
        rect = pymupdf.Rect(bbox_tuple)
        data = page.get_text(
            "dict", clip=rect, flags=pymupdf.TEXT_PRESERVE_WHITESPACE)
        lines: List[Dict] = []

        for block in data.get("blocks", []):
            for line in block.get("lines", []):
                spans = [s for s in line.get("spans", []) if s.get("text", "").strip()]
                if not spans:
                    continue
                lines.append({
                    "text": _clean_text("".join(s["text"] for s in spans)),
                    "bbox": line.get("bbox", (0, 0, 0, 0)),
                    "fonts": [s.get("font", "") for s in spans],
                    "sizes": [round(s.get("size", 0) or 0, 1) for s in spans],
                    "colors": [_get_hex(s.get("color", 0) or 0) for s in spans],
                })

        return lines

    @staticmethod
    def _cell_text(lines: List[Dict]) -> str:
        return "\n".join(l["text"] for l in lines).strip()

    @staticmethod
    def _dominant_typography(lines: List[Dict]) -> Optional[TextTypography]:
        fonts: List[str] = []
        sizes: List[float] = []
        colors: List[str] = []
        for l in lines:
            fonts += l["fonts"]
            sizes += [s for s in l["sizes"] if s]
            colors += l["colors"]

        if not fonts:
            return None

        return TextTypography(
            font_name=Counter(fonts).most_common(1)[0][0],
            font_size=round(Counter(sizes).most_common(1)[0][0], 1) if sizes else None,
            color=Counter(colors).most_common(1)[0][0] if colors else "#000000",
        )

    @staticmethod
    def _has_grid(page, bbox_tuple, min_lines: int = 4) -> bool:
        """Обведена ли таблица линиями (проверка «оформлена сеткой»)."""
        rect = pymupdf.Rect(bbox_tuple)
        count = 0
        for drawing in page.get_drawings():
            try:
                if pymupdf.Rect(drawing["rect"]).intersects(rect):
                    count += 1
                    if count >= min_lines:
                        return True
            except Exception:
                continue
        return False

    @staticmethod
    def _horizontal_lines(page, bbox_tuple) -> List[Tuple[float, float]]:
        """Горизонтальные линии внутри таблицы как (y, толщина)."""
        rect = pymupdf.Rect(bbox_tuple)
        found: List[Tuple[float, float]] = []
        for drawing in page.get_drawings():
            try:
                r = pymupdf.Rect(drawing["rect"])
            except Exception:
                continue
            if r.height > 1.5 or not r.intersects(rect):
                continue
            found.append(((r.y0 + r.y1) / 2, float(drawing.get("width") or 1.0)))
        return found

    @classmethod
    def _detect_header_rows(cls, page, table_bbox, items) -> int:
        """Сколько верхних строк - шапка.

        Два признака из оформления: жирный шрифт в строке либо утолщённая
        горизонтальная линия под ней (ГОСТ требует отделять заголовки граф
        линией, на практике её делают толще остальных). Без второго признака
        на документах без полужирного в таблицах шапка не находится никогда.
        """
        stats: Dict[int, List[bool]] = defaultdict(list)
        for cell, block, _ in items:
            if cell.row[0] != cell.row[1] or cell.is_empty:
                continue
            font = block.parsed_data.data.typography
            stats[cell.row[0]].append(bool(font and "Bold" in (font.font_name or "")))

        header = 0
        for row_idx in sorted(stats):
            flags = stats[row_idx]
            if sum(flags) / len(flags) >= 0.5:
                header = row_idx + 1
            else:
                break
        if header:
            return header

        lines = cls._horizontal_lines(page, table_bbox)
        if len(lines) < 3:
            return 0

        widths = [w for _, w in lines]
        ref = sorted(widths)[len(widths) // 2] or 1.0
        bottoms = [cell.geometry.bottom for cell, _, _ in items if cell.row[0] == 0]
        if not bottoms:
            return 0

        first_row_bottom = max(bottoms)
        thick_under_header = any(
            w > ref * 1.15 and abs(y - first_row_bottom) <= 2.0 for y, w in lines
        )
        if thick_under_header:
            return 1

        # Ни полужирного, ни утолщённой линии в оформлении нет (типично для
        # Word-таблиц, где все границы рисуются одинаково). Остаётся структурный
        # признак: по ГОСТ заголовки граф обязательны, поэтому шапкой считаем
        # первую строку, если она заполнена целиком.
        row0 = [(cell, block) for cell, block, _ in items if cell.row[0] == 0]
        if not row0 or any(cell.is_empty for cell, _ in row0):
            return 0

        # По длине текста судить нельзя: в числовых таблицах строка данных
        # короче заголовка. Проверяем иначе - в шапке не должно быть ячеек-чисел.
        for _, block in row0:
            text = (block.parsed_data.data.text or "").strip()
            if re.fullmatch(r"[-+•.,\s%\d]+", text):
                return 0

        return 1

    def _fill_cell_features(self, cell, block, lines, page_params, size_ref):
        """Признаки ячейки. Отступы и выравнивание - относительно самой ячейки.

        В таблице именно это различает текстовые и числовые столбцы, а не
        положение относительно полей страницы.
        """
        geo = cell.geometry
        nd = block.normalized_data
        box_w = max(geo.right - geo.left, 1.0)
        box_h = max(geo.bottom - geo.top, 1.0)
        text = block.parsed_data.data.text or ""
        typo = block.parsed_data.data.typography

        nd.has_italic = int(bool(typo and "Italic" in (typo.font_name or "")))
        nd.has_blood = int(bool(typo and "Bold" in (typo.font_name or "")))
        nd.has_capital_start = int(bool(text) and text[0].isalpha() and text[0].isupper())

        letters = sum(1 for ch in text if ch.isalpha())
        nd.proportion_capital_letters = (
            round(sum(1 for ch in text if ch.isupper()) / letters, 2) if letters else 0.0)

        if page_params.width and page_params.height:
            nd.relative_space_left = round(geo.left / page_params.width, 2)
            nd.relative_space_rigth = round(geo.right / page_params.width, 2)
            nd.relative_space_top = round(geo.top / page_params.height, 2)
            nd.relative_height = round(box_h / page_params.height, 3)
            nd.relative_width = round(box_w / page_params.width, 3)

        if typo and typo.font_size and size_ref:
            nd.relative_font_size = round(typo.font_size / size_ref, 2)

        # Начало абзаца - признак текстового блока; для ячейки он не определён
        # (её положение в структуре живёт в TableCell.row/col). None уходит в
        # вектор как 0.0, но в JSON остаётся честной пустотой, а не выдумкой.
        nd.is_paragraph_start = None
        if not lines:
            nd.alignment = None
            return

        body = []
        for l in lines:
            x0, y0, x1, y1 = l["bbox"]
            body.append({
                "indent_left": (x0 - geo.left) / box_w,
                "indent_right": (geo.right - x1) / box_w,
                "center": abs((x0 + x1) / 2 - (geo.left + geo.right) / 2) / box_w,
                "top": y0,
                "bottom": y1,
            })

        # Поля ячейки обычно небольшие, допуск шире, чем для страницы
        nd.alignment = self._paragraph_alignment(body, 0.08)
        nd.relative_indent_left = round(body[0]["indent_left"], 3)
        nd.relative_indent_right = round(min(m["indent_right"] for m in body), 3)

        heights = [max(m["bottom"] - m["top"], 1.0) for m in body]
        ref = sorted(heights)[len(heights) // 2]
        gaps = [body[i]["top"] - body[i - 1]["bottom"] for i in range(1, len(body))]
        gap = max(gaps) if gaps else ref
        nd.relative_line_spacing = round(min(max(gap, ref) / ref, 3.0), 2)

    # ------------------------------------------------------------
    # region Связи таблицы с подписью и ссылками
    # ------------------------------------------------------------

    TABLE_CAPTION_RE = re.compile(
        r"^\s*таблиц[а-яё]*\s*(\d+(?:[.\u2013\-]\d+)*)", re.IGNORECASE)
    TABLE_REFERENCE_RE = re.compile(
        r"таблиц[а-яё]*\s*(?:№|n)?\s*(\d+(?:[.\u2013\-]\d+)*)", re.IGNORECASE)
    TABLE_CONTINUATION_RE = re.compile(
        r"^\s*(?:продолжение|окончание)\s*таблиц[а-яё]*\s*(\d+(?:[.\u2013\-]\d+)*)?",
        re.IGNORECASE)

    @staticmethod
    def _normalize_number(raw) -> Optional[str]:
        """«2–1», «2-1», «3» -> «2.1», «3»."""
        if not raw:
            return None
        return re.sub(r"[\u2013\-]", ".", str(raw).strip())

    def _link_tables(self, blocks: List[DocumentBlock]) -> None:
        """Привязывает к таблице подпись, номер, первую ссылку и перенос.

        Делается структурно, по тексту и порядку, а не по классу модели:
        TABLE_CAPTION определяется с precision ~0.3, а подпись «Таблица N — …»
        ищется регуляркой надёжно. id к этому моменту уже проставлены.
        """
        tables = [b for b in blocks if b.parsed_type == BlockParsedType.TABLE]
        if not tables:
            return

        # Ячейка и её блок намеренно делят один объект геометрии, поэтому
        # сопоставить их можно по идентичности - без лишних полей в модели.
        cell_id_by_geo = {
            id(b.parsed_data.geometry): b.id for b in blocks
            if b.parsed_type == BlockParsedType.TABLE_CELL
        }
        blocks_by_id = {b.id: b for b in blocks if b.id is not None}
        for table in tables:
            for cell in table.parsed_data.data.cells or []:
                block_id = cell_id_by_geo.get(id(cell.geometry))
                if block_id is not None:
                    cell.block_id = block_id

        texts = [
            b for b in blocks
            if b.parsed_type == BlockParsedType.TEXT and b.id is not None
        ]

        claimed = set()
        last_number = 0

        for table in sorted(tables, key=lambda b: b.id):
            data = table.parsed_data.data
            page_no = table.parsed_data.page_parameters.number

            same_page = [b for b in texts
                         if b.id < table.id
                         and b.parsed_data.page_parameters.number == page_no]

            # 1. Подпись над таблицей. Ищем в шести блоках выше: четыре не
            #    покрывают случай, когда между подписью и таблицей стоит
            #    рисунок или абзац переноса.
            for candidate in reversed(same_page[-6:]):
                if candidate.id in claimed:
                    continue
                text = (candidate.parsed_data.data.text or "").strip()

                continuation = self.TABLE_CONTINUATION_RE.match(text)
                if continuation:
                    data.is_continuation = True
                    number = self._normalize_number(continuation.group(1))
                    if number:
                        data.number = number
                        data.caption_id = candidate.id
                        claimed.add(candidate.id)
                    break

                match = self.TABLE_CAPTION_RE.match(text)
                if match:
                    data.number = self._normalize_number(match.group(1))
                    data.caption_id = candidate.id
                    claimed.add(candidate.id)
                    break

            # 2. Подпись могла попасть внутрь прямоугольника таблицы (Word
            #    рисует рамку вокруг строки подписи) - тогда ищем её в первой
            #    ячейке и отмечаем отдельно: это само по себе нарушение.
            if data.number is None:
                for cell in sorted((c for c in data.cells or [] if c.row[0] == 0),
                                   key=lambda c: c.col[0])[:2]:
                    block = blocks_by_id.get(cell.block_id)
                    if block is None:
                        continue
                    match = self.TABLE_CAPTION_RE.match(
                        block.parsed_data.data.text or "")
                    if match:
                        data.number = self._normalize_number(match.group(1))
                        data.caption_id = cell.block_id
                        data.caption_inside_table = True
                        break

            # 3. Ссылка в тексте ищется по всему документу до таблицы, а не
            #    только на её странице: «…приведено в таблице 3» обычно стоит
            #    на странице раньше.
            if data.number:
                for candidate in texts:
                    if candidate.id >= table.id or candidate.id == data.caption_id:
                        continue
                    found = self.TABLE_REFERENCE_RE.findall(
                        candidate.parsed_data.data.text or "")
                    if any(self._normalize_number(n) == data.number for n in found):
                        data.first_reference_id = candidate.id
                        break

            # 4. Если подписи нет, номер не выдумываем - фиксируем ожидаемый по
            #    порядку. На нём строится проверка сквозной нумерации, и она же
            #    отличает «забыли подпись» от «нарушен порядок номеров».
            if data.number:
                head = str(data.number).split(".")[0]
                if head.isdigit():
                    last_number = int(head)
            else:
                data.inferred_number = str(last_number + 1)

    # ------------------------------------------------------------
    # region Таблицы без рамок
    # ------------------------------------------------------------

    GRID_MIN_ROWS = 3          # строк, чтобы признать сетку таблицей
    GRID_MIN_COLS = 2          # колонок
    GRID_COL_GAP = 18.0        # пустой зазор между колонками, пункты (~0.6 см)
    GRID_ALIGN_TOL = 6.0       # разброс начал одной колонки, пункты
    GRID_ROW_GAP = 2.0         # максимальный разрыв строк в долях высоты строки

    def _detect_borderless_tables(self, page, page_blocks, page_params):
        """Таблицы без границ: регулярная сетка колонок по пустым зазорам.

        Стратегия "lines" находит только таблицы с рамками, а ГОСТ сетку не
        требует. Здесь строки, в которых блоки разделены заметным пустым зазором
        и повторяют начала блоков соседних строк, склеиваются в таблицу, а сами
        блоки становятся её ячейками.
        """
        taken = []
        for b in page_blocks:
            if b.parsed_type in (BlockParsedType.TABLE, BlockParsedType.TABLE_CELL):
                g = b.parsed_data.geometry
                taken.append((g.left, g.top, g.right, g.bottom))

        def is_taken(block):
            g = block.parsed_data.geometry
            return any(
                _point_in_bbox((g.left + g.right) / 2, (g.top + g.bottom) / 2, box)
                for box in taken
            )

        free = [b for b in page_blocks
                if b.parsed_type == BlockParsedType.TEXT and not is_taken(b)]
        if len(free) < self.GRID_MIN_ROWS * self.GRID_MIN_COLS:
            return

        runs: List[List[List[DocumentBlock]]] = []
        current: List[List[DocumentBlock]] = []

        for line in self._group_into_lines(free):
            blocks = sorted(line, key=lambda b: b.parsed_data.geometry.left)
            cols = 1 + sum(
                1 for prev, cur in zip(blocks, blocks[1:])
                if cur.parsed_data.geometry.left - prev.parsed_data.geometry.right
                >= self.GRID_COL_GAP
            )
            if cols >= self.GRID_MIN_COLS and len(blocks) >= self.GRID_MIN_COLS:
                if current and not self._rows_adjacent(current[-1], blocks):
                    runs.append(current)
                    current = []
                current.append(blocks)
            elif current:
                runs.append(current)
                current = []

        if current:
            runs.append(current)

        for run in runs:
            if len(run) >= self.GRID_MIN_ROWS:
                self._build_grid_table(page, run, page_blocks, page_params)

    def _rows_adjacent(self, prev_blocks, blocks) -> bool:
        """Идут ли строки подряд: без абзацного разрыва между ними."""
        prev_bottom = max(b.parsed_data.geometry.bottom for b in prev_blocks)
        top = min(b.parsed_data.geometry.top for b in blocks)
        ref = statistics.mean(
            max(b.parsed_data.geometry.bottom - b.parsed_data.geometry.top, 1.0)
            for b in prev_blocks)
        return 0 <= (top - prev_bottom) <= max(ref, 1.0) * self.GRID_ROW_GAP

    LIST_MARKER_RE = re.compile(
        r"^\s*(?:\d+[.)]|[а-яёa-z][.)]|[-–—•⎯])\s*$", re.IGNORECASE)

    def _looks_like_list(self, confirmed, col_x) -> bool:
        """Первая колонка из маркеров - это список, а не таблица.

        Двухколоночная сетка «1) | Управлять группами…» или «⎯ | Добавить…»
        геометрически неотличима от таблицы, но таблицей не является, и
        нормоконтроль по ней дал бы ложные нарушения.
        """
        if len(col_x) < 2:
            return False

        first, second = col_x[0], col_x[1]
        total, markers = 0, 0

        for blocks in confirmed:
            for block in blocks:
                g = block.parsed_data.geometry
                if abs(g.left - first) > self.GRID_ALIGN_TOL:
                    continue
                if g.right > second - self.GRID_ALIGN_TOL:
                    continue
                total += 1
                if self.LIST_MARKER_RE.match(block.parsed_data.data.text or ""):
                    markers += 1

        return total >= 2 and markers / total >= 0.5

    def _build_grid_table(self, page, run, page_blocks, page_params):
        """Собирает таблицу из подтверждённой сетки строк без рамок."""
        starts = sorted(b.parsed_data.geometry.left for blocks in run for b in blocks)

        groups: List[List[float]] = []
        for x in starts:
            if groups and x - groups[-1][-1] <= self.GRID_ALIGN_TOL:
                groups[-1].append(x)
            else:
                groups.append([x])

        col_x = [sum(g) / len(g) for g in groups]
        if len(col_x) < self.GRID_MIN_COLS:
            return

        # строки должны опираться на одни и те же колонки, иначе это просто
        # разбросанные по странице подписи, а не таблица
        confirmed = []
        for blocks in run:
            hits = sum(
                1 for b in blocks
                if min(abs(b.parsed_data.geometry.left - x) for x in col_x)
                <= self.GRID_ALIGN_TOL
            )
            if hits >= max(1, int(len(blocks) * 0.6)):
                confirmed.append(blocks)

        if len(confirmed) < self.GRID_MIN_ROWS:
            return

        right_edge = max(b.parsed_data.geometry.right for blocks in confirmed for b in blocks)

        # Прямоугольность: колонка считается настоящей, если в ней есть ячейка
        # в большинстве строк. Без этого «таблицей» становился любой блок из
        # подписей на титульном листе.
        usage = defaultdict(int)
        for blocks in confirmed:
            for b in blocks:
                idx = min(range(len(col_x)),
                          key=lambda i: abs(b.parsed_data.geometry.left - col_x[i]))
                usage[idx] += 1

        needed = max(2, int(len(confirmed) * 0.6))
        live = [i for i in range(len(col_x)) if usage[i] >= needed]
        if len(live) < self.GRID_MIN_COLS:
            return

        col_x = [col_x[i] for i in live]
        bounds = col_x + [max(right_edge, col_x[-1] + 1.0)]

        # Проверка до мутации блоков: дальше мы меняем parsed_type и геометрию,
        # и откатывать их пришлось бы вручную.
        if self._looks_like_list(confirmed, col_x):
            return

        items = []
        for r, blocks in enumerate(confirmed):
            row_top = min(b.parsed_data.geometry.top for b in blocks)
            row_bottom = max(b.parsed_data.geometry.bottom for b in blocks)

            for block in sorted(blocks, key=lambda b: b.parsed_data.geometry.left):
                g = block.parsed_data.geometry
                c0 = min(range(len(col_x)), key=lambda i: abs(g.left - col_x[i]))
                c1 = c0
                while c1 + 1 < len(col_x) and bounds[c1 + 1] < g.right - self.GRID_ALIGN_TOL:
                    c1 += 1

                # Прежний bbox - это текст внутри ячейки: по нему и считается
                # выравнивание, когда сам блок станет прямоугольником колонки.
                lines = [{"bbox": (g.left, g.top, g.right, g.bottom)}]
                geometry = BlockGeometry(
                    left=bounds[c0], top=row_top,
                    right=bounds[c1 + 1], bottom=row_bottom,
                )

                block.parsed_type = BlockParsedType.TABLE_CELL
                block.parsed_data.geometry = geometry

                cell = TableCell(
                    row=(r, r), col=(c0, c1), geometry=geometry,
                    is_empty=not (block.parsed_data.data.text or "").strip(),
                )
                items.append((cell, block, lines))

        if not items:
            return

        items.sort(key=lambda it: (it[0].row[0], it[0].col[0]))
        cells = [it[0] for it in items]

        top = cells[0].geometry.top
        bottom = max(cell.geometry.bottom for cell in cells)
        bbox = (bounds[0], top, bounds[-1], bottom)

        header_rows = self._detect_header_rows(page, bbox, items)
        for cell, _, _ in items:
            cell.is_header = cell.row[0] < header_rows

        sizes = [
            block.parsed_data.data.typography.font_size
            for _, block, _ in items
            if block.parsed_data.data.typography
            and block.parsed_data.data.typography.font_size
        ]
        size_ref = sorted(sizes)[len(sizes) // 2] if sizes else 0
        for cell, block, lines in items:
            self._fill_cell_features(cell, block, lines, page_params, size_ref)

        page_blocks.append(DocumentBlock(
            id=None,
            parsed_type=BlockParsedType.TABLE,
            parsed_data=ParsedBlockData(
                data=TableBlockData(
                    cells=cells,
                    row_count=len(confirmed),
                    col_count=len(col_x),
                    header_rows=header_rows,
                    has_grid=False,
                    detected_by="grid",
                ),
                geometry=BlockGeometry(
                    left=int(bbox[0]), top=int(bbox[1]),
                    right=int(bbox[2]), bottom=int(bbox[3]),
                ),
                page_parameters=page_params,
            ),
            normalized_data=NormalizeTextBlockData(),
        ))


def _get_hex(colorInt: int) -> str:
    r = (colorInt >> 16) & 255
    g = (colorInt >> 8) & 255
    b = colorInt & 255
    return(f"#{r:02x}{g:02x}{b:02x}")

def _point_in_bbox(x: float, y: float, bbox: List[float]) -> bool:
    """Проверяет, попадает ли точка (x, y) внутрь bbox."""
    return bbox[0] <= x <= bbox[2] and bbox[1] <= y <= bbox[3]


def _clean_text(text) -> str:
    """Не разрывные пробелы -> обычные.

    Word вставляет NBSP в библиографии, «ГОСТ Р 7.0.97», числах и после
    сокращений, а PDF-движки отдают их как U+00A0. Для побайтового CharCNN
    это другие байты (C2 A0 против 20), поэтому текстовые признаки одного и
    того же слова начинают зависеть от способа набора.
    """
    if not text:
        return ''
    return str(text).replace('\xa0', ' ').replace('\u202f', ' ').strip()


