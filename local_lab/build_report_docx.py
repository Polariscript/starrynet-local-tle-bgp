"""Build the Word report from the Markdown source with python-docx."""
import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

BODY_FONT = 'Calibri'
EA_FONT = '微软雅黑'
CODE_FONT = 'Consolas'
DARK = RGBColor(0x12, 0x32, 0x4D)
BLUE = RGBColor(0x1D, 0x5B, 0x8A)
GREY = RGBColor(0x5B, 0x71, 0x88)


def set_run_font(run, size=None, bold=None, italic=None, color=None,
                 latin=BODY_FONT, east=EA_FONT):
    run.font.name = latin
    run._element.rPr.rFonts.set(qn('w:eastAsia'), east)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if italic is not None:
        run.font.italic = italic
    if color is not None:
        run.font.color.rgb = color


def shade(element, fill):
    properties = element.get_or_add_tcPr() if element.tag.endswith('tc') else element.get_or_add_pPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), fill)
    properties.append(shd)


def cell_shade(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), fill)
    tc_pr.append(shd)


def add_bottom_border(paragraph, color='9DB4CC', size='6'):
    p_pr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement('w:pBdr')
    bottom = OxmlElement('w:bottom')
    bottom.set(qn('w:val'), 'single')
    bottom.set(qn('w:sz'), size)
    bottom.set(qn('w:space'), '4')
    bottom.set(qn('w:color'), color)
    borders.append(bottom)
    p_pr.append(borders)


def add_hyperlink(paragraph, url, text):
    part = paragraph.part
    relation_id = part.relate_to(
        url, 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink',
        is_external=True)
    hyperlink = OxmlElement('w:hyperlink')
    hyperlink.set(qn('r:id'), relation_id)
    run = OxmlElement('w:r')
    run_properties = OxmlElement('w:rPr')
    color = OxmlElement('w:color')
    color.set(qn('w:val'), '1F5C99')
    underline = OxmlElement('w:u')
    underline.set(qn('w:val'), 'single')
    run_properties.append(color)
    run_properties.append(underline)
    run.append(run_properties)
    text_element = OxmlElement('w:t')
    text_element.text = text
    run.append(text_element)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


INLINE = re.compile(r'(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))')


def add_inline(paragraph, text, size=10.5, base_bold=False, color=None):
    for token in INLINE.split(text):
        if not token:
            continue
        if token.startswith('**') and token.endswith('**') and len(token) > 4:
            run = paragraph.add_run(token[2:-2])
            set_run_font(run, size=size, bold=True, color=color)
        elif token.startswith('`') and token.endswith('`') and len(token) > 2:
            run = paragraph.add_run(token[1:-1])
            set_run_font(run, size=size - 0.5, latin=CODE_FONT, east=EA_FONT)
            run.font.color.rgb = RGBColor(0x9B, 0x1C, 0x31)
        elif token.startswith('[') and '](' in token and token.endswith(')'):
            match = re.match(r'\[([^\]]+)\]\(([^)]+)\)', token)
            if match:
                add_hyperlink(paragraph, match.group(2), match.group(1))
        else:
            run = paragraph.add_run(token)
            set_run_font(run, size=size, bold=base_bold, color=color)


def add_code_block(document, lines):
    table = document.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    cell = table.cell(0, 0)
    cell_shade(cell, 'F4F6F8')
    cell.paragraphs[0].text = ''
    for index, line in enumerate(lines):
        paragraph = cell.paragraphs[0] if index == 0 else cell.add_paragraph()
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
        paragraph.paragraph_format.line_spacing = 1.0
        run = paragraph.add_run(line if line else ' ')
        set_run_font(run, size=8.5, latin=CODE_FONT, east=EA_FONT)
    document.add_paragraph().paragraph_format.space_after = Pt(2)


def add_table(document, rows, widths=None):
    columns = len(rows[0])
    table = document.add_table(rows=len(rows), cols=columns)
    table.style = 'Table Grid'
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    if columns == 3:
        widths = [3.9, 4.8, 7.5]
    elif columns == 4:
        widths = [3.3, 4.4, 4.2, 4.3]
    elif columns == 5:
        widths = [1.4, 4.1, 3.5, 3.4, 3.8]
    elif columns == 2:
        widths = [7.5, 8.7]
    else:
        widths = [16.2 / columns] * columns
    for column_index, width in enumerate(widths):
        table.columns[column_index].width = Cm(width)
    for row_index, row in enumerate(rows):
        tr_pr = table.rows[row_index]._tr.get_or_add_trPr()
        cant_split = OxmlElement('w:cantSplit')
        tr_pr.append(cant_split)
        if row_index == 0:
            header = OxmlElement('w:tblHeader')
            tr_pr.append(header)
        for column_index in range(columns):
            cell = table.cell(row_index, column_index)
            cell.width = Cm(widths[column_index])
            cell.paragraphs[0].text = ''
            paragraph = cell.paragraphs[0]
            paragraph.paragraph_format.space_before = Pt(0)
            paragraph.paragraph_format.space_after = Pt(0)
            paragraph.paragraph_format.line_spacing = 1.1
            value = row[column_index] if column_index < len(row) else ''
            add_inline(paragraph, value, size=8.5, base_bold=(row_index == 0))
            if row_index == 0:
                cell_shade(cell, 'E8F1FA')
    document.add_paragraph().paragraph_format.space_after = Pt(2)


def add_picture(document, path, alt):
    if not path.exists():
        return
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run()
    width = Cm(16.2) if path.name.startswith('starrynet-ui') else Cm(16.2)
    run.add_picture(str(path), width=width)
    caption = document.add_paragraph()
    caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_inline(caption, alt, size=8.5, color=GREY)


def add_page_number(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run('第 ')
    set_run_font(run, size=9, color=GREY)
    begin = OxmlElement('w:fldChar')
    begin.set(qn('w:fldCharType'), 'begin')
    instruction = OxmlElement('w:instrText')
    instruction.set(qn('xml:space'), 'preserve')
    instruction.text = 'PAGE'
    end = OxmlElement('w:fldChar')
    end.set(qn('w:fldCharType'), 'end')
    run._r.append(begin)
    run._r.append(instruction)
    run._r.append(end)
    tail = paragraph.add_run(' 页')
    set_run_font(tail, size=9, color=GREY)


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
    normal.font.name = BODY_FONT
    normal.font.size = Pt(10.5)
    normal._element.rPr.rFonts.set(qn('w:eastAsia'), EA_FONT)
    normal.paragraph_format.line_spacing = 1.35
    normal.paragraph_format.space_after = Pt(6)

    for style_name, size, color in (('Heading 1', 16.5, DARK),
                                    ('Heading 2', 13.5, BLUE),
                                    ('Heading 3', 11.5, BLUE)):
        style = document.styles[style_name]
        style.font.name = EA_FONT
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = color
        style._element.rPr.rFonts.set(qn('w:eastAsia'), EA_FONT)
        style.paragraph_format.space_before = Pt(16 if style_name == 'Heading 1' else 12)
        style.paragraph_format.space_after = Pt(7)
        style.paragraph_format.keep_with_next = True

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    add_inline(header, 'StarryNet 系统架构、本地部署与真实 TLE 实验报告', size=8.5, color=GREY)
    add_page_number(section.footer.paragraphs[0])

    index = 0
    title_done = False
    first_heading = None
    skip_meta = False
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if skip_meta:
            if stripped.startswith('## '):
                skip_meta = False
            else:
                index += 1
                continue

        if stripped.startswith('# ') and not title_done:
            first_heading = stripped[2:]
            title_done = True
            # Cover page.
            for _ in range(4):
                document.add_paragraph()
            paragraph = document.add_paragraph()
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = paragraph.add_run(first_heading)
            set_run_font(run, size=26, bold=True, color=DARK, latin=EA_FONT)
            subtitle = document.add_paragraph()
            subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = subtitle.add_run('系统架构 · 本地部署 · 真实 TLE 驱动 · UI 展示')
            set_run_font(run, size=13, color=BLUE, latin=EA_FONT)
            document.add_paragraph()
            for text in ('2026 年 12 月 6 日', '代码基线 SpaceNetLab/StarryNet commit 91d87bd',
                         'Ubuntu 26.04 WSL2 + 原生 Docker Engine 29.10.1'):
                paragraph = document.add_paragraph()
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                add_inline(paragraph, text, size=10.5, color=GREY)
            document.add_page_break()
            index += 1
            skip_meta = True
            continue

        if stripped in ('---', '***'):
            paragraph = document.add_paragraph()
            add_bottom_border(paragraph, color='D8DEE6', size='4')
            index += 1
            continue

        if stripped.startswith('```'):
            block = []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith('```'):
                block.append(lines[index].rstrip())
                index += 1
            add_code_block(document, block)
            index += 1
            continue

        if stripped.startswith('|') and stripped.endswith('|'):
            rows = []
            while index < len(lines) and lines[index].strip().startswith('|'):
                row = lines[index].strip()
                if not re.match(r'^\|[\s:\-|]+\|$', row):
                    cells = [cell.strip() for cell in row.strip('|').split('|')]
                    rows.append(cells)
                index += 1
            if rows:
                add_table(document, rows)
            continue

        image_match = re.match(r'!\[([^\]]*)\]\(([^)]+)\)', stripped)
        if image_match:
            add_picture(document, (base / image_match.group(2)).resolve(), image_match.group(1))
            index += 1
            continue

        heading_match = re.match(r'^(#{1,3})\s+(.*)$', stripped)
        if heading_match:
            level = len(heading_match.group(1))
            text = heading_match.group(2)
            paragraph = document.add_heading(level=level)
            add_inline(paragraph, text, size={1: 16.5, 2: 13.5, 3: 11.5}[level],
                       base_bold=True, color={1: DARK, 2: BLUE, 3: BLUE}[level])
            if level == 1:
                add_bottom_border(paragraph, color='9DB4CC', size='8')
            index += 1
            continue

        numbered = re.match(r'^(\d+)\.\s+(.*)$', stripped)
        if numbered:
            paragraph = document.add_paragraph()
            paragraph.paragraph_format.left_indent = Cm(0.65)
            paragraph.paragraph_format.first_line_indent = Cm(-0.65)
            prefix = paragraph.add_run(numbered.group(1) + '. ')
            set_run_font(prefix, size=10.5, bold=True, color=DARK)
            add_inline(paragraph, numbered.group(2), size=10.5)
            index += 1
            continue

        if stripped.startswith('- '):
            paragraph = document.add_paragraph(style='List Bullet')
            add_inline(paragraph, stripped[2:], size=10.5)
            index += 1
            continue

        if stripped.startswith('> '):
            paragraph = document.add_paragraph()
            paragraph.paragraph_format.left_indent = Cm(0.6)
            add_inline(paragraph, stripped[2:], size=9.5, color=GREY)
            index += 1
            continue

        if stripped == '':
            index += 1
            continue

        paragraph = document.add_paragraph()
        add_inline(paragraph, stripped, size=10.5)
        lookahead = index + 1
        while lookahead < len(lines) and not lines[lookahead].strip():
            lookahead += 1
        if lookahead < len(lines) and lines[lookahead].strip().startswith('```'):
            paragraph.paragraph_format.keep_with_next = True
        index += 1

    document.core_properties.title = first_heading or 'StarryNet report'
    document.core_properties.author = 'StarryNet local deployment'
    document.save(output)
    print(f'DOCX {output}')


if __name__ == '__main__':
    build(sys.argv[1], sys.argv[2])
