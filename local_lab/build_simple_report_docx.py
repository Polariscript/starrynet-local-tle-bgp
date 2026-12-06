"""Build a plain Word report: black headings, black body, no cover or header."""
import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

FONT = '微软雅黑'
CODE_FONT = 'Consolas'
BLACK = RGBColor(0, 0, 0)
INLINE = re.compile(r'(`[^`]+`|\*\*[^*]+\*\*)')


def set_font(run, size=10.5, bold=None, code=False):
    run.font.name = CODE_FONT if code else FONT
    run._element.rPr.rFonts.set(qn('w:eastAsia'), FONT)
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = BLACK


def add_inline(paragraph, text, size=10.5, bold=False):
    for token in INLINE.split(text):
        if not token:
            continue
        if token.startswith('`') and token.endswith('`') and len(token) > 2:
            run = paragraph.add_run(token[1:-1])
            set_font(run, size=size - 0.5, code=True)
        elif token.startswith('**') and token.endswith('**') and len(token) > 4:
            run = paragraph.add_run(token[2:-2])
            set_font(run, size=size, bold=True)
        else:
            run = paragraph.add_run(token)
            set_font(run, size=size, bold=bold)


def set_cell_shade(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), fill)
    tc_pr.append(shd)


def remove_table_borders(table):
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement('w:tblBorders')
    for edge in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        element = OxmlElement('w:' + edge)
        element.set(qn('w:val'), 'nil')
        borders.append(element)
    tbl_pr.append(borders)


def add_code(document, lines):
    table = document.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    remove_table_borders(table)
    cell = table.cell(0, 0)
    set_cell_shade(cell, 'F5F5F5')
    cell.paragraphs[0].text = ''
    for index, line in enumerate(lines):
        paragraph = cell.paragraphs[0] if index == 0 else cell.add_paragraph()
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
        paragraph.paragraph_format.line_spacing = 1.0
        run = paragraph.add_run(line if line else ' ')
        set_font(run, size=8.5, code=True)
    document.add_paragraph().paragraph_format.space_after = Pt(0)


def add_table(document, rows):
    columns = len(rows[0])
    table = document.add_table(rows=len(rows), cols=columns)
    table.style = 'Table Grid'
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    widths = [3.2, 5.6, 6.4] if columns == 3 else [16.2 / columns] * columns
    for index, width in enumerate(widths):
        table.columns[index].width = Cm(width)
    for row_index, row in enumerate(rows):
        tr_pr = table.rows[row_index]._tr.get_or_add_trPr()
        tr_pr.append(OxmlElement('w:cantSplit'))
        if row_index == 0:
            tr_pr.append(OxmlElement('w:tblHeader'))
        for column_index in range(columns):
            cell = table.cell(row_index, column_index)
            cell.width = Cm(widths[column_index])
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_before = Pt(0)
            paragraph.paragraph_format.space_after = Pt(0)
            paragraph.paragraph_format.line_spacing = 1.1
            add_inline(paragraph, row[column_index], size=9, bold=(row_index == 0))
    document.add_paragraph().paragraph_format.space_after = Pt(0)


def add_picture(document, path, alt):
    if not path.exists():
        return
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run()
    run.add_picture(str(path), width=Cm(15.2))
    caption = document.add_paragraph()
    caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_inline(caption, alt, size=9)


def build(source, output):
    lines = Path(source).read_text(encoding='utf-8').splitlines()
    base = Path(source).parent
    document = Document()
    section = document.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.2)
    section.bottom_margin = Cm(2.2)
    section.left_margin = Cm(2.4)
    section.right_margin = Cm(2.4)

    normal = document.styles['Normal']
    normal.font.name = FONT
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = BLACK
    normal._element.rPr.rFonts.set(qn('w:eastAsia'), FONT)
    normal.paragraph_format.line_spacing = 1.35
    normal.paragraph_format.space_after = Pt(4)

    for style_name, size, before, after in (
            ('Heading 1', 14.5, 14, 5),
            ('Heading 2', 12, 10, 4),
            ('Heading 3', 11, 8, 3)):
        style = document.styles[style_name]
        style.font.name = FONT
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = BLACK
        style._element.rPr.rFonts.set(qn('w:eastAsia'), FONT)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    index = 0
    title_done = False
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        if stripped.startswith('# ') and not title_done:
            paragraph = document.add_paragraph()
            add_inline(paragraph, stripped[2:], size=19, bold=True)
            title_done = True
            index += 1
            continue

        if stripped.startswith('```'):
            block = []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith('```'):
                block.append(lines[index].rstrip())
                index += 1
            add_code(document, block)
            index += 1
            continue

        if stripped.startswith('|') and stripped.endswith('|'):
            rows = []
            while index < len(lines) and lines[index].strip().startswith('|'):
                row = lines[index].strip()
                if not re.match(r'^\|[\s:\-|]+\|$', row):
                    rows.append([cell.strip() for cell in row.strip('|').split('|')])
                index += 1
            if rows:
                add_table(document, rows)
            continue

        image = re.match(r'!\[([^\]]*)\]\(([^)]+)\)', stripped)
        if image:
            add_picture(document, (base / image.group(2)).resolve(), image.group(1))
            index += 1
            continue

        heading = re.match(r'^(#{2,3})\s+(.*)$', stripped)
        if heading:
            level = len(heading.group(1)) - 1
            paragraph = document.add_heading(level=level)
            add_inline(paragraph, heading.group(2),
                       size={1: 14.5, 2: 12, 3: 11}[level], bold=True)
            index += 1
            continue

        if stripped.startswith('- '):
            paragraph = document.add_paragraph(style='List Bullet')
            paragraph.paragraph_format.space_after = Pt(2)
            add_inline(paragraph, stripped[2:], size=10.5)
            index += 1
            continue

        numbered = re.match(r'^(\d+)\.\s+(.*)$', stripped)
        if numbered:
            paragraph = document.add_paragraph()
            paragraph.paragraph_format.left_indent = Cm(0.6)
            paragraph.paragraph_format.first_line_indent = Cm(-0.6)
            run = paragraph.add_run(numbered.group(1) + '. ')
            set_font(run, size=10.5, bold=True)
            add_inline(paragraph, numbered.group(2), size=10.5)
            index += 1
            continue

        if not stripped:
            index += 1
            continue

        paragraph = document.add_paragraph()
        add_inline(paragraph, stripped, size=10.5)
        index += 1

    document.core_properties.title = 'StarryNet 系统架构与部署报告'
    document.core_properties.author = ''
    document.save(output)
    print('DOCX', output)


if __name__ == '__main__':
    build(sys.argv[1], sys.argv[2])
