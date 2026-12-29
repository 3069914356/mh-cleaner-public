from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from mh_cleaner.markdown_parser import decode_markdown_bytes, parse_markdown

from .knowledge_database import CATEGORY_NAMES


BODY_MARKERS = (
    "【正文】",
    "【正文与表格】",
    "【页面文字】",
    "【工作表内容】",
)

CATEGORY_KEYWORDS = {
    "五开攻略": ("五开", "多开", "五门", "队伍配置", "阵容", "组合搭配"),
    "副本任务": (
        "副本", "看戏", "奇谭", "八行书", "九色鹿", "维摩诘", "金兜洞",
        "乌鸡国", "水陆大会", "通天河", "大闹天宫", "秘境降妖",
    ),
    "日常活动": (
        "日常", "活动", "抓鬼", "师门", "封妖", "铃铛", "十八门派",
        "慈心渡鬼", "降妖伏魔", "周末活动", "帮派任务",
    ),
    "装备提升": (
        "装备", "武器", "灵饰", "宝石", "符石", "套装", "特技", "法宝",
        "钟灵石", "星辉石", "熔炼",
    ),
    "宝宝提升": (
        "宝宝", "召唤兽", "炼妖", "兽决", "内丹", "资质", "成长", "进阶",
        "宠物", "宠环",
    ),
    "修炼技能": (
        "修炼", "技能", "经脉", "乾元丹", "强身", "冥想", "门派技能",
        "辅助技能", "攻修", "法修",
    ),
    "赚钱资源": (
        "赚钱", "收益", "金币", "储备金", "变现", "搬砖", "资源", "产出",
        "成本", "利润", "现金流", "养号",
    ),
    "账号保值": (
        "保值", "藏宝阁", "估价", "升值", "贬值", "出售", "账号价值",
        "市场价值", "回本",
    ),
    "其他": (),
}

TAG_KEYWORDS = (
    "109级", "129级", "159级", "175级", "无底洞", "女儿村", "普陀山",
    "化生寺", "龙宫", "魔王寨", "神木林", "五庄观", "天宫", "地府",
    "狮驼岭", "凌波城", "大唐官府", "方寸山", "盘丝洞", "花果山",
    "抓鬼", "副本", "看戏", "灵饰", "符石", "宝宝", "修炼", "储备金",
    "藏宝阁", "养号", "五开",
)


@dataclass(frozen=True, slots=True)
class ParsedCleanedDocument:
    document_id: str
    file_name: str
    file_path: str
    original_file_path: str
    file_type: str
    category: str
    tags: str
    content_summary: str
    source_info: str
    source_modified_time: str
    content: str
    content_hash: str


def normalize_content(text: str) -> str:
    text = text.lstrip("\ufeff").replace("\x00", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


def make_summary(content: str, limit: int = 240) -> str:
    summary = re.sub(r"\s+", " ", content).strip()
    if len(summary) <= limit:
        return summary
    return summary[:limit].rstrip() + "……"


def classify_document(file_name: str, content: str) -> str:
    name = file_name.casefold()
    body = content.casefold()
    best_category = "其他"
    best_score = 0
    for category in CATEGORY_NAMES:
        if category == "其他":
            continue
        score = 0
        for keyword in CATEGORY_KEYWORDS[category]:
            folded = keyword.casefold()
            if folded in name:
                score += 5
            score += min(body.count(folded), 4)
        if score > best_score:
            best_score = score
            best_category = category
    return best_category


def build_tags(file_name: str, content: str, category: str, file_type: str) -> str:
    searchable = f"{file_name}\n{content[:30000]}".casefold()
    tags = [category]
    if file_type:
        tags.append(file_type.upper())
    for keyword in TAG_KEYWORDS:
        if keyword.casefold() in searchable:
            tags.append(keyword)
        if len(tags) >= 12:
            break
    return "、".join(dict.fromkeys(tags))


def _split_header_and_body(text: str) -> tuple[dict[str, str], str]:
    lines = normalize_content(text).split("\n")
    marker_index = None
    for index, line in enumerate(lines):
        if line.strip() in BODY_MARKERS:
            marker_index = index
            break
    if marker_index is None:
        return {}, normalize_content(text)

    metadata: dict[str, str] = {}
    for line in lines[:marker_index]:
        if line.startswith("【"):
            continue
        match = re.match(r"^([^：:]+)[：:]\s*(.*)$", line)
        if match:
            metadata[match.group(1).strip()] = match.group(2).strip()
    return metadata, normalize_content("\n".join(lines[marker_index + 1 :]))


def parse_cleaned_document(path: Path) -> ParsedCleanedDocument:
    path = Path(path).resolve()
    if path.suffix.casefold() == ".md":
        decoded, encoding = decode_markdown_bytes(path.read_bytes())
        markdown = parse_markdown(decoded)
        content = markdown.content
        stat = path.stat()
        modified_time = datetime.fromtimestamp(stat.st_mtime).astimezone().isoformat(
            timespec="seconds"
        )
        document_id = "MD-" + hashlib.sha256(
            str(path).casefold().encode("utf-8")
        ).hexdigest()[:16].upper()
        category = classify_document(path.name, content)
        tags = build_tags(path.name, content, category, "MD")
        return ParsedCleanedDocument(
            document_id=document_id,
            file_name=path.name,
            file_path=str(path),
            original_file_path=str(path),
            file_type="MD",
            category=category,
            tags=tags,
            content_summary=make_summary(content),
            source_info=f"Markdown攻略；原始编码={encoding}",
            source_modified_time=modified_time,
            content=content,
            content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        )
    raw = path.read_text(encoding="utf-8")
    metadata, content = _split_header_and_body(raw)
    original_path = metadata.get("原始文件路径", "")
    original_name = Path(original_path).name if original_path else path.name
    document_id = metadata.get("document_id") or path.stem
    file_type = metadata.get("文件类型", path.suffix.lstrip(".").upper())
    category = classify_document(original_name, content)
    tags = build_tags(original_name, content, category, file_type)
    return ParsedCleanedDocument(
        document_id=document_id,
        file_name=original_name,
        file_path=str(path),
        original_file_path=original_path,
        file_type=file_type,
        category=category,
        tags=tags,
        content_summary=make_summary(content),
        source_info=metadata.get("来源信息", ""),
        source_modified_time=metadata.get("修改时间", ""),
        content=content,
        content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
    )


def extract_body_from_cleaned_text(text: str) -> str:
    _metadata, body = _split_header_and_body(text)
    return body


def describe_source_position(content: str, position: int) -> str:
    if position < 0:
        return "文件名称、分类或标签"
    line_no = content.count("\n", 0, position) + 1
    line_start = content.rfind("\n", 0, position) + 1
    column_no = position - line_start + 1
    prefix = content[:position]
    page_matches = list(re.finditer(r"【第\s*(\d+)\s*页", prefix))
    if page_matches:
        return f"原文第{page_matches[-1].group(1)}页；正文第{line_no}行第{column_no}字"
    table_matches = list(re.finditer(r"【表格\s*(\d+)】", prefix))
    if table_matches:
        return f"原文表格{table_matches[-1].group(1)}；正文第{line_no}行第{column_no}字"
    sheet_matches = list(re.finditer(r"【工作表\s*(\d+)[^】]*】", prefix))
    if sheet_matches:
        return f"工作表{sheet_matches[-1].group(1)}；正文第{line_no}行第{column_no}字"
    return f"正文第{line_no}行第{column_no}字"


def build_snippet(content: str, query: str, radius: int = 90) -> tuple[str, int]:
    folded = content.casefold()
    tokens = [token for token in re.split(r"\s+", query.strip()) if token]
    positions = [folded.find(token.casefold()) for token in tokens]
    positions = [position for position in positions if position >= 0]
    position = min(positions) if positions else -1
    if position < 0:
        return make_summary(content, radius * 2), -1
    start = max(0, position - radius)
    end = min(len(content), position + max(len(tokens[0]), 1) + radius)
    snippet = re.sub(r"\s+", " ", content[start:end]).strip()
    if start:
        snippet = "……" + snippet
    if end < len(content):
        snippet += "……"
    return snippet, position
