"""정산 계산. 인보이스와 반입계획서, 계약 단가를 합쳐 Lot별 운송비와 검증 결과, 월별 집계를 만든다."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd

from core.invoice import Invoice
from core.rates import Contract, within

# 인보이스 항목명 → (항목코드, 화면 이름, 구분). 위에서부터 먼저 맞는 것을 쓴다.
CHARGE_RULES = [
    (r"DOCUMENT FEE AT ORIGIN", "ORIGIN DOC", "선적지서류", "해상"),
    (r"OCEAN FREIGHT", "OCEAN FREIGHT", "해상운임", "해상"),
    (r"CHASSIS", "CHASSIS", "샤시운임", "해상"),
    (r"EMERGENCY BUNKER", "EBS", "유류할증료", "해상"),
    (r"LOW SUL(F|PH)UR|\bLSS\b", "LSS", "유류할증료", "해상"),
    (r"PREPULL", "PREPULL", "프리풀", "해상"),
    (r"TRANSPORTATION", "TRANSPORTATION", "선적지내륙운송", "해상"),
    (r"STORAGE", "STORAGE", "스토리지", "해상"),
    (r"TRUCKING", "TRUCKING", "트러킹", "국내"),
    (r"WHARFAGE", "WHARFAGE", "부두사용료", "국내"),
    (r"CLEANING", "CLEANING", "세척비", "국내"),
    (r"TERMINAL HANDLING|\bTHC\b", "THC", "THC", "국내"),
    (r"DOCUMENT FEE", "DOC FEE", "서류발급비", "국내"),
]
SEA_COLS = ["해상운임", "샤시운임", "선적지서류", "유류할증료", "프리풀", "선적지내륙운송", "스토리지", "기타 외화"]
LOCAL_COLS = ["THC", "부두사용료", "세척비", "서류발급비", "기타 원화"]


def classify(name: str) -> tuple[str, str, str] | None:
    up = name.upper()
    for pat, code, label, group in CHARGE_RULES:
        if re.search(pat, up):
            return code, label, group
    return None


@dataclass
class Issue:
    lot: str
    level: str      # 오류 / 확인 / 정보
    kind: str
    message: str


@dataclass
class Result:
    rows: pd.DataFrame
    issues: list[Issue] = field(default_factory=list)

    def issues_df(self) -> pd.DataFrame:
        order = {"오류": 0, "확인": 1, "정보": 2}
        df = pd.DataFrame([i.__dict__ for i in self.issues], columns=["lot", "level", "kind", "message"])
        df = df.rename(columns={"lot": "Lot", "level": "구분", "kind": "유형", "message": "내용"})
        return df.sort_values("구분", key=lambda s: s.map(order), kind="stable").reset_index(drop=True)


def _find_plan(plan: pd.DataFrame, key: str):
    m = plan[plan["key"] == key]
    if m.empty:  # 'B26-008-500 (상하이)'처럼 메모가 붙은 경우 등
        m = plan[plan["key"].map(lambda k: key in k or k in key)]
    return m.iloc[0] if len(m) else None


def settle(invoices: list[Invoice], plan: pd.DataFrame, contract: Contract) -> Result:
    rows, issues = [], []
    for inv in invoices:
        p = _find_plan(plan, inv.key)
        lot = p["Lot"] if p is not None else inv.ref
        region = contract.region_of(lot)
        cntr = inv.containers or 1

        if p is None:
            issues.append(Issue(lot, "확인", "매칭 실패", "반입계획서에 없는 Lot입니다. 수량과 공장입고일 없이 계산했습니다."))
        elif p["공장입고"] is None:
            issues.append(Issue(lot, "확인", "공장입고일 없음", "반입계획서에 배차(공장입고)일이 비어 있어 '미정'으로 분류했습니다."))
        if region is None:
            issues.append(Issue(lot, "확인", "단가표 지역 없음", "Lot 접두어에 맞는 계약 단가 지역이 없어 단가 검증을 건너뛰었습니다."))

        sea = dict.fromkeys(SEA_COLS, 0.0)
        local = dict.fromkeys(LOCAL_COLS, 0.0)
        sea_krw = 0.0
        trucking_krw = 0.0
        route = None
        for ln in inv.lines:
            c = classify(ln.name)
            if c is None:
                if ln.currency == "KRW":
                    local["기타 원화"] += ln.total_krw
                else:
                    sea["기타 외화"] += ln.amount_fc
                    sea_krw += ln.amount_krw
                amt = f"{ln.total_krw:,.0f}원" if ln.currency == "KRW" else f"${ln.amount_fc:,.2f}"
                issues.append(Issue(lot, "확인", "신규 항목",
                                    f"'{ln.name}' {amt} - 계약 단가표에 없는 항목이라 기타로 합산했습니다."))
                continue
            code, label, group = c
            if group == "해상" and ln.currency != "KRW":
                sea[label] += ln.amount_fc
                sea_krw += ln.amount_krw
            elif code == "TRUCKING":
                trucking_krw += ln.total_krw
                route = contract.route_of(ln.rate)
                if route is None:
                    issues.append(Issue(lot, "오류", "트러킹 단가",
                                        f"트러킹 {ln.rate:,.0f}원/대 - 노선표에 없는 단가입니다."))
            else:
                local[label if label in local else "기타 원화"] += ln.total_krw

            if region and code != "TRUCKING":
                a = contract.allowed(region, code)
                if a and not within(ln.rate, a[1], ln.currency):
                    unit = "원" if ln.currency == "KRW" else " USD"
                    allowed = " / ".join(f"{v:,.0f}" for v in a[1])
                    issues.append(Issue(lot, "오류", "단가 불일치",
                                        f"{ln.name}: 청구 {ln.rate:,.0f}{unit} ≠ 계약 {allowed}{unit}"))

        if abs(inv.lines_total - inv.grand_total) > 1:
            issues.append(Issue(lot, "오류", "총액 불일치",
                                f"항목 합계 {inv.lines_total:,.0f}원 ≠ 인보이스 GRAND TOTAL {inv.grand_total:,.0f}원 "
                                f"(차이 {inv.grand_total - inv.lines_total:+,.0f}원)"))

        usd = sum(sea.values())
        local_sum = sum(local.values())
        domestic = trucking_krw + local_sum
        total = sea_krw + domestic
        kg = float(p["kg"]) if p is not None else 0.0
        sqm = float(p["SQM"]) if p is not None else 0.0
        factory = p["공장입고"] if p is not None else None
        rows.append({
            "Lot": lot, "공급사": p["공급사"] if p is not None else "", "지역": region or "",
            "선적일": p["선적일"] if p is not None else None, "입항일": p["입항일"] if p is not None else None,
            "공장입고": factory, "통관": p["통관"] if p is not None else None,
            "공장입고월": factory.strftime("%Y-%m") if factory else "미정",
            "통관월": p["통관"].strftime("%Y-%m") if p is not None and p["통관"] else "미정",
            "도착항": inv.pod.split(",")[0].title() if inv.pod else "",
            "ROLL": p["ROLL"] if p is not None else 0, "kg": kg, "SQM": sqm,
            "외화물품대": p["외화물품대"] if p is not None else 0, "발주월": p["발주월"] if p is not None else "",
            "컨테이너": cntr,
            **sea, "외화 합계": usd, "환율": round(sea_krw / usd, 2) if usd else 0.0, "해상 원화": sea_krw,
            "운송방식": route.mode if route else ("-" if trucking_krw == 0 else "확인 필요"),
            "노선": route.name if route else "",
            "기본 트러킹(대당)": route.base if route else (trucking_krw / cntr if trucking_krw else 0.0),
            "안전운임(대당)": route.safety if route else 0.0,
            "트러킹 합계": trucking_krw, **local, "국내 합계": domestic,
            "총계": total, "인보이스 총액": inv.grand_total,
            "원/kg": total / kg if kg else 0.0, "원/SQM": total / sqm if sqm else 0.0,
            "대당 평균": total / cntr,
        })

    df = pd.DataFrame(rows)
    if len(df):
        bad = {i.lot for i in issues if i.level == "오류"}
        warn = {i.lot for i in issues if i.level == "확인"}
        df["검증"] = ["오류" if l in bad else ("확인" if l in warn else "정상") for l in df["Lot"]]
        df = df.sort_values(["공장입고월", "공장입고", "Lot"], na_position="last").reset_index(drop=True)
    return Result(df, issues)


def monthly(rows: pd.DataFrame, by: str = "공장입고월") -> pd.DataFrame:
    """by = '공장입고월'(기본) 또는 '통관월'."""
    if rows.empty:
        return pd.DataFrame()
    g = rows.groupby(by).agg(
        Lot=("Lot", "count"), 컨테이너=("컨테이너", "sum"), 톤=("kg", lambda s: s.sum() / 1000),
        해상_원화=("해상 원화", "sum"), 국내_합계=("국내 합계", "sum"), 총계=("총계", "sum"))
    g["톤당 비용"] = g["총계"] / g["톤"].where(g["톤"] > 0)
    g["대당 평균"] = g["총계"] / g["컨테이너"]
    g = g.rename(columns={"해상_원화": "해상운임(원화)", "국내_합계": "국내운송"})
    g.index.name = "월"
    return g.reset_index()
