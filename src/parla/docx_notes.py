"""Meeting notes as a Word document (.docx) with the Parlà logo, and as a PDF.

The .docx is built with the standard library only (a .docx is a zip of XML files),
so nothing new has to be installed. It opens in LibreOffice, Word and Google Docs,
and can be corrected there. The PDF is made from it by LibreOffice when it is
installed; without LibreOffice there is simply no PDF.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

from .i18n import base_lang, notes_t

log = logging.getLogger("parla")

DATA = Path(__file__).parent / "data"
LOGO = DATA / "parla-128.png"

INK = "1F2328"
MUTED = "6B7280"
ACCENT = "0E7C86"            # Parlà teal: titles and "Io"
COLOURS = {"me": "0E7C86", "others": "B45309", None: INK}
FONT = "Liberation Sans"     # metric-compatible with Arial, present on every Debian desktop

DOC_LABELS = {
    "participants": {"it": "Partecipanti", "fr": "Participants", "en": "Participants"},
    "made_with": {"it": "Note create con Parlà · trascrizione automatica, può contenere errori",
                  "fr": "Notes créées avec Parlà · transcription automatique, peut contenir des erreurs",
                  "en": "Notes made with Parlà · automatic transcript, may contain mistakes"},
    "page": {"it": "Pagina", "fr": "Page", "en": "Page"},
}


def _l(key: str, code: str) -> str:
    return DOC_LABELS[key].get(code) or DOC_LABELS[key]["en"]


# ------------------------------------------------------------------ XML ---

def _run(text: str, *, bold: bool = False, colour: str = INK, size: int = 22, italic: bool = False) -> str:
    props = [f'<w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:cs="{FONT}"/>']
    if bold:
        props.append("<w:b/>")
    if italic:
        props.append("<w:i/>")
    props.append(f'<w:color w:val="{colour}"/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/>')
    return (f'<w:r><w:rPr>{"".join(props)}</w:rPr>'
            f'<w:t xml:space="preserve">{escape(text)}</w:t></w:r>')


def _para(runs: str, *, before: int = 0, after: int = 120, style: str = "", keep_next: bool = False,
          indent: int = 0, border_bottom: bool = False, shade: str = "") -> str:
    p = []
    if style:
        p.append(f'<w:pStyle w:val="{style}"/>')
    if keep_next:
        p.append("<w:keepNext/>")
    if border_bottom:
        p.append(f'<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="4" w:color="{ACCENT}"/></w:pBdr>')
    if shade:
        p.append(f'<w:shd w:val="clear" w:color="auto" w:fill="{shade}"/>')
    p.append(f'<w:spacing w:before="{before}" w:after="{after}" w:line="276" w:lineRule="auto"/>')
    if indent:
        p.append(f'<w:tabs><w:tab w:val="left" w:pos="{indent}"/></w:tabs>')
        p.append(f'<w:ind w:left="{indent}" w:hanging="{indent}"/>')
    return f'<w:p><w:pPr>{"".join(p)}</w:pPr>{runs}</w:p>'


def _heading(text: str) -> str:
    return _para(_run(text, bold=True, colour=ACCENT, size=28), before=280, after=120,
                 style="Heading1", keep_next=True, border_bottom=True)


def _logo_run(rel_id: str, cm: float = 1.6) -> str:
    emu = int(cm * 360000)
    return f'''<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">
<wp:extent cx="{emu}" cy="{emu}"/><wp:docPr id="1" name="Parla logo"/>
<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">
<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">
<pic:nvPicPr><pic:cNvPr id="1" name="logo.png"/><pic:cNvPicPr/></pic:nvPicPr>
<pic:blipFill><a:blip r:embed="{rel_id}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>
<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{emu}" cy="{emu}"/></a:xfrm>
<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>
</wp:inline></w:drawing></w:r>'''


def _header_table(title: str, info: str, has_logo: bool) -> str:
    """Logo on the left, title and date on the right, no visible borders."""
    logo = _para(_logo_run("rIdLogo") if has_logo else "", after=0)
    text = (_para(_run(title, bold=True, colour=INK, size=36), after=60)
            + _para(_run(info, colour=MUTED, size=20), after=0))
    none = '<w:tblBorders>' + "".join(
        f'<w:{s} w:val="nil"/>' for s in ("top", "left", "bottom", "right", "insideH", "insideV")
    ) + '</w:tblBorders>'
    return (f'<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/>{none}'
            '<w:tblLayout w:type="fixed"/></w:tblPr>'
            '<w:tblGrid><w:gridCol w:w="1300"/><w:gridCol w:w="8338"/></w:tblGrid><w:tr>'
            f'<w:tc><w:tcPr><w:tcW w:w="1300" w:type="dxa"/><w:vAlign w:val="center"/></w:tcPr>{logo}</w:tc>'
            f'<w:tc><w:tcPr><w:tcW w:w="8338" w:type="dxa"/><w:vAlign w:val="center"/></w:tcPr>{text}</w:tc>'
            '</w:tr></w:tbl>')


def _bullets(items: list[str], mark: str, none: str) -> str:
    if not items:
        return _para(_run(none, italic=True, colour=MUTED), after=80)
    return "".join(_para(_run(f"{mark}\t", colour=ACCENT, bold=True) + _run(it), after=80, indent=360)
                   for it in items)


# ------------------------------------------------------------- document ---

def build_docx(path: Path, title: str, started: datetime, duration_s: float, lang: str,
               segments, summary, speaker_name, merge_turns) -> Path:
    """Write the notes as ``path`` (.docx). ``segments``/``summary`` come from meeting.py."""
    code = base_lang(lang) if base_lang(lang) in ("it", "fr", "en") else "it"
    ended = started + timedelta(seconds=duration_s)
    dur = int(duration_s)
    info = (f"{started:%d/%m/%Y}  ·  {started:%H:%M} → {ended:%H:%M}  ·  "
            f"{notes_t('duration', code)} {dur // 3600:d}:{dur % 3600 // 60:02d}:{dur % 60:02d}")
    who = [w for w in ("me", "others") if any(s.speaker == w for s in segments)]
    if who:
        info += "  ·  " + _l("participants", code) + ": " + ", ".join(speaker_name(w, code) for w in who)
    has_logo = LOGO.exists()
    body = [_header_table(title, info, has_logo), _para("", after=120)]

    if summary is not None:
        none = notes_t("none", code)
        body.append(_heading(notes_t("summary", code)))
        if summary.generated_by == "extractive":
            body.append(_para(_run(notes_t("auto_summary_note", code).strip("_"), italic=True,
                                   colour=MUTED, size=18), after=100))
        body.append(_bullets(summary.summary, "•", none))
        body.append(_heading(notes_t("decisions", code)))
        body.append(_bullets(summary.decisions, "✓", none))
        body.append(_heading(notes_t("actions", code)))
        body.append(_bullets(summary.actions, "☐", none))

    body.append(_heading(notes_t("transcript", code)))
    for s in merge_turns(segments):
        when = started + timedelta(seconds=s.start)
        runs = _run(f"{when:%H:%M:%S}  ", colour=MUTED, size=18)
        if s.speaker:
            runs += _run(speaker_name(s.speaker, code) + "   ", bold=True, colour=COLOURS.get(s.speaker, INK))
        runs += _run(s.text)
        body.append(_para(runs, after=160))

    footer = (f'<w:ftr {NS}>' + _para(
        _run(_l("made_with", code) + "   ·   " + _l("page", code) + " ", colour=MUTED, size=16)
        + '<w:r><w:rPr><w:color w:val="6B7280"/><w:sz w:val="16"/></w:rPr><w:fldChar w:fldCharType="begin"/></w:r>'
        '<w:r><w:rPr><w:color w:val="6B7280"/><w:sz w:val="16"/></w:rPr><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
        '<w:r><w:rPr><w:color w:val="6B7280"/><w:sz w:val="16"/></w:rPr><w:fldChar w:fldCharType="end"/></w:r>',
        after=0) + '</w:ftr>')

    document = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {NS}><w:body>'
                + "".join(body)
                + '<w:sectPr><w:footerReference w:type="default" r:id="rIdFooter"/>'
                '<w:pgSz w:w="11906" w:h="16838"/>'
                '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="567" w:footer="567" w:gutter="0"/>'
                '</w:sectPr></w:body></w:document>')

    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            '<Relationship Id="rIdFooter" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>'
            + ('<Relationship Id="rIdLogo" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/logo.png"/>'
               if has_logo else "")
            + '</Relationships>')
    path = Path(path)
    tmp = path.with_suffix(".docx.part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES)
        z.writestr("_rels/.rels", ROOT_RELS)
        z.writestr("docProps/core.xml", _core(title, started))
        z.writestr("word/document.xml", document)
        z.writestr("word/styles.xml", STYLES)
        z.writestr("word/footer1.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + footer)
        z.writestr("word/_rels/document.xml.rels", rels)
        if has_logo:
            z.write(LOGO, "word/media/logo.png")
    tmp.replace(path)
    return path


def to_pdf(docx: Path, timeout: int = 120) -> Path | None:
    """PDF next to the .docx, made by LibreOffice (None if it is not installed or fails)."""
    office = shutil.which("soffice") or shutil.which("libreoffice")
    if not office:
        return None
    docx = Path(docx)
    with tempfile.TemporaryDirectory(prefix="parla-lo-") as profile:
        # a profile of its own: works even while LibreOffice is open on the desktop
        cmd = [office, f"-env:UserInstallation=file://{profile}", "--headless", "--norestore",
               "--convert-to", "pdf", "--outdir", str(docx.parent), str(docx)]
        try:
            subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
        except (OSError, subprocess.SubprocessError) as exc:
            log.warning("PDF not created: %s", exc)
            return None
    pdf = docx.with_suffix(".pdf")
    return pdf if pdf.exists() else None


def _core(title: str, started: datetime) -> str:
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f'<dc:title>{escape(title)}</dc:title><dc:creator>Parlà</dc:creator>'
            f'<dcterms:created xsi:type="dcterms:W3CDTF">{started:%Y-%m-%dT%H:%M:%S}Z</dcterms:created>'
            '</cp:coreProperties>')


NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"')

CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Default Extension="png" ContentType="image/png"/>'
    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
    '<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>'
    '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
    '</Types>')

ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
    '</Relationships>')

STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    '<w:docDefaults><w:rPrDefault><w:rPr>'
    f'<w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:cs="{FONT}"/><w:sz w:val="22"/><w:szCs w:val="22"/>'
    '<w:lang w:val="it-IT"/></w:rPr></w:rPrDefault>'
    '<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault>'
    '</w:docDefaults>'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
    '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>'
    '<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:outlineLvl w:val="0"/></w:pPr>'
    '<w:rPr><w:b/><w:sz w:val="28"/></w:rPr></w:style>'
    '</w:styles>')
