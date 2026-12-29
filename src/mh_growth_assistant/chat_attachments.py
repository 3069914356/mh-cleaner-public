from __future__ import annotations

import hashlib
import io
import re
import shutil
import tempfile
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

from .personal_loader import SUPPORTED_PERSONAL_EXTENSIONS, load_personal_document


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
MAX_ATTACHMENT_CHARS = 12_000
MAX_TOTAL_CHARS = 30_000


@dataclass
class ChatAttachment:
    file_name: str
    file_path: str
    file_type: str
    content: str
    content_hash: str
    content_chars: int
    attachment_kind: str
    status: str
    confidence: float | None = None
    structured_data: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    confirmed: bool = True
    image_id: str = ""
    source_type: str = "USER_FILE"
    width: int | None = None
    height: int | None = None
    mime_type: str = ""

    def as_dict(self, *, include_content: bool = True) -> dict[str, Any]:
        result = {
            "file_name": self.file_name,
            "file_path": self.file_path,
            "file_type": self.file_type,
            "content_hash": self.content_hash,
            "content_chars": self.content_chars,
            "attachment_kind": self.attachment_kind,
            "status": self.status,
            "confidence": self.confidence,
            "structured_data": self.structured_data,
            "warnings": self.warnings,
            "confirmed": self.confirmed,
            "image_id": self.image_id,
            "source_type": self.source_type,
            "width": self.width,
            "height": self.height,
            "mime_type": self.mime_type,
        }
        if include_content:
            result["content"] = self.content
        return result


def _hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _first_number(text: str, labels: Sequence[str], *, decimal: bool = False) -> float | int | None:
    joined = "|".join(re.escape(label) for label in labels)
    pattern = rf"(?:{joined})\s*[:：]?\s*([0-9]+(?:\.[0-9]+)?)"
    match = re.search(pattern, text, flags=re.IGNORECASE)
    if not match:
        return None
    return float(match.group(1)) if decimal or "." in match.group(1) else int(match.group(1))


def _field_text(text: str, labels: Sequence[str]) -> str:
    joined = "|".join(re.escape(label) for label in labels)
    match = re.search(rf"(?:{joined})\s*[:：]?\s*([^\n，,；;]+)", text, flags=re.IGNORECASE)
    return match.group(1).strip() if match else ""


def extract_game_object(text: str) -> dict[str, Any]:
    """Deterministic OCR template extraction; missing values stay missing."""
    source = str(text or "")
    price_match = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*万(?:游戏币)?", source)
    game_coin_wan = float(price_match.group(1)) if price_match else None
    is_pet = any(term in source for term in ("成长", "攻击资质", "防御资质", "技能数量", "召唤兽", "宝宝"))
    if is_pet:
        skills_text = _field_text(source, ("技能", "技能名称"))
        inline_skill_count = re.search(r"(?<!\d)(\d{1,2})\s*技能", source)
        return {
            "object_type": "宝宝",
            "name": _field_text(source, ("名称", "宝宝名称", "召唤兽名称")),
            "level": _first_number(source, ("等级",)),
            "growth": _first_number(source, ("成长",), decimal=True),
            "attack_qualification": _first_number(source, ("攻击资质", "攻资")),
            "defense_qualification": _first_number(source, ("防御资质", "防资")),
            "health_qualification": _first_number(source, ("体力资质", "体资")),
            "mana_qualification": _first_number(source, ("法力资质", "法资")),
            "speed_qualification": _first_number(source, ("速度资质", "速资")),
            "skill_count": (
                _first_number(source, ("技能数量", "技能数"))
                or (int(inline_skill_count.group(1)) if inline_skill_count else None)
            ),
            "skills": [item for item in re.split(r"[、,，/\s]+", skills_text) if item],
            "inner_core": _field_text(source, ("内丹",)),
            "game_coin_wan": game_coin_wan,
        }
    equipment_cues = (
        "武器", "衣服", "头盔", "发钗", "项链", "腰带", "鞋子", "戒指", "耳饰",
        "手镯", "佩饰", "伤害", "命中", "灵力", "特技", "特效", "宝石", "符石", "开孔",
    )
    if not any(term in source for term in equipment_cues):
        return {"object_type": "文字截图"}
    slots = ("武器", "衣服", "头盔", "发钗", "项链", "腰带", "鞋子", "戒指", "耳饰", "手镯", "佩饰")
    slot = next((item for item in slots if item in source), "")
    inline_level = re.search(r"(?<!\d)(\d{1,3})\s*级(?:武器|装备|衣服|头盔|项链|腰带|鞋子)?", source)
    inline_socket = re.search(r"(?<!\d)([一二三四五六1-6])\s*孔", source)
    chinese_numbers = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6}
    socket_count = _first_number(source, ("孔数", "开孔"))
    if socket_count is None and inline_socket:
        token = inline_socket.group(1)
        socket_count = chinese_numbers.get(token, int(token) if token.isdigit() else None)
    return {
        "object_type": "装备",
        "name": _field_text(source, ("装备名称", "名称")),
        "level": (
            _first_number(source, ("等级", "装备等级"))
            or (int(inline_level.group(1)) if inline_level else None)
        ),
        "slot": slot,
        "damage": _first_number(source, ("伤害",)),
        "hit": _first_number(source, ("命中",)),
        "defense": _first_number(source, ("防御",)),
        "hp": _first_number(source, ("气血",)),
        "mp": _first_number(source, ("魔法",)),
        "spirit": _first_number(source, ("灵力",)),
        "speed": _first_number(source, ("速度",)),
        "strength": _first_number(source, ("力量",)),
        "magic": _first_number(source, ("魔力",)),
        "constitution": _first_number(source, ("体质",)),
        "endurance": _first_number(source, ("耐力",)),
        "agility": _first_number(source, ("敏捷",)),
        "special_skill": _field_text(source, ("特技",)),
        "special_effect": _field_text(source, ("特效",)),
        "gem": _field_text(source, ("宝石",)),
        "rune": _field_text(source, ("符石", "符石组合")),
        "socket_count": socket_count,
        "game_coin_wan": game_coin_wan,
    }


def _clean_structured(value: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: item for key, item in value.items()
        if item not in (None, "", [], {})
    }


def _extract_table_rows(text: str) -> list[list[str]]:
    """Extract conservative row/cell candidates from OCR text.

    OCR engines do not always preserve table geometry.  We therefore only mark
    rows with explicit separators or at least two wide-space columns as table
    rows; ordinary prose remains untouched.
    """

    rows: list[list[str]] = []
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip().strip("|")
        if not line:
            continue
        if "|" in line:
            cells = [cell.strip() for cell in line.split("|") if cell.strip()]
        elif "\t" in line:
            cells = [cell.strip() for cell in line.split("\t") if cell.strip()]
        else:
            cells = [cell.strip() for cell in re.split(r"\s{2,}", line) if cell.strip()]
        if len(cells) >= 2:
            rows.append(cells)
    return rows[:100]


class ChatAttachmentService:
    def __init__(
        self,
        ocr_factory: Callable[[], Any] | None = None,
        *,
        clipboard_reader: Callable[[], Any] | None = None,
        temporary_directory: Path | None = None,
    ):
        self._ocr_factory = ocr_factory
        self._ocr_engine: Any | None = None
        self._clipboard_reader = clipboard_reader
        self._temporary_directory = Path(
            temporary_directory or (Path(tempfile.gettempdir()) / "mh_growth_chat_images")
        ).resolve()
        self._temporary_directory.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _clipboard_file_name() -> str:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        return f"clipboard_image_{stamp}.png"

    def _save_temporary_image(self, image: Any, *, file_name: str) -> tuple[Path, bytes, int, int]:
        from PIL import Image

        if not isinstance(image, Image.Image):
            image = Image.open(image)
        rgb = image.convert("RGB")
        buffer = io.BytesIO()
        rgb.save(buffer, format="PNG", optimize=True)
        raw = buffer.getvalue()
        target = self._temporary_directory / f"{uuid.uuid4().hex}_{Path(file_name).name}"
        target.write_bytes(raw)
        return target, raw, int(rgb.width), int(rgb.height)

    def capture_image(
        self,
        image: Any,
        *,
        file_name: str | None = None,
        source_type: str = "USER_CLIPBOARD",
    ) -> ChatAttachment:
        """Capture pixels quickly without running OCR on the GUI thread."""

        name = str(file_name or self._clipboard_file_name())
        target, raw, width, height = self._save_temporary_image(image, file_name=name)
        warnings: list[str] = []
        if width * height > 12_000_000 or len(raw) > 15 * 1024 * 1024:
            warnings.append("图片较大；将保留原图并压缩识别副本。")
        return ChatAttachment(
            file_name=name,
            file_path=str(target),
            file_type="PNG",
            content="",
            content_hash=_hash_bytes(raw),
            content_chars=0,
            attachment_kind="IMAGE",
            status="PENDING_RECOGNITION",
            structured_data={"recognition_mode": "OCR_STRUCTURED"},
            warnings=warnings,
            confirmed=False,
            image_id=uuid.uuid4().hex,
            source_type=str(source_type or "USER_CLIPBOARD"),
            width=width,
            height=height,
            mime_type="image/png",
        )

    def _ocr(self, image: Any) -> tuple[str, float | None, list[str]]:
        try:
            if self._ocr_engine is None:
                if self._ocr_factory is not None:
                    self._ocr_engine = self._ocr_factory()
                else:
                    from rapidocr_onnxruntime import RapidOCR

                    self._ocr_engine = RapidOCR()
            result, _elapsed = self._ocr_engine(image)
        except Exception as exc:
            return "", None, [f"OCR识别失败：{type(exc).__name__}: {exc}"]
        lines: list[str] = []
        scores: list[float] = []
        for item in result or []:
            if len(item) < 3:
                continue
            text = str(item[1] or "").strip()
            try:
                score = float(item[2])
            except (TypeError, ValueError):
                score = 0.0
            if text and score >= 0.45:
                lines.append(text)
                scores.append(score)
        return "\n".join(lines), (sum(scores) / len(scores) if scores else None), []

    def load_image(
        self,
        image: Any,
        *,
        file_name: str,
        file_path: str = "",
        image_id: str = "",
        source_type: str = "USER_FILE",
    ) -> ChatAttachment:
        from PIL import Image
        import numpy as np

        if not isinstance(image, Image.Image):
            image = Image.open(image)
        rgb = image.convert("RGB")
        buffer = io.BytesIO()
        rgb.save(buffer, format="PNG")
        raw = buffer.getvalue()
        if not file_path:
            target = self._temporary_directory / f"{uuid.uuid4().hex}_{Path(file_name).name}"
            target.write_bytes(raw)
            file_path = str(target)
        recognition_image = rgb.copy()
        if recognition_image.width * recognition_image.height > 12_000_000:
            recognition_image.thumbnail((4096, 4096))
        content, confidence, warnings = self._ocr(np.asarray(recognition_image))
        if not content:
            status = "OCR_NO_TEXT" if not warnings else "OCR_FAILED"
            warnings = warnings or ["图片中未识别到可确认文字。"]
        elif confidence is not None and confidence < 0.75:
            status = "OCR_UNCERTAIN"
            warnings.append("属性识别可能错误，请确认。")
        else:
            status = "OCR_SUCCESS"
        structured = _clean_structured(extract_game_object(content))
        table_rows = _extract_table_rows(content)
        if table_rows:
            structured["table_rows"] = table_rows
            structured["table_row_count"] = len(table_rows)
        object_type = str(structured.get("object_type") or "文字截图")
        structured["image_kind"] = (
            "EQUIPMENT_SCREENSHOT" if object_type == "装备"
            else "PET_SCREENSHOT" if object_type == "宝宝"
            else "TABLE_SCREENSHOT" if table_rows
            else "WEB_OR_TEXT_SCREENSHOT"
        )
        structured["recognition_mode"] = "OCR_STRUCTURED"
        return ChatAttachment(
            file_name=file_name,
            file_path=file_path,
            file_type=Path(file_name).suffix.upper().lstrip(".") or "IMAGE",
            content=content[:MAX_ATTACHMENT_CHARS],
            content_hash=_hash_bytes(raw),
            content_chars=min(len(content), MAX_ATTACHMENT_CHARS),
            attachment_kind="IMAGE",
            status=status,
            confidence=confidence,
            structured_data=structured,
            warnings=warnings,
            confirmed=False,
            image_id=image_id or uuid.uuid4().hex,
            source_type=str(source_type or "USER_FILE"),
            width=int(rgb.width),
            height=int(rgb.height),
            mime_type="image/png",
        )

    def recognize_attachment(self, item: Mapping[str, Any] | ChatAttachment) -> ChatAttachment:
        payload = item.as_dict() if isinstance(item, ChatAttachment) else dict(item)
        path = Path(str(payload.get("file_path") or ""))
        if not path.is_file():
            raise FileNotFoundError(f"图片临时文件不存在：{path}")
        result = self.load_image(
            path,
            file_name=str(payload.get("file_name") or path.name),
            file_path=str(path),
            image_id=str(payload.get("image_id") or ""),
            source_type=str(payload.get("source_type") or "USER_CLIPBOARD"),
        )
        result.warnings = list(dict.fromkeys([*(payload.get("warnings") or []), *result.warnings]))
        return result

    def load_path(self, path: Path) -> ChatAttachment:
        source = Path(path).resolve()
        suffix = source.suffix.casefold()
        if suffix in IMAGE_EXTENSIONS:
            return self.load_image(
                source, file_name=source.name, file_path=str(source), source_type="USER_FILE"
            )
        if suffix not in SUPPORTED_PERSONAL_EXTENSIONS:
            raise ValueError(f"不支持的聊天附件格式：{source.suffix or '无扩展名'}")
        document = load_personal_document(source)
        content = str(document.content or "")[:MAX_ATTACHMENT_CHARS]
        return ChatAttachment(
            file_name=source.name,
            file_path=str(source),
            file_type=source.suffix.upper().lstrip("."),
            content=content,
            content_hash=_hash_bytes(source.read_bytes()),
            content_chars=len(content),
            attachment_kind="DOCUMENT",
            status="READ_SUCCESS" if content else "READ_NO_TEXT",
            warnings=[] if content else ["文档没有可读取文字。"],
            confirmed=True,
        )

    def load_paths(self, paths: Sequence[Path]) -> list[ChatAttachment]:
        result: list[ChatAttachment] = []
        used_chars = 0
        for path in paths:
            item = self.load_path(Path(path))
            remaining = max(0, MAX_TOTAL_CHARS - used_chars)
            if len(item.content) > remaining:
                item.content = item.content[:remaining]
                item.content_chars = len(item.content)
                item.warnings.append("为控制API成本，附件文字已按本次总量上限截取。")
            used_chars += len(item.content)
            result.append(item)
            if used_chars >= MAX_TOTAL_CHARS:
                break
        return result

    def capture_clipboard(self) -> list[ChatAttachment]:
        from PIL import Image, ImageGrab

        value = self._clipboard_reader() if self._clipboard_reader is not None else ImageGrab.grabclipboard()
        if isinstance(value, Image.Image):
            return [self.capture_image(value, source_type="USER_CLIPBOARD")]
        if isinstance(value, list):
            paths = [Path(item) for item in value if Path(item).suffix.casefold() in IMAGE_EXTENSIONS]
            result: list[ChatAttachment] = []
            for path in paths:
                from PIL import Image as PILImage

                with PILImage.open(path) as image:
                    result.append(
                        self.capture_image(
                            image.copy(), file_name=self._clipboard_file_name(),
                            source_type="USER_CLIPBOARD",
                        )
                    )
            return result
        return []

    def load_clipboard(self) -> list[ChatAttachment]:
        """Compatibility API: capture first, then recognize synchronously."""

        return [self.recognize_attachment(item) for item in self.capture_clipboard()]

    def persist_confirmed_images(
        self,
        items: Sequence[Mapping[str, Any]],
        *,
        storage_root: Path,
        message_id: int,
        conversation_id: str,
        linkage: Mapping[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Persist only user-confirmed chat images and return auditable metadata."""

        destination = Path(storage_root).resolve() / str(conversation_id or "local")
        destination.mkdir(parents=True, exist_ok=True)
        result: list[dict[str, Any]] = []
        for raw_item in items:
            item = dict(raw_item)
            if item.get("attachment_kind") != "IMAGE" or not bool(item.get("confirmed")):
                result.append(item)
                continue
            source = Path(str(item.get("file_path") or ""))
            if not source.is_file():
                item.setdefault("warnings", []).append("原始图片临时文件不存在，未持久保存。")
                result.append(item)
                continue
            image_id = str(item.get("image_id") or uuid.uuid4().hex)
            suffix = source.suffix.casefold() if source.suffix.casefold() in IMAGE_EXTENSIONS else ".png"
            target = destination / f"{image_id}{suffix}"
            if not target.exists():
                shutil.copy2(source, target)
            item.update(
                {
                    "image_id": image_id,
                    "file_path": str(target),
                    "source_type": "USER_CHAT_IMAGE",
                    "message_id": int(message_id),
                    "conversation_id": str(conversation_id),
                    "stored_at": datetime.now().isoformat(timespec="seconds"),
                    "linkage": dict(linkage or {}),
                }
            )
            result.append(item)
        return result

    @staticmethod
    def compact_context(items: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        result = []
        for item in items:
            result.append(
                {
                    "file_name": item.get("file_name"),
                    "file_type": item.get("file_type"),
                    "attachment_kind": item.get("attachment_kind"),
                    "status": item.get("status"),
                    "confidence": item.get("confidence"),
                    "structured_data": item.get("structured_data") or {},
                    "warnings": item.get("warnings") or [],
                    "content": str(item.get("content") or "")[:MAX_ATTACHMENT_CHARS],
                    "image_id": item.get("image_id"),
                    "source_type": item.get("source_type"),
                    "image_kind": (item.get("structured_data") or {}).get("image_kind"),
                    "source_rule": "当前对话临时资料；未经用户确认不得写入任何正式数据库",
                }
            )
        return result


def unconfirmed_images(items: Iterable[Mapping[str, Any]]) -> list[str]:
    return [
        str(item.get("file_name") or "图片")
        for item in items
        if item.get("attachment_kind") == "IMAGE" and not bool(item.get("confirmed"))
    ]
