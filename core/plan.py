"""반입계획서 읽기.

공급사별 시트(예: '반입계획서(A사)')를 모두 읽어 Lot별 정보를 만든다.
사람이 손으로 쓰는 엑셀이라
  - 시트마다 열 순서나 이름이 달라도(선적일/ETD, 중량/KGS …) 헤더 이름으로 찾고
  - 제목 줄, 중간에 다시 나오는 헤더 줄, TOTAL 줄은 건너뛰고
  - '27년 2월 초' 같은 글자 날짜는 날짜 없음으로 본다.
공장입고일은 '배차' 열(또는 '공장입고' 열)을 쓴다.
"""
from __future__ import annotations

import re

import pandas as pd

from core.invoice import normalize_lot

# 정규화한 헤더 → 표준 열 이름
HEADERS = {
    "선적일": "선적일", "etd": "선적일",
    "입항일": "입항일", "eta": "입항일",
    "roll": "ROLL",
    "중량": "kg", "kgs": "kg", "kg": "kg",
    "sq": "SQM", "sqm": "SQM",
    "금액": "외화물품대",
    "발주월": "발주월",
    "배차": "공장입고", "공장입고": "공장입고",
    "통관": "통관",
}
COLS = ["공급사", "Lot", "선적일", "입항일", "공장입고", "통관", "ROLL", "kg", "SQM", "외화물품대", "발주월"]


def _norm(v) -> str:
    return re.sub(r"\s+", "", str(v)).lower() if v is not None and not pd.isna(v) else ""


def _key(cell) -> str | None:
    n = _norm(cell)
    if n.startswith("lot"):
        return "Lot"
    return HEADERS.get(n)


def _supplier(sheet: str) -> str:
    m = re.search(r"\((.+?)\)", sheet)
    return m.group(1).strip() if m else sheet.strip()


def parse_sheet(raw: pd.DataFrame, supplier: str) -> pd.DataFrame:
    cols: dict[str, int] | None = None
    rows = []
    for _, r in raw.iterrows():
        vals = r.tolist()
        keys = {}
        for i, v in enumerate(vals):
            k = _key(v)
            if k and k not in keys:
                keys[k] = i
        if "Lot" in keys and len(keys) >= 3:  # 헤더 줄
            cols = keys
            continue
        if cols is None:
            continue
        lot = vals[cols["Lot"]]
        if lot is None or (isinstance(lot, float) and pd.isna(lot)):
            continue
        lot = str(lot).strip()
        if not lot or _norm(lot).startswith(("total", "합계", "총계", "lot")):
            continue
        rows.append({k: vals[i] for k, i in cols.items()} | {"Lot": lot, "공급사": supplier})
    return pd.DataFrame(rows)


def load_plan(file) -> pd.DataFrame:
    sheets = pd.read_excel(file, sheet_name=None, header=None)
    names = [s for s in sheets if "반입계획서" in s] or list(sheets)
    frames = [f for f in (parse_sheet(sheets[s], _supplier(s)) for s in names) if len(f)]
    if not frames:
        raise ValueError("반입계획서에서 'Lot' 헤더가 있는 표를 찾지 못했습니다.")
    df = pd.concat(frames, ignore_index=True)
    for c in COLS:
        if c not in df:
            df[c] = None
    for c in ("선적일", "입항일", "공장입고", "통관"):
        d = pd.to_datetime(df[c], errors="coerce")
        df[c] = [x.date() if pd.notna(x) else None for x in d]
    for c in ("ROLL", "kg", "SQM", "외화물품대"):
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    df["발주월"] = df["발주월"].fillna("").astype(str)
    df["key"] = df["Lot"].map(normalize_lot)
    return df[COLS + ["key"]].drop_duplicates("key", keep="last").reset_index(drop=True)
