"""계약 단가표(계약단가.xlsx) 읽기.

단가를 코드에 적어 두지 않고 엑셀로 분리했다. 분기마다 단가가 바뀌면 이 파일만 고치면 된다.

시트 구성
  지역      : 지역, Lot 접두어(쉼표로 여러 개)          → Lot 번호로 어느 단가표를 쓸지 정한다
  운임단가  : 지역, 항목코드, 항목 설명, 통화, 계약단가(허용 단가가 여러 개면 쉼표)
  트러킹    : 도착항, 노선, 운송방식, 청구단가(대당), 기본 트러킹(대당), 안전운임(대당)
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

USD_TOL = 0.5   # 외화 단가 허용 오차
KRW_TOL = 10    # 원화 단가 허용 오차


@dataclass
class Route:
    port: str
    name: str
    mode: str          # 철송 / 육송
    billed: float      # 인보이스 청구 단가 (대당)
    base: float        # 기본 트러킹 (대당)
    safety: float      # 안전운임 (대당)


@dataclass
class Contract:
    regions: dict[str, list[str]]                       # 지역 → Lot 접두어
    rates: dict[tuple[str, str], tuple[str, list[float]]]  # (지역, 항목코드) → (통화, 허용 단가들)
    routes: list[Route]

    def region_of(self, lot: str) -> str | None:
        lot = lot.upper().strip()
        best = None
        for region, prefixes in self.regions.items():
            for p in prefixes:
                if lot.startswith(p) and (best is None or len(p) > len(best[1])):
                    best = (region, p)
        return best[0] if best else None

    def allowed(self, region: str, code: str) -> tuple[str, list[float]] | None:
        return self.rates.get((region, code))

    def route_of(self, rate: float) -> Route | None:
        for r in self.routes:
            if abs(r.billed - rate) < KRW_TOL:
                return r
        return None


def load_contract(file) -> Contract:
    x = pd.read_excel(file, sheet_name=None)
    for need in ("지역", "운임단가", "트러킹"):
        if need not in x:
            raise ValueError(f"계약단가 파일에 '{need}' 시트가 없습니다.")
    regions = {str(r["지역"]).strip(): [p.strip().upper() for p in str(r["Lot 접두어"]).split(",") if p.strip()]
               for _, r in x["지역"].iterrows()}
    rates = {}
    for _, r in x["운임단가"].iterrows():
        vals = [float(v) for v in str(r["계약단가"]).replace(" ", "").split(",") if v]
        rates[(str(r["지역"]).strip(), str(r["항목코드"]).strip().upper())] = (str(r["통화"]).strip().upper(), vals)
    routes = [Route(str(r["도착항"]), str(r["노선"]), str(r["운송방식"]), float(r["청구단가(대당)"]),
                    float(r["기본 트러킹(대당)"]), float(r["안전운임(대당)"]))
              for _, r in x["트러킹"].iterrows()]
    return Contract(regions, rates, routes)


def within(rate: float, allowed: list[float], currency: str) -> bool:
    tol = KRW_TOL if currency == "KRW" else USD_TOL
    return any(abs(rate - a) < tol for a in allowed)
