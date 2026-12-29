"""Self-contained HTML and small dependency-free Office Open XML exports."""
import csv
from html import escape
import math
import re
from xml.etree import ElementTree as ET
import zipfile

SPREADSHEET_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
OFFICE_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
INVALID_XML = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F\uD800-\uDFFF\uFFFE\uFFFF]")


def spreadsheet_text(value):
    """A cell a person typed, stored so a spreadsheet opens it as text.

    Excel and LibreOffice treat a cell whose first visible character is = + - or @ as a
    formula, including when spaces, tabs or line breaks come first. A leading apostrophe
    keeps the characters and shows them as text.
    """
    if isinstance(value, str) and value.lstrip(" \t\r\n").startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def value_text(value):
    if value is None:
        return "—"
    if isinstance(value,float):
        return f"{value:.6g}" if math.isfinite(value) else "—"
    return spreadsheet_text(INVALID_XML.sub("", str(value)))


def write_evaluation_csv(path, tables):
    from .evaluation_orientation import AGAIN, WAITING
    columns = ("불량 사진 집계", "집계 사진", "불량 사진")
    summary = next((table for table in tables if table.name == "모델 평가 집계"), None)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        facts = dict(tables[0].rows) if summary is None or tables[0].name == "보고서 정보" else {}
        retained = ("모델 번호", "모델 삭제 시각", "사용 제한") if "모델 삭제 시각" in facts else ()
        if summary is None:
            kinds = [key for key in ("평가 사진", "정답과 같게 분류한 사진", "다르게 분류", "재검 예상", "재검") if key in facts]
            if "놓친 불량" not in facts and kinds[1:]:  # Sorting: without a good label nothing passes, so no defect is missed.
                columns = tuple(kinds)
            else:
                if "불량을 양품으로 오분류" in facts:
                    columns += ("불량을 양품으로 오분류",)
                columns += ("놓친 불량", *retained)
            if "자동 합격 기준" in facts:
                # The published name of the column. Where the pass is held it gives the reason of the hold.
                columns += ("자동 합격 기준", "자동 합격 예외 사유")
                facts["자동 합격 예외 사유"] = facts.get("자동 합격 보류 사유") or facts.get("자동 합격 예외 사유")
            for key in ("검사 구분", "검사 영역", "판정 집계 범위", "재평가 · 놓친 불량", AGAIN, WAITING):
                if key in facts:
                    columns += (key,)
            writer.writerow(columns)
            writer.writerow([spreadsheet_text(facts.get(column)) for column in columns])
        else:
            writer.writerow((*summary.columns, *retained))
            record = [spreadsheet_text(facts[key]) for key in retained]
            writer.writerows([spreadsheet_text(value) for value in row] + record for row in summary.rows)


def printed_tables(tables):
    """Keep scores and dispositions together on A4. Both halves retain the photo number."""
    from .report_tables import CRITERION_REASON, Table

    audit = {"검토자", "검토 시각", "이전 검사 ID", "변경 차수"}
    if not getattr(getattr(tables, "cover", None), "sorting", False):
        audit.update(("자동 합격 기준", CRITERION_REASON))
    for table in tables:
        if table.name != "사진별 판정" or not audit.issubset(table.columns):
            yield table
            continue
        history = "사진 번호별 검토 이력" + ("과 자동 합격 근거" if "자동 합격 기준" in audit else "")
        for title, is_audit in (("사진별 판정", False), (history, True)):
            indices = [i for i, key in enumerate(table.columns) if key == "번호" or (key in audit) == is_audit]
            yield Table(title, tuple(table.columns[i] for i in indices),
                        [[row[i] for i in indices] for row in table.rows],
                        {} if is_audit else table.thumbnails)


def write_html(path, title, tables):
    """A print-ready A4 document: a signed first page (when the tables carry one) and the detailed tables."""
    from . import report_cover
    cover = getattr(tables, "cover", None)
    from .display_names import TRIAL_NOTICE
    mark = TRIAL_NOTICE if cover and cover.trial else ""
    footer = f"{cover.document} · {mark}" if mark else cover.document if cover else ""
    style = report_cover.STYLE + (report_cover.footer_rule(footer) if cover else "")
    with path.open("w",encoding="utf-8") as stream:
        stream.write('<!doctype html><html lang="ko"><head><meta charset="utf-8">')
        stream.write('<meta name="viewport" content="width=device-width, initial-scale=1">')
        stream.write(f"<title>{escape(title)}</title><style>{style}</style></head><body>")
        if cover:
            stream.write(report_cover.html(cover))
            stream.write('<main class="detail" aria-labelledby="detail-title">')
            stream.write(f'<h2 class="detail-title" id="detail-title">상세 기록 · {escape(title)}</h2>')
        else:
            stream.write(f"<main><h1>{escape(title)}</h1>")
        empty_history = []
        for table in printed_tables(tables):
            if not table.rows and table.name in ("판정 변경 이력", "영역 검토", "영역 변경 이력"):
                empty_history.append(table.name)
                continue
            stream.write(f"<h2>{escape(table.name)}</h2><table><thead><tr>")
            if mark:
                stream.write(f'<th colspan="{len(table.columns)}">{escape(mark)}</th></tr><tr>')
            stream.write("".join(f"<th scope=\"col\">{escape(c)}</th>" for c in table.columns))
            stream.write("</tr></thead><tbody>")
            if not table.rows:
                stream.write(f'<tr><td colspan="{len(table.columns)}">해당 기록이 없습니다.</td></tr>')
            for row_index,row in enumerate(table.rows):
                stream.write("<tr>")
                for col_index,value in enumerate(row):
                    cell = '<td style="white-space:nowrap">' if isinstance(value, float) else '<td>'
                    # Test and operating anomaly cutoffs may be less than one displayed digit apart.
                    exact = table.columns[col_index] == "이상 점수" and isinstance(value, float) and math.isfinite(value)
                    stream.write(cell + escape(str(value) if exact else value_text(value)))
                    if col_index == 0 and (picture := table.thumbnails.get(row_index)):
                        stream.write(f'<img alt="판정 근거 사진" src="data:image/jpeg;base64,{picture}">')
                    stream.write("</td>")
                stream.write("</tr>")
            stream.write("</tbody></table>")
        if empty_history:
            names = " · ".join(map(escape, empty_history))
            stream.write(f'<p style="break-before:avoid">{names} — 해당 기록이 없습니다.</p>')
        stream.write("</main></body></html>")


def document(tag, ns, **attributes):
    return ET.Element(tag, {"xmlns":ns, **attributes})


def put_xml(bundle, name, root):
    bundle.writestr(name, ET.tostring(root, encoding="utf-8", xml_declaration=True))


def write_xlsx(path, tables):
    from . import report_workbook as layout
    from .display_names import TRIAL_NOTICE

    types = document("Types",CONTENT_NS)
    ET.SubElement(types,"Default",Extension="rels",ContentType="application/vnd.openxmlformats-package.relationships+xml")
    ET.SubElement(types,"Default",Extension="xml",ContentType="application/xml")
    ET.SubElement(types,"Override",PartName="/xl/workbook.xml",
                  ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml")
    package = document("Relationships",PACKAGE_REL_NS)
    ET.SubElement(package,"Relationship",Id="rId1",Type=OFFICE_REL_NS+"/officeDocument",Target="xl/workbook.xml")
    relationships = document("Relationships",PACKAGE_REL_NS)
    workbook = document("workbook",SPREADSHEET_NS, **{"xmlns:r":OFFICE_REL_NS})
    sheets = ET.SubElement(workbook,"sheets")
    names = ET.SubElement(workbook, "definedNames")
    ET.SubElement(relationships, "Relationship", Id="styles", Type=OFFICE_REL_NS+"/styles", Target="styles.xml")
    ET.SubElement(types, "Override", PartName="/xl/styles.xml",
                  ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml")
    cover = getattr(tables, "cover", None)
    if cover:
        from .report_tables import Table
        tables = [Table("요약", ("항목", "내용"), cover.rows()), *tables]
    with zipfile.ZipFile(path,"w",compression=zipfile.ZIP_DEFLATED) as bundle:
        put_xml(bundle, "xl/styles.xml", layout.styles(SPREADSHEET_NS))
        for n,table in enumerate(tables,1):
            if cover and cover.trial and len(table.columns) > 2:
                # Preserve the status when a photo row is copied out of the workbook.
                table = Table(table.name, (*table.columns, "검사 구분"),
                              [(*row, TRIAL_NOTICE) for row in table.rows])
            repeat = ET.SubElement(names, "definedName", name="_xlnm.Print_Titles", localSheetId=str(n-1))
            repeat.text = "'" + table.name.replace("'", "''") + "'!$1:$1"
            location = f"worksheets/sheet{n}.xml"
            ET.SubElement(sheets,"sheet",name=table.name,sheetId=str(n),**{"r:id":f"rId{n}"})
            ET.SubElement(relationships,"Relationship",Id=f"rId{n}",Type=OFFICE_REL_NS+"/worksheet",Target=location)
            ET.SubElement(types,"Override",PartName=f"/xl/{location}",
                          ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
            sheet = document("worksheet",SPREADSHEET_NS)
            ET.SubElement(ET.SubElement(sheet, "sheetPr"), "pageSetUpPr", fitToPage="1")
            views = ET.SubElement(sheet,"sheetViews")
            view = ET.SubElement(views,"sheetView",workbookViewId="0",showGridLines="0")
            ET.SubElement(view,"pane",ySplit="1",topLeftCell="A2",activePane="bottomLeft",state="frozen")
            columns = ET.SubElement(sheet,"cols")
            sizes = layout.widths(table)
            for i, width in enumerate(sizes, 1):
                ET.SubElement(columns, "col", min=str(i), max=str(i), width=str(width), customWidth="1")
            data = ET.SubElement(sheet, "sheetData")
            for index, row in enumerate((table.columns, *table.rows)):
                height = 26 if index == 0 else layout.row_height(row, sizes)
                row_node = ET.SubElement(data, "row", ht=str(height), customHeight="1")
                for i, value in enumerate(row):
                    style = "3" if index % 2 else "4"
                    if index == 0:
                        style = "1"
                    elif i == 0 and table.columns == ("항목", "내용"):
                        style = "2"
                    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
                        numeric = ("7" if index % 2 else "8") if layout.long_number(value) else "5" if index % 2 else "6"
                        ET.SubElement(ET.SubElement(row_node, "c", s=numeric), "v").text = str(value)
                    else:
                        cell = ET.SubElement(row_node, "c", t="inlineStr", s=style)
                        inline = ET.SubElement(cell, "is")
                        ET.SubElement(inline, "t", {"xml:space":"preserve"}).text = value_text(value)[:32767]
            layout.page_settings(sheet, table, sizes, cover.document if cover else "", trial=bool(cover and cover.trial))
            put_xml(bundle,f"xl/{location}",sheet)
        put_xml(bundle,"[Content_Types].xml",types)
        put_xml(bundle,"_rels/.rels",package)
        put_xml(bundle,"xl/workbook.xml",workbook)
        put_xml(bundle,"xl/_rels/workbook.xml.rels",relationships)
