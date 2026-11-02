#!/usr/bin/env python
# docx2md.py — convert a Word docx to GFM markdown, preserving document order
# (paragraphs and tables interleaved). Embedded images/OLE objects are extracted
# to an attachments folder; images become Obsidian wiki-embeds ![[NAME]] at their
# original position; non-image OLE objects become [嵌入对象] placeholders.
#
# Usage: python docx2md.py <input.docx> <output.md> <prefix> <attachments_dir>
#   <prefix>          media filename prefix, e.g. BR1649FD  ->  BR1649FD-1.png
#   <attachments_dir> output folder for extracted media (created if missing)
# Requires: python-docx  (pip install python-docx)

import sys, os
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.oxml.ns import qn

R_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
A_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'
V_NS = 'urn:schemas-microsoft-com:vml'
IMG_EXTS = {'.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tiff', '.tif', '.webp', '.emf', '.wmf', '.svg'}


class MediaExtractor:
    """Extracts docx media parts once per rId (dedupe), naming them <prefix>-<n><ext>."""

    def __init__(self, docpart, prefix, outdir):
        self.docpart = docpart
        self.prefix = prefix
        self.outdir = outdir
        self.saved = {}   # rId -> filename
        self.counter = 0
        os.makedirs(outdir, exist_ok=True)

    def save(self, rid):
        if rid in self.saved:
            return self.saved[rid]
        if rid not in self.docpart.related_parts:
            return None
        part = self.docpart.related_parts[rid]
        ext = os.path.splitext(str(part.partname))[1].lower() or '.png'
        if ext not in IMG_EXTS:
            return None  # OLE objects etc. are not extractable images
        self.counter += 1
        name = f'{self.prefix}-{self.counter}{ext}'
        with open(os.path.join(self.outdir, name), 'wb') as f:
            f.write(part.blob)
        self.saved[rid] = name
        return name

    def links_in(self, elm):
        """Extract all images under this element, in order; return embed names."""
        names = []
        for blip in elm.findall(f'.//{{{A_NS}}}blip'):
            rid = blip.get(f'{{{R_NS}}}embed') or blip.get(f'{{{R_NS}}}link')
            if rid:
                n = self.save(rid)
                if n:
                    names.append(n)
        for img in elm.findall(f'.//{{{V_NS}}}imagedata'):
            rid = img.get(f'{{{R_NS}}}id')
            if rid:
                n = self.save(rid)
                if n:
                    names.append(n)
        return names


def heading_level(style_name):
    if not style_name:
        return 0
    if style_name == 'Title':
        return 1
    if style_name.startswith('Heading'):
        try:
            return min(int(style_name.split()[-1]), 6)
        except ValueError:
            return 0
    return 0


def para_md(p, media):
    style = p.style.name if p.style else ''
    text = p.text.strip()
    lines = []
    if text:
        lvl = heading_level(style)
        if lvl:
            lines.append('#' * lvl + ' ' + text)
        elif 'List' in style:
            lines.append('- ' + text)
        else:
            lines.append(text)
    embeds = media.links_in(p._element)
    for n in embeds:
        lines.append(f'![[{n}]]')
    if not embeds and (p._element.findall('.//' + qn('w:object')) or p._element.findall('.//' + qn('w:pict'))):
        # OLE object / VML pict without an extractable image
        lines.append('[嵌入对象]')
    return lines


def cell_md_safe(cell, media):
    """Cell content for a pipe table: wiki-embeds contain no '|', safe as-is."""
    parts = []
    for p in cell.paragraphs:
        t = p.text.strip()
        if t:
            parts.append(t)
        for n in media.links_in(p._element):
            parts.append(f'![[{n}]]')
        if p._element.findall('.//' + qn('w:object')):
            parts.append('[嵌入对象]')
    return ' '.join(parts).replace('|', '\\|') or ' '


def table_md(tbl, media, idx):
    # GFM: a table must be preceded by a blank line, or it renders as plain text
    lines = ['', f'<!-- table {idx} -->', '']
    for i, r in enumerate(tbl.rows):
        cells = [cell_md_safe(c, media) for c in r.cells]
        lines.append('| ' + ' | '.join(cells) + ' |')
        if i == 0:
            # and needs a |---| separator after the header row
            lines.append('|' + '---|' * len(cells))
    return lines


def iter_block_items(doc):
    body = doc.element.body
    for child in body.iterchildren():
        if child.tag == qn('w:p'):
            yield Paragraph(child, doc)
        elif child.tag == qn('w:tbl'):
            yield Table(child, doc)


def main():
    if len(sys.argv) not in (3, 5):
        print('usage: docx2md.py <input.docx> <output.md> [prefix attachments_dir]', file=sys.stderr)
        sys.exit(2)
    src, dst = sys.argv[1], sys.argv[2]
    doc = Document(src)
    if len(sys.argv) == 5:
        media = MediaExtractor(doc.part, sys.argv[3], sys.argv[4])
    else:
        # no media args: legacy placeholder mode
        media = None
    out, tno = [], 0
    for blk in iter_block_items(doc):
        if isinstance(blk, Paragraph):
            if media:
                out.extend(para_md(blk, media))
            else:
                out.extend(para_md_plain(blk))
        else:
            tno += 1
            out.extend(table_md(blk, media, tno) if media else table_md_plain(blk, tno))
    with open(dst, 'w', encoding='utf-8') as f:
        f.write('\n'.join(out) + '\n')
    n_img = media.counter if media else 0
    print(f'{dst}: {tno} tables, {len(out)} blocks, {n_img} images extracted')


def para_md_plain(p):
    """Legacy mode: [图片]/[嵌入对象] placeholders, no extraction."""
    text = p.text.strip()
    style = p.style.name if p.style else ''
    lines = []
    if text:
        lvl = heading_level(style)
        lines.append(('#' * lvl + ' ' + text) if lvl else (('- ' + text) if 'List' in style else text))
    if p._element.findall('.//' + qn('w:drawing')) or p._element.findall('.//' + qn('w:pict')):
        lines.append('[图片]')
    if p._element.findall('.//' + qn('w:object')):
        lines.append('[嵌入对象]')
    return lines


def table_md_plain(tbl, idx):
    lines = ['', f'<!-- table {idx} -->', '']
    for i, r in enumerate(tbl.rows):
        cells = []
        for c in r.cells:
            parts = [p.text.strip() for p in c.paragraphs if p.text.strip()]
            if c._element.findall('.//' + qn('w:drawing')) or c._element.findall('.//' + qn('w:pict')):
                parts.append('[图片]')
            if c._element.findall('.//' + qn('w:object')):
                parts.append('[嵌入对象]')
            cells.append(' '.join(parts).replace('|', '\\|') or ' ')
        lines.append('| ' + ' | '.join(cells) + ' |')
        if i == 0:
            lines.append('|' + '---|' * len(cells))
    return lines


if __name__ == '__main__':
    main()
