"""Self-contained HTML and small dependency-free Office Open XML exports."""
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


def value_text(value):
    if value is None:
        return "—"
    if isinstance(value,float):
        return f"{value:.6g}" if math.isfinite(value) else "—"
    return INVALID_XML.sub("",str(value))


def write_html(path, title, tables):
    style = """
    body{margin:2rem auto;max-width:1150px;padding:0 1rem;font:14px system-ui,sans-serif;color:#182535}
    h1{font-size:1.8rem}h2{margin-top:1.6rem}table{border-collapse:collapse;width:100%;margin:.6rem 0}
    td,th{padding:.42rem;text-align:left;border:1px solid #aeb8c2;vertical-align:top;overflow-wrap:anywhere}
    th{background:#edf1f6}td img{width:auto;max-width:110px;max-height:82px;display:block;margin-top:.3rem}
    @media print{body{margin:0;padding:0;font-size:9pt}h2{break-after:avoid}thead{display:table-header-group}
    tr{break-inside:avoid}table{margin-bottom:.8rem}td,th{padding:.2rem}td img{max-height:64px}}
    """
    with path.open("w",encoding="utf-8") as stream:
        stream.write('<!doctype html><html lang="ko"><head><meta charset="utf-8">')
        stream.write(f"<title>{escape(title)}</title><style>{style}</style></head><body><h1>{escape(title)}</h1>")
        for table in tables:
            stream.write(f"<h2>{escape(table.name)}</h2><table><thead><tr>")
            stream.write("".join(f"<th scope=\"col\">{escape(c)}</th>" for c in table.columns))
            stream.write("</tr></thead><tbody>")
            for row_index,row in enumerate(table.rows):
                stream.write("<tr>")
                for col_index,value in enumerate(row):
                    stream.write(f"<td>{escape(value_text(value))}")
                    if col_index == 0 and (picture := table.thumbnails.get(row_index)):
                        stream.write(f'<img alt="미검 사진" src="data:image/jpeg;base64,{picture}">')
                    stream.write("</td>")
                stream.write("</tr>")
            stream.write("</tbody></table>")
        stream.write("</body></html>")


def document(tag, ns, **attributes):
    return ET.Element(tag, {"xmlns":ns, **attributes})


def put_xml(bundle, name, root):
    bundle.writestr(name, ET.tostring(root, encoding="utf-8", xml_declaration=True))


def write_xlsx(path, tables):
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
    with zipfile.ZipFile(path,"w",compression=zipfile.ZIP_DEFLATED) as bundle:
        for n,table in enumerate(tables,1):
            location = f"worksheets/sheet{n}.xml"
            ET.SubElement(sheets,"sheet",name=table.name,sheetId=str(n),**{"r:id":f"rId{n}"})
            ET.SubElement(relationships,"Relationship",Id=f"rId{n}",Type=OFFICE_REL_NS+"/worksheet",Target=location)
            ET.SubElement(types,"Override",PartName=f"/xl/{location}",
                          ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
            sheet = document("worksheet",SPREADSHEET_NS)
            views = ET.SubElement(sheet,"sheetViews")
            view = ET.SubElement(views,"sheetView",workbookViewId="0")
            ET.SubElement(view,"pane",ySplit="1",topLeftCell="A2",activePane="bottomLeft",state="frozen")
            columns = ET.SubElement(sheet,"cols")
            for i,heading in enumerate(table.columns,1):
                width = max(14,len(heading)*2)
                if heading in ("내용","사진","영역 식별자","이전 검사 ID"):
                    width = 44
                ET.SubElement(columns,"col",min=str(i),max=str(i),width=str(width),customWidth="1")
            data = ET.SubElement(sheet,"sheetData")
            for row in (table.columns,*table.rows):
                row_node = ET.SubElement(data,"row")
                for value in row:
                    if isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value):
                        ET.SubElement(ET.SubElement(row_node,"c"),"v").text = str(value)
                    else:
                        cell = ET.SubElement(row_node,"c",t="inlineStr")
                        inline = ET.SubElement(cell,"is")
                        ET.SubElement(inline,"t",{"xml:space":"preserve"}).text = value_text(value)[:32767]
            put_xml(bundle,f"xl/{location}",sheet)
        put_xml(bundle,"[Content_Types].xml",types)
        put_xml(bundle,"_rels/.rels",package)
        put_xml(bundle,"xl/workbook.xml",workbook)
        put_xml(bundle,"xl/_rels/workbook.xml.rels",relationships)
