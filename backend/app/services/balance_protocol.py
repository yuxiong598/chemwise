"""按商家 ASCII 协议解析完整报文，不把票据编号或单价当重量。"""
import re
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP


@dataclass
class WeightPacket:
    weight_g: Decimal
    stable: bool | None
    kind: str


def parse_weight(raw: str, protocol="ascii", default_unit="kg") -> WeightPacket | None:
    text = raw.strip("\r\n \t")
    if not text:
        return None
    if "\x00" in text or "\x02" in text:
        raise ValueError("不支持该多字段/帧协议，请将天平设为带单位 ASCII 协议")
    if re.match(r"^(NO\.|T\.W\.|N\.W\.|U\.W\.|Total\b)", text, re.I):
        return None  # 打印票据仅使用 G.W. 毛重行。
    if re.fullmatch(r"(?:OL|OVER|OVERLOAD|ERROR|ERR)", text, re.I):
        raise ValueError("天平超载或返回错误，请检查秤台")
    kind, stable = "unknown", None
    if protocol == "a7_reverse":
        if not re.fullmatch(r"=[0-9.+-]+", text):
            raise ValueError("倒序协议报文应以 = 开头，请核对天平协议设置")
        text = text[1:][::-1]
    else:
        text = text.replace("\x1benter.", "").strip()
        if text.upper().startswith("G.W.:"):
            kind, text = "gross", text[5:].strip()
        status = re.match(r"^(ST|US)[,\s]+", text, re.I)
        if status:
            stable = status[1].upper() == "ST"
            text = text[status.end():]
        prefix = re.match(r"^(NT|NW|GS|GW)(?:[,\s]+|(?=[+-]))", text, re.I)
        if prefix:
            kind = "net" if prefix[1].upper() in ("NT", "NW") else "gross"
            text = text[prefix.end():]
        text = text.lstrip("=")
    match = re.fullmatch(r"([+-]?\s*(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+))\s*(kg|mg|g)?", text, re.I)
    if not match:
        raise ValueError("无法识别重量格式，请核对协议、波特率和原始报文")
    value = Decimal(re.sub(r"\s+", "", match[1]))
    unit = (match[2] or default_unit).lower()
    grams = value * {"kg": Decimal(1000), "g": Decimal(1), "mg": Decimal("0.001")}[unit]
    if abs(grams) > Decimal("999999.9999"):
        raise ValueError("读数超出系统重量范围，请核对单位和协议")
    return WeightPacket(grams.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP), stable, kind)
