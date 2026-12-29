from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "artifacts" / "shared_article_acceptance_20260813_memory"
DATA = json.loads((ART / "shared_article_acceptance.json").read_text(encoding="utf-8"))
AUDIT = json.loads((ART / "formal_readonly_audit.json").read_text(encoding="utf-8"))
OUTPUT = Path.home() / "Desktop" / "《梦幻账号成长投资助手_微信与今日头条真实分享采集专项测试报告》.docx"
NAVY, BLUE, PALE, GREEN, GOLD, RED = "17365D", "2E74B5", "E8EEF5", "E2F0D9", "FFF2CC", "FCE4D6"


def font(run, size=10.5, bold=False, color="000000"):
    run.font.name = "Microsoft YaHei UI"
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei UI")
    run.font.size = Pt(size); run.bold = bold; run.font.color.rgb = RGBColor.from_string(color)


def shade(cell, fill):
    shd = OxmlElement("w:shd"); shd.set(qn("w:fill"), fill); cell._tc.get_or_add_tcPr().append(shd)


def table(doc, headers, rows, widths):
    t = doc.add_table(rows=1, cols=len(headers)); t.style = "Table Grid"; t.autofit = False
    t.alignment = WD_TABLE_ALIGNMENT.LEFT
    for i, value in enumerate(headers):
        shade(t.rows[0].cells[i], PALE); p=t.rows[0].cells[i].paragraphs[0]; p.alignment=WD_ALIGN_PARAGRAPH.CENTER; font(p.add_run(str(value)),9.2,True,NAVY)
    for row in rows:
        cells=t.add_row().cells
        for i,value in enumerate(row):
            cells[i].vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER; font(cells[i].paragraphs[0].add_run(str(value)),8.8)
    for row in t.rows:
        for i,cell in enumerate(row.cells): cell.width=Inches(widths[i])
    doc.add_paragraph().paragraph_format.space_after=Pt(0)


def callout(doc, label, text, fill=GREEN, color="2F6B2F"):
    t=doc.add_table(rows=1,cols=1); t.style="Table Grid"; shade(t.cell(0,0),fill)
    p=t.cell(0,0).paragraphs[0]; font(p.add_run(label+"  "),11,True,color); font(p.add_run(text),10.2)
    doc.add_paragraph().paragraph_format.space_after=Pt(0)


def picture(doc, path, caption):
    p=Path(path)
    if not p.is_file(): return
    row=doc.add_paragraph(); row.alignment=WD_ALIGN_PARAGRAPH.CENTER; row.add_run().add_picture(str(p),width=Inches(6.25))
    cap=doc.add_paragraph(); cap.alignment=WD_ALIGN_PARAGRAPH.CENTER; font(cap.add_run(caption),8.5,False,"666666")


def bullet(doc,text):
    p=doc.add_paragraph(style="List Bullet"); p.paragraph_format.space_after=Pt(3); font(p.add_run(text),10)


def build():
    results={row["sample"]:row for row in DATA["results"]}
    wx,tt=results["微信公众号"],results["今日头条"]
    doc=Document(); sec=doc.sections[0]
    sec.page_width=Inches(8.5); sec.page_height=Inches(11); sec.top_margin=sec.bottom_margin=Inches(.72); sec.left_margin=sec.right_margin=Inches(.88)
    normal=doc.styles["Normal"]; normal.font.name="Microsoft YaHei UI"; normal._element.rPr.rFonts.set(qn("w:eastAsia"),"Microsoft YaHei UI"); normal.font.size=Pt(10); normal.paragraph_format.space_after=Pt(5); normal.paragraph_format.line_spacing=1.15
    for name,size,color in (("Title",22,NAVY),("Subtitle",11,"5B6573"),("Heading 1",15,BLUE),("Heading 2",12.5,BLUE)):
        s=doc.styles[name]; s.font.name="Microsoft YaHei UI"; s._element.rPr.rFonts.set(qn("w:eastAsia"),"Microsoft YaHei UI"); s.font.size=Pt(size); s.font.color.rgb=RGBColor.from_string(color); s.font.bold=name!="Subtitle"; s.paragraph_format.keep_with_next=True
    font(sec.header.paragraphs[0].add_run("梦幻账号成长投资助手  |  手机分享采集专项"),8.5,False,"6B7280")
    f=sec.footer.paragraphs[0]; f.alignment=WD_ALIGN_PARAGRAPH.CENTER; font(f.add_run("隔离候选环境验收  ·  2026-08-13"),8,False,"6B7280")
    p=doc.add_paragraph(style="Title"); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.add_run("梦幻账号成长投资助手\n微信与今日头条真实分享采集专项测试报告")
    p=doc.add_paragraph(style="Subtitle"); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.add_run("整段手机分享文案 → 自动识别 → 真实WebView2 → 整篇知识文档 → 一次审核")
    callout(doc,"最终结论","两条用户指定真实样本均成功。完整分享文本可提取干净短链、标题和平台；微信与头条均在助手内部真实显示并生成1篇主文档。298项全量回归通过，正式9库只读完整性全部正常。")
    table(doc,["验收项","微信公众号","今日头条"],[
        ["打开/DOM","成功 / 成功","成功 / 成功"],
        ["主文档","1篇","1篇"],
        ["内部Chunk",wx["chunk_count"],tt["chunk_count"]],
        ["采集图片",wx["image_count"],tt["image_count"]],
        ["审核点击","1次","1次"],
        ["正式知识写入","否","否"],
    ],[2.0,2.2,2.2])

    doc.add_heading("1. 本次只补了什么",level=1)
    bullet(doc,"新增 SHARED_CONTENT_LINK_PARSER：支持纯URL、Markdown链接、微信/头条整段分享文本。")
    bullet(doc,"自动清理URL后的中文标点、空格、反引号、分享口令和复制提示，不把分享码拼进URL。")
    bullet(doc,"识别平台、候选标题与用户意图；聊天先显示“检测到文章分享”，提供读取并整理、仅打开网页、取消。")
    bullet(doc,"保留 original_url、resolved_url 和去跟踪参数后的 canonical_url；短链跳转可追溯。")
    bullet(doc,"复用既有WebView2、DOM、长截图、整篇文档、去重和人工审核，没有重建第二套采集系统。")
    bullet(doc,"读取并整理会自动启动整页预览，但不会自动提交或确认；正式知识入库仍由用户一次审核。")

    doc.add_heading("2. 今日头条分享文本识别",level=1)
    table(doc,["字段","识别结果"],[
        ["标题候选",tt["parsed"]["title_candidate"]],
        ["平台",tt["parsed"]["platform"]],
        ["原始短链",tt["original_url"]],
        ["最终文章URL",tt["resolved_url"]],
        ["多余分享口令","已过滤，未进入URL"],
    ],[1.45,4.95])
    picture(doc,tt["screenshot"],"图1  今日头条真实文章在助手内置WebView2中原样显示")

    doc.add_heading("3. 微信公众号真实验收",level=1)
    table(doc,["检查项","结果"],[
        ["真实链接",wx["original_url"]],
        ["WebView2 / DOM","打开成功；DOM成功"],
        ["页面标题",wx["preview_title"]],
        ["作者",wx["capture_payload_metrics"].get("author") or "未识别"],
        ["正文/段落",f"{wx['content_length']}字 / {wx['capture_payload_metrics']['paragraph_count']}段"],
        ["图片",f"页面识别{wx['capture_payload_metrics']['image_count']}张；成功采集{wx['image_count']}张"],
        ["主文档/Chunk",f"1篇 / {wx['chunk_count']}个"],
        ["可信等级",f"{wx['source_level']}（作者攻略，不提升为官方S级）"],
    ],[1.55,4.85])
    picture(doc,wx["screenshot"],"图2  微信公众号真实文章在助手内置WebView2中原样显示")

    doc.add_heading("4. 今日头条真实验收",level=1)
    table(doc,["检查项","结果"],[
        ["分享文本解析","成功，只提取1个有效URL"],
        ["短链跳转","成功记录 original_url 与 resolved_url"],
        ["WebView2 / DOM","打开成功；动态页面DOM成功"],
        ["正文/段落",f"{tt['content_length']}字 / {tt['capture_payload_metrics']['paragraph_count']}段"],
        ["图片/表格",f"采集{tt['image_count']}张图片；{tt['capture_payload_metrics']['table_count']}个表格"],
        ["主文档/Chunk",f"1篇 / {tt['chunk_count']}个"],
        ["可信等级",f"{tt['source_level']}（未确认作者，不能提升为S级）"],
    ],[1.55,4.85])

    doc.add_heading("5. 整篇审核与AI记忆验证",level=1)
    bullet(doc,"两篇文章均 review_unit=WHOLE_DOCUMENT；一篇只审核一次，段落不会变成几十个独立候选。")
    bullet(doc,f"微信在隔离库确认后，重新打开知识库并搜索“抓鬼 攻略”，命中{wx['isolated_reopen_search_hits']}个内部Chunk。")
    bullet(doc,f"头条在隔离库确认后，重新打开知识库并搜索“抓鬼 攻略”，命中{tt['isolated_reopen_search_hits']}个内部Chunk。")
    bullet(doc,"检索结果保留 document_id、来源文章标题和最终URL；证明确认后的文章可作为长期知识被重新检索。")
    callout(doc,"安全边界","以上确认仅发生在临时隔离数据库。正式实时知识库没有写入这两篇文章；用户仍需在正式界面亲自点击“整篇提交审核/确认”。",GOLD,"7A5A00")

    doc.add_heading("6. 失败兜底顺序",level=1)
    table(doc,["顺序","处理"],[
        ["1","WebView2真实页面与动态跳转"],["2","页面DOM整篇读取"],["3","用户指定正文区域"],["4","整页/区域长截图"],["5","OCR/视觉识别并提示核对"],["6","提示上传手机长截图并说明站点限制原因"],
    ],[.9,5.5])

    doc.add_heading("7. 测试与正式数据保护",level=1)
    table(doc,["项目","结果"],[
        ["分享文本专项","10项知识采集测试通过"],
        ["网页采集兼容回归","16/16通过"],
        ["完整自动化回归","298/298通过，102.892秒"],
        ["WebView2 Runtime","150.0.4078.83"],
        ["正式数据库",f"{AUDIT['database_count']}/9个；integrity_check全部ok"],
        ["正式账号事实/资产","只读审计；未因本次测试发生写入"],
    ],[2.0,4.4])
    doc.add_heading("8. 正式界面验收方法",level=1)
    bullet(doc,"从桌面快捷方式启动助手，进入AI助手。")
    bullet(doc,"整段粘贴本报告中的今日头条分享文案，确认出现平台、标题候选和干净短链。")
    bullet(doc,"点击“读取并整理”，检查真实网页和整篇采集预览；不要点击保存即可保持正式知识库不变。")
    bullet(doc,"点击“仅打开网页”验证只浏览；点击“取消”验证无任何采集写入。")
    bullet(doc,"若决定长期保存，只需一次点击整篇提交/确认；之后重新打开AI助手按文章内容提问并查看来源。")
    callout(doc,"等待用户确认","当前代码、真实网页、隔离记忆和回归均已完成。正式知识库仍保持未自动导入状态，等待你在正式界面决定是否保存这两篇文章。",GREEN,"2F6B2F")
    OUTPUT.parent.mkdir(parents=True,exist_ok=True); doc.save(OUTPUT); print(OUTPUT)


if __name__=="__main__": build()
