from __future__ import annotations

import re
from dataclasses import dataclass

from charset_normalizer import from_bytes


@dataclass(frozen=True, slots=True)
class MarkdownHeading:
    level: int
    title: str
    line_number: int


@dataclass(frozen=True, slots=True)
class ParsedMarkdown:
    title: str
    headings: tuple[MarkdownHeading, ...]
    content: str


_FENCE_PATTERN = re.compile(r"^\s*(```+|~~~+)\s*([^`]*)$")
_ATX_HEADING_PATTERN = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
_SETEXT_PATTERN = re.compile(r"^\s{0,3}(=+|-+)\s*$")
_LIST_PATTERN = re.compile(r"^(\s*)([-+*]|\d+[.)])\s+(.+)$")
_BLOCKQUOTE_PATTERN = re.compile(r"^(\s*>\s?)+")
_REFERENCE_LINK_PATTERN = re.compile(r"^\s*\[([^]]+)]\s*:\s*\S+.*$")


def decode_markdown_bytes(data: bytes) -> tuple[str, str]:
    if not data:
        return "", "empty"
    for bom, encoding in (
        (b"\xef\xbb\xbf", "utf-8-sig"),
        (b"\xff\xfe\x00\x00", "utf-32"),
        (b"\x00\x00\xfe\xff", "utf-32"),
        (b"\xff\xfe", "utf-16"),
        (b"\xfe\xff", "utf-16"),
    ):
        if data.startswith(bom):
            return data.decode(encoding), encoding
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("gb18030"), "gb18030"
    except UnicodeDecodeError:
        pass
    match = from_bytes(data).best()
    if match is None or match.encoding is None:
        raise UnicodeError("无法可靠识别Markdown编码")
    return str(match), match.encoding.lower()


def _normalize(text: str) -> str:
    text = text.lstrip("\ufeff").replace("\x00", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


def _strip_inline_markdown(text: str) -> str:
    text = re.sub(r"!\[([^]]*)]\([^)]*\)", lambda match: match.group(1).strip(), text)
    text = re.sub(r"\[([^]]+)]\([^)]*\)", lambda match: match.group(1).strip(), text)
    text = re.sub(r"\[([^]]+)]\[[^]]*]", lambda match: match.group(1).strip(), text)
    text = re.sub(r"<((?:https?|mailto):[^>]+)>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"(`+)(.*?)\1", lambda match: match.group(2), text)
    text = re.sub(r"(?<!\\)(\*\*|__)(.+?)\1", lambda match: match.group(2), text)
    text = re.sub(r"(?<!\\)(\*|_)([^*_]+?)\1", lambda match: match.group(2), text)
    text = re.sub(r"~~(.+?)~~", lambda match: match.group(1), text)
    return text.replace("\\[", "[").replace("\\]", "]").strip()


def _table_row_to_text(line: str) -> str:
    leading = "|" if line.lstrip().startswith("|") else ""
    trailing = "|" if line.rstrip().endswith("|") else ""
    cells = line.strip().strip("|").split("|")
    cleaned = []
    for cell in cells:
        value = cell.strip()
        if re.fullmatch(r":?-{3,}:?", value):
            cleaned.append(value)
        else:
            cleaned.append(_strip_inline_markdown(value))
    return f"{leading} " + " | ".join(cleaned) + f" {trailing}" if cleaned else line


def parse_markdown(text: str) -> ParsedMarkdown:
    source_lines = _normalize(text).split("\n")
    headings: list[MarkdownHeading] = []
    body: list[str] = []
    in_fence = False
    fence_marker = ""
    index = 0
    while index < len(source_lines):
        raw = source_lines[index]
        line_number = index + 1
        fence = _FENCE_PATTERN.match(raw)
        if fence:
            marker = fence.group(1)
            if not in_fence:
                in_fence = True
                fence_marker = marker[0]
                language = _strip_inline_markdown(fence.group(2).strip())
                body.append(f"【代码块{('：' + language) if language else ''}】")
            elif marker.startswith(fence_marker):
                in_fence = False
                fence_marker = ""
                body.append("【代码块结束】")
            index += 1
            continue
        if in_fence:
            body.append(raw)
            index += 1
            continue

        heading = _ATX_HEADING_PATTERN.match(raw)
        if heading:
            level = len(heading.group(1))
            title = _strip_inline_markdown(heading.group(2))
            if title:
                headings.append(MarkdownHeading(level, title, line_number))
                body.append(f"{'#' * level} {title}")
            index += 1
            continue

        if index + 1 < len(source_lines) and raw.strip():
            setext = _SETEXT_PATTERN.match(source_lines[index + 1])
            if setext:
                title = _strip_inline_markdown(raw)
                level = 1 if setext.group(1).startswith("=") else 2
                if title:
                    headings.append(MarkdownHeading(level, title, line_number))
                    body.append(f"{'#' * level} {title}")
                    index += 2
                    continue

        reference = _REFERENCE_LINK_PATTERN.match(raw)
        if reference:
            body.append(f"[链接定义：{_strip_inline_markdown(reference.group(1))}]")
            index += 1
            continue

        list_match = _LIST_PATTERN.match(raw)
        if list_match:
            indent, marker, value = list_match.groups()
            body.append(f"{indent}{marker} {_strip_inline_markdown(value)}")
            index += 1
            continue

        if "|" in raw and raw.strip():
            body.append(_table_row_to_text(raw))
            index += 1
            continue

        quote_prefix = _BLOCKQUOTE_PATTERN.match(raw)
        if quote_prefix:
            value = _BLOCKQUOTE_PATTERN.sub("", raw)
            body.append(f"> {_strip_inline_markdown(value)}")
        else:
            body.append(_strip_inline_markdown(raw) if raw.strip() else "")
        index += 1

    if in_fence:
        body.append("【代码块结束】")
    title = next((item.title for item in headings if item.level == 1), "")
    if not title and headings:
        title = headings[0].title
    structure = ["【Markdown标题结构】", f"主标题：{title or '未设置'}"]
    structure.extend(
        f"H{item.level}｜原文第{item.line_number}行｜{item.title}" for item in headings
    )
    structure.extend(("【Markdown正文】", *body))
    return ParsedMarkdown(
        title=title,
        headings=tuple(headings),
        content=_normalize("\n".join(structure)),
    )


def extract_stored_markdown_headings(content: str) -> tuple[MarkdownHeading, ...]:
    headings: list[MarkdownHeading] = []
    for line in _normalize(content).splitlines():
        match = re.match(r"^H([1-6])｜原文第(\d+)行｜(.+)$", line.strip())
        if match:
            headings.append(
                MarkdownHeading(int(match.group(1)), match.group(3).strip(), int(match.group(2)))
            )
    if headings:
        return tuple(headings)
    for line_number, line in enumerate(_normalize(content).splitlines(), start=1):
        match = _ATX_HEADING_PATTERN.match(line)
        if match:
            headings.append(
                MarkdownHeading(
                    len(match.group(1)), _strip_inline_markdown(match.group(2)), line_number
                )
            )
    return tuple(headings)


def markdown_primary_title(content: str) -> str:
    headings = extract_stored_markdown_headings(content)
    return next((item.title for item in headings if item.level == 1), headings[0].title if headings else "")


def markdown_heading_match(
    content: str, query: str, tokens: list[str]
) -> tuple[bool, bool, int, MarkdownHeading | None]:
    headings = extract_stored_markdown_headings(content)
    phrase = query.strip().casefold()
    exact_item = next((item for item in headings if item.title.casefold() == phrase), None)
    if exact_item:
        return True, True, len(tokens) or 1, exact_item
    for item in headings:
        folded = item.title.casefold()
        if (phrase and phrase in folded) or (tokens and all(token.casefold() in folded for token in tokens)):
            hits = sum(token.casefold() in folded for token in tokens)
            return False, True, hits, item
    return False, False, 0, None


def looks_like_markdown_ai_history(file_name: str, content: str) -> bool:
    if re.search(r"ai|分析方案|培养方案|投资建议|升级路线|规划方案", file_name, re.IGNORECASE):
        return True
    text = content[:2500]
    signals = sum(
        signal in text
        for signal in ("AI分析", "方案A", "方案B", "投资建议", "培养方案", "风险", "可信度")
    )
    return signals >= 3
