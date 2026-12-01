"""판토스 운임 인보이스(PDF) 읽기.

PDF에서 글자를 뽑아 줄 단위로 읽는다. 인보이스 한 장에서 가져오는 것:
  - 머리 정보: REF NO.(= Lot), B/L, ON-BOARD, ARRIVAL, POL, POD, INCOTERMS, 컨테이너(40HC x N)
  - 운임 줄: 항목명, 단위(PER), 수량, 통화, 단가(RATE), 환율, 외화 금액, 원화 금액, 원화 합계
  - GRAND TOTAL (원화)

같은 REF NO.가 여러 페이지나 여러 파일에 나오면 하나로 합친다.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

import pdfplumber

NUM = r"[\d,]+(?:\.\d+)?"
PER = r"40HC|40HQ|40GP|40DC|20GP|20DC|HBL|B/L|BL|CNTR|TEU|RT|SHPT"
LINE_RE = re.compile(
    rf"^(?P<name>[^\d\s].*?)\s+(?:P\s+)?(?P<per>{PER})\s+(?P<qty>{NUM})\s+"
    rf"(?P<cur>USD|KRW|EUR|CNY)\s+(?P<rate>{NUM})\s+(?P<ex>{NUM})\s+(?P<amt_t>{NUM})\s+"
    rf"(?P<amt_l>{NUM})\s+(?P<vat>{NUM})\s+(?P<total>{NUM})$"
)


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def normalize_lot(text: str) -> str:
    """Lot 번호 비교용: 괄호 안 메모와 공백, 기호를 뺀 대문자.
    예) 'B26-008-500 (상하이)'는 'B26008500'이 된다."""
    t = re.sub(r"\(.*?\)", "", str(text).upper())
    return re.sub(r"[^A-Z0-9]", "", t)


@dataclass
class ChargeLine:
    name: str
    per: str
    qty: float
    currency: str
    rate: float
    ex_rate: float
    amount_fc: float     # 외화 금액 (KRW 항목은 0)
    amount_krw: float    # 원화 환산 금액
    total_krw: float     # VAT 포함 원화


@dataclass
class Invoice:
    ref: str
    bl: str = ""
    on_board: str = ""
    arrival: str = ""
    pol: str = ""
    pod: str = ""
    incoterms: str = ""
    containers: int = 0
    lines: list[ChargeLine] = field(default_factory=list)
    grand_total: float = 0.0
    pages: int = 0
    files: set[str] = field(default_factory=set)

    @property
    def key(self) -> str:
        return normalize_lot(self.ref)

    @property
    def lines_total(self) -> float:
        return sum(l.total_krw for l in self.lines)


def _search(pattern: str, text: str) -> str:
    m = re.search(pattern, text)
    return m.group(1).strip() if m else ""


def parse_page(text: str) -> tuple[dict, list[ChargeLine], float]:
    head = {
        "ref": _search(r"REF\s*NO\.?\s*([A-Za-z0-9\-()]+)", text),
        "bl": _search(r"B/L\s*No\.?\s*(\S+)", text),
        "on_board": _search(r"ON-BOARD\s+(\d{4}-\d{2}-\d{2})", text),
        "arrival": _search(r"ARRIVAL\s+(\d{4}-\d{2}-\d{2})", text),
        "pol": _search(r"POL\s+(.*?)\s+INCOTERMS", text),
        "pod": _search(r"POD\s+(.*?)\s+VESSEL", text),
        "incoterms": _search(r"INCOTERMS\s+([A-Z]{3})", text),
    }
    m = re.search(r"(?:40HC|40HQ|40GP|20GP)\s*[xX*]\s*(\d+)", text)
    head["containers"] = int(m.group(1)) if m else 0

    lines, grand = [], 0.0
    for raw in text.split("\n"):
        s = raw.strip()
        if s.upper().startswith("GRAND TOTAL"):
            nums = re.findall(NUM, s)
            if nums:
                grand += _num(nums[-1])
            continue
        m = LINE_RE.match(s)
        if not m or m["name"].strip().upper().startswith(("SUB TOTAL", "FREIGHT & CHARGE")):
            continue
        lines.append(ChargeLine(
            name=m["name"].strip(), per=m["per"], qty=_num(m["qty"]), currency=m["cur"],
            rate=_num(m["rate"]), ex_rate=_num(m["ex"]),
            amount_fc=_num(m["amt_t"]) if m["cur"] != "KRW" else 0.0,
            amount_krw=_num(m["amt_l"]), total_krw=_num(m["total"]),
        ))
    return head, lines, grand


def parse_pdfs(files: list[tuple[str, bytes]]) -> list[Invoice]:
    """[(파일명, 내용)]을 받아 REF NO.별 Invoice 목록을 돌려준다 (처음 나온 순서)."""
    invoices: dict[str, Invoice] = {}
    for fname, data in files:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                head, lines, grand = parse_page(text)
                if not head["ref"]:
                    continue
                key = normalize_lot(head["ref"])
                inv = invoices.setdefault(key, Invoice(ref=head["ref"]))
                for k in ("bl", "on_board", "arrival", "pol", "pod", "incoterms"):
                    if head[k] and not getattr(inv, k):
                        setattr(inv, k, head[k])
                inv.containers = max(inv.containers, head["containers"])
                inv.lines.extend(lines)
                inv.grand_total += grand
                inv.pages += 1
                inv.files.add(fname)
    return list(invoices.values())
