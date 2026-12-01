"""가짜 샘플 데이터 생성기.

실제 회사 데이터(거래처·단가·B/L·주소·계좌 등)는 하나도 쓰지 않았다.
  - 반입계획서: 공급사 A사·B사·C사(가상), 날짜·수량·금액 난수
  - 계약단가.xlsx: 가상 단가 (실제 계약 단가와 다름)
  - 인보이스 PDF: 운임 항목 이름과 표 배치만 실무 인보이스와 비슷하게 만든 'SAMPLE' 문서.
    회사명·로고·사업자번호·주소·계좌는 넣지 않았다.

실행:  python sample_data/generate_samples.py      (필요 패키지: requirements-dev.txt)
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from pathlib import Path

import holidays
import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

OUT = Path(__file__).parent
AS_OF = date(2026, 12, 1)
CUTOFF = date(2026, 11, 30)
INVOICE_MONTHS = ("2026-10", "2026-11")   # 이 공장입고월의 Lot만 인보이스 생성

_KR = {}


def next_business_day(d: date) -> date:
    while d.weekday() >= 5 or d in _KR.setdefault(d.year, holidays.KR(years=d.year)) or (d.month, d.day) == (5, 1):
        d += timedelta(days=1)
    return d


# ------------------------------------------------------------------ 반입계획서
# (수입 실무 자동화 도구 저장소의 샘플과 같은 Lot이 나오도록 같은 방식·같은 난수 순서로 만든다)
rng = np.random.default_rng(3)
SUPPLIERS = {
    "A사": ("A", 9.0, (14, 28), (3, 16), 1_600, ["LINE-1", "LINE-2"]),
    "B사": ("B", 4.5, (2, 5), (2, 8), 1_400, ["LINE-3", "LINE-4"]),
    "C사": ("C", 4.5, (55, 80), (5, 28), 1_520, ["LINE-5", "LINE-6"]),
}


def make_lots() -> pd.DataFrame:
    lots = []
    for sup, (px, per_month, sea, clr, usd_t, lines) in SUPPLIERS.items():
        seq, d = 1, date(2025, 10, 1)
        while d <= date(2027, 2, 28):
            for _ in range(int(rng.poisson(per_month))):
                ship = d + timedelta(days=int(rng.integers(0, 28)))
                kg = int(rng.uniform(80_000, 105_000))
                roll = int(kg / rng.uniform(820, 900))
                arrive = ship + timedelta(days=int(rng.integers(*sea)))
                clear = next_business_day(arrive + timedelta(days=int(rng.integers(*clr))))
                lots.append({
                    "공급사": sup, "Lot": f"{px}{ship:%y}-{seq:03d}-{int(rng.choice([500, 1000]))}",
                    "선적일": ship, "입항일": arrive, "통관일": clear,
                    "ROLL": roll, "중량": kg, "SQ": int(kg * rng.uniform(2.7, 3.0)),
                    "금액": round(kg / 1000 * usd_t * rng.uniform(0.97, 1.03), 2),
                    "선사": str(rng.choice(lines)), "B/L": f"SMPL{px}{ship:%y}{seq:05d}",
                    "발주월": f"{(ship - timedelta(days=60)).month}월",
                })
                seq += 1
            d = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    df = pd.DataFrame(lots).sort_values(["공급사", "선적일"]).reset_index(drop=True)
    df.loc[df["통관일"] > CUTOFF, "통관일"] = None
    # 공장입고(배차)일: 통관 후 0~3 영업일 (Lot 번호로 정해지는 값이라 매번 같다)
    df["배차"] = [next_business_day(c + timedelta(days=sum(map(ord, l)) % 4)) if isinstance(c, date) else None
                for l, c in zip(df["Lot"], df["통관일"])]
    df.loc[df["배차"].map(lambda x: isinstance(x, date) and x > CUTOFF), "배차"] = None
    future = df["선적일"] > AS_OF + timedelta(days=20)
    df["입항일"] = df["입항일"].astype(object)
    for i in df.index[future]:
        a = df.at[i, "입항일"]
        df.at[i, "입항일"] = f"{a:%y}년 {a.month}월 {'초' if a.day <= 10 else '중순' if a.day <= 20 else '말'}"
        df.at[i, "선적일"] = df.at[i, "금액"] = df.at[i, "B/L"] = None
    return df


def write_plan(df: pd.DataFrame) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    cols = ["Lot (서류발송)", "선적일", "입항일", "선사", "B/L NO.\n(BOOKING NO.)", "ROLL", "중 량", "S Q",
            "금 액", "발주월", "배차", "통관"]
    for sup in SUPPLIERS:
        ws = wb.create_sheet(f"반입계획서({sup})")
        ws["A1"] = "2026 반입계획서 (샘플)"
        ws["A1"].font = Font(bold=True, size=14)
        ws.append([])
        ws.append(cols)
        part = df[df["공급사"] == sup]
        for _, r in part.iterrows():
            ws.append([r["Lot"], r["선적일"], r["입항일"], r["선사"], r["B/L"], r["ROLL"], r["중량"], r["SQ"],
                       r["금액"], r["발주월"], r["배차"], r["통관일"]])
        ws.append(["T O T A L", None, None, None, None, int(part["ROLL"].sum()), int(part["중량"].sum()),
                   int(part["SQ"].sum())])
        for row in ws.iter_rows(min_row=4):
            for c in row:
                if isinstance(c.value, date):
                    c.number_format = "yyyy-mm-dd"
    wb.save(OUT / "sample_반입계획서.xlsx")
    print(f"sample_반입계획서.xlsx: {len(df)} Lot")


# ------------------------------------------------------------------ 계약 단가 (가상)
REGIONS = [("미주", "A"), ("중국", "B")]
RATES = [  # 지역, 항목코드, 설명, 통화, 계약단가
    ("미주", "OCEAN FREIGHT", "해상운임 (40HC당)", "USD", "220"),
    ("미주", "CHASSIS", "샤시운임", "USD", "85"),
    ("미주", "ORIGIN DOC", "선적지 서류 (B/L당)", "USD", "45"),
    ("미주", "PREPULL", "프리풀", "USD", "140"),
    ("미주", "TRANSPORTATION", "선적지 내륙운송", "USD", "470"),
    ("미주", "EBS", "긴급 유류할증료", "USD", "130"),
    ("미주", "THC", "터미널 조작비", "KRW", "205000"),
    ("미주", "CLEANING", "컨테이너 세척비", "KRW", "45000"),
    ("미주", "DOC FEE", "서류 발급비 (B/L당)", "KRW", "45000"),
    ("미주", "WHARFAGE", "부두 사용료", "KRW", "9800"),
    ("중국", "OCEAN FREIGHT", "해상운임 (도착항별)", "USD", "180,550,900"),
    ("중국", "LSS", "저유황 할증료", "USD", "380"),
    ("중국", "TRANSPORTATION", "선적지 픽업 (청도)", "USD", "850"),
    ("중국", "THC", "터미널 조작비", "KRW", "205000"),
    ("중국", "CLEANING", "컨테이너 세척비", "KRW", "45000"),
    ("중국", "DOC FEE", "서류 발급비 (B/L당)", "KRW", "45000"),
    ("중국", "WHARFAGE", "부두 사용료", "KRW", "9800"),
]
ROUTES = [  # 도착항, 노선, 운송방식, 청구단가, 기본 트러킹, 안전운임
    ("BUSAN", "부산항 → 샘플공장 (철송)", "철송", 682_000, 565_000, 117_000),
    ("BUSAN", "부산항 → 샘플공장 (육송)", "육송", 765_000, 565_000, 200_000),
    ("PYEONGTAEK", "평택항 → 샘플공장 (육송)", "육송", 385_000, 385_000, 0),
    ("INCHEON", "인천항 → 샘플공장 (육송)", "육송", 292_000, 292_000, 0),
]


def write_contract() -> None:
    with pd.ExcelWriter(OUT / "sample_계약단가.xlsx", engine="openpyxl") as xw:
        pd.DataFrame(REGIONS, columns=["지역", "Lot 접두어"]).to_excel(xw, sheet_name="지역", index=False)
        pd.DataFrame(RATES, columns=["지역", "항목코드", "항목 설명", "통화", "계약단가"]).to_excel(
            xw, sheet_name="운임단가", index=False)
        pd.DataFrame(ROUTES, columns=["도착항", "노선", "운송방식", "청구단가(대당)", "기본 트러킹(대당)",
                                      "안전운임(대당)"]).to_excel(xw, sheet_name="트러킹", index=False)
    print("sample_계약단가.xlsx")


# ------------------------------------------------------------------ 인보이스
irng = np.random.default_rng(11)  # 인보이스 전용 난수 (반입계획서 Lot에 영향 없음)


def exrate(d: date) -> float:
    days = (d - date(2026, 1, 1)).days
    return round(1_400 + 35 * np.sin(days / 45) + (days % 7) * 0.9, 1)


def build_invoice(lot: pd.Series) -> dict:
    """Lot 하나의 인보이스 내용 (줄 목록 + 머리 정보)."""
    n = max(1, round(lot["중량"] / 22_500))
    ex = exrate(lot["입항일"])
    lines = []  # (name, per, qty, cur, rate)

    if lot["공급사"] == "A사":
        pol, pod, inco = "TACOMA, WA, USA / US", "BUSAN, SOUTH KOREA / KR", "FCA"
        lines += [("OCEAN FREIGHT", "40HC", n, "USD", 220), ("CHASSIS CHARGE", "40HC", n, "USD", 85),
                  ("DOCUMENT FEE AT ORIGIN PORT", "HBL", 1, "USD", 45), ("PREPULL CHARGE", "40HC", n, "USD", 140),
                  ("TRANSPORTATION CHARGE", "40HC", n, "USD", 470)]
        if irng.random() < 0.3:
            lines.append(("EMERGENCY BUNKER SURCHARGE", "40HC", n, "USD", 130))
        truck = 682_000 if irng.random() < 0.8 else 765_000
    else:
        origin = "QINGDAO" if irng.random() < 0.3 else "SHANGHAI"
        port = "BUSAN" if origin == "QINGDAO" else str(irng.choice(["BUSAN", "PYEONGTAEK", "INCHEON"], p=[.5, .25, .25]))
        pol, pod, inco = f"{origin}, CHINA / CN", f"{port}, KOREA, REPUBLIC OF / KR", "FOB"
        of = {"BUSAN": 180, "PYEONGTAEK": 550, "INCHEON": 900}[port]
        lines += [("OCEAN FREIGHT", "40HC", n, "USD", of), ("Low Sulfur Fuel Charge", "40HC", n, "USD", 380)]
        if origin == "QINGDAO":
            lines.append(("TRANSPORTATION CHARGE (ORIGIN PICKUP)", "40HC", n, "USD", 850))
        truck = {"BUSAN": 765_000 if irng.random() < 0.7 else 682_000, "PYEONGTAEK": 385_000, "INCHEON": 292_000}[port]

    lines += [("CONTAINER CLEANING FEE", "40HC", n, "KRW", 45_000), ("DOCUMENT FEE", "HBL", 1, "KRW", 45_000),
              ("TERMINAL HANDLING CHARGE", "40HC", n, "KRW", 205_000), ("TRUCKING CHARGE", "40HC", n, "KRW", truck)]
    wharf = [("WHARFAGE", "40HC", n, "KRW", 9_800)]
    return {"ref": lot["Lot"], "bl": lot["B/L"] or "SMPL-NA", "on_board": lot["선적일"], "arrival": lot["입항일"],
            "pol": pol, "pod": pod, "inco": inco, "n": n, "ex": ex, "lines": lines, "wharf": wharf,
            "issue": lot["배차"] - timedelta(days=2), "total_adjust": 0}


def _amounts(cur, qty, rate, ex):
    if cur == "KRW":
        return 0, qty * rate, qty * rate
    usd = qty * rate
    krw = int(round(usd * ex))
    return usd, krw, krw


def draw_invoice(c: canvas.Canvas, inv: dict) -> None:
    W, H = A4
    f = lambda x: f"{x:,.0f}" if float(x).is_integer() else f"{x:,.1f}"
    c.setFont("Helvetica-Bold", 16)
    c.drawCentredString(W / 2, H - 60, "SAMPLE FREIGHT INVOICE")
    c.setFont("Helvetica", 8)
    c.drawCentredString(W / 2, H - 74, "FICTITIOUS DATA - FOR PORTFOLIO DEMO ONLY")
    c.setFont("Helvetica", 8.5)
    c.drawString(40, H - 100, "FROM  SAMPLE FORWARDER (FICTITIOUS)")
    c.drawString(40, H - 113, "INVOICE TO  SAMPLE MFG CO., LTD. (FICTITIOUS)")
    c.drawString(330, H - 100, f"ISSUE DATE {inv['issue']:%Y-%m-%d}")
    c.drawString(330, H - 113, "BIZ MODE Sea BOUND Import Page 1/1")

    y = H - 145
    head = [
        [("B/L No.", 40), (inv["bl"], 100), ("MB/L No.", 250), (f"SMPLMBL{inv['ref'][:3]}", 320)],
        [("ON-BOARD", 40), (f"{inv['on_board']:%Y-%m-%d}", 100), ("ARRIVAL", 250), (f"{inv['arrival']:%Y-%m-%d}", 320),
         ("REF NO.", 430), (inv["ref"], 475)],
        [("POL", 40), (inv["pol"], 100), ("INCOTERMS", 250), (inv["inco"], 320), ("ITEM", 430), ("PAPER BOARD", 475)],
        [("POD", 40), (inv["pod"], 100), ("VESSEL/FLIGHT", 250), ("SAMPLE VESSEL 001W", 320),
         ("CONTAINER", 420), (f"FCL 40HC x {inv['n']}", 480)],
    ]
    c.setFont("Helvetica", 8)
    for row in head:
        for text, x in row:
            c.drawString(x, y, text)
        y -= 14
    c.rect(35, y + 6, W - 70, 62, stroke=1, fill=0)

    # 열 위치: 왼쪽 정렬(L) 또는 오른쪽 끝(R) 좌표
    cols = [("L", 40), ("L", 205), ("L", 218), ("R", 268), ("L", 276), ("R", 335), ("R", 382),
            ("R", 425), ("R", 482), ("R", 507), ("R", 560)]

    def put(text, col):
        side, x = col
        (c.drawString if side == "L" else c.drawRightString)(x, y, text)
    hdr = ["FREIGHT & CHARGE", "P", "PER", "WT/QTY", "CURR", "RATE", "EX.RATE", "AMT(T)", "AMT(L)", "VAT", "TOTAL(KRW)"]
    y -= 18
    c.setFont("Helvetica-Bold", 7.5)
    for t, col in zip(hdr, cols):
        put(t, col)
    c.line(35, y - 4, W - 35, y - 4)
    c.setFont("Helvetica", 7.5)

    def draw_lines(lines, prepaid=""):
        nonlocal y
        usd_sum = krw_sum = 0
        for name, per, qty, cur, rate in lines:
            usd, krw, tot = _amounts(cur, qty, rate, inv["ex"])
            usd_sum += usd
            krw_sum += tot
            y -= 13
            vals = [name, prepaid, per, f"{qty}", cur, f(rate), f(inv["ex"] if cur != "KRW" else 1), f(usd), f(krw), "0", f(tot)]
            for t, col in zip(vals, cols):
                put(t, col)
        y -= 14
        c.setFont("Helvetica-Bold", 7.5)
        put("SUB TOTAL", cols[2])
        put(f(usd_sum), cols[7])
        put(f(krw_sum), cols[8])
        put("0", cols[9])
        put(f(krw_sum), cols[10])
        c.setFont("Helvetica", 7.5)
        y -= 6
        return usd_sum, krw_sum

    u1, k1 = draw_lines(inv["lines"])
    u2, k2 = draw_lines(inv["wharf"], prepaid="P")
    grand = k1 + k2 + inv["total_adjust"]
    y -= 20
    c.setFont("Helvetica-Bold", 9)
    put("GRAND TOTAL", cols[2])
    put(f(grand), cols[8])
    put("0", cols[9])
    put(f(grand), cols[10])
    c.setFont("Helvetica", 8)
    c.drawString(40, 60, "This document is generated with random numbers for demonstration. Not a real invoice.")
    c.showPage()


def make_invoices(lots: pd.DataFrame) -> None:
    target = lots[lots["공급사"].isin(["A사", "B사"]) &
                  lots["배차"].map(lambda d: isinstance(d, date) and d.strftime("%Y-%m") in INVOICE_MONTHS)]
    invs = [build_invoice(r) for _, r in target.sort_values("배차").iterrows()]

    # ---- 실무에서 생기는 예외를 일부러 넣는다 (화면 시연용)
    nov_a = [i for i in invs if i["ref"].startswith("A") and i["issue"].month in (10, 11) and i["issue"].month == 11]
    oct_b = [i for i in invs if i["ref"].startswith("B") and i["issue"].month == 10]
    nov_b = [i for i in invs if i["ref"].startswith("B") and i["issue"].month == 11]
    # 1) 단가 불일치: 샤시운임을 계약(85)보다 높게 청구
    nov_a[0]["lines"] = [(n, p, q, c, 95 if n == "CHASSIS CHARGE" else r) for n, p, q, c, r in nov_a[0]["lines"]]
    # 2) 신규 항목: 계약에 없는 항목 청구
    oct_b[0]["lines"].insert(-1, ("PORT SECURITY CHARGE", "40HC", oct_b[0]["n"], "KRW", 15_000))
    # 3) 총액 불일치: 인보이스에 찍힌 합계가 항목 합계와 다름
    nov_a[1]["total_adjust"] = 50_000
    # 4) 노선표에 없는 트러킹 단가
    nov_b[0]["lines"] = [(n, p, q, c, 812_000 if n == "TRUCKING CHARGE" else r) for n, p, q, c, r in nov_b[0]["lines"]]
    # 5) 반입계획서에 없는 Lot (샘플 항공·특송 건 등)
    extra = build_invoice(pd.Series({"공급사": "A사", "Lot": "A26-990-SMPL", "중량": 1_200, "B/L": "SMPLA2699001",
                                     "선적일": date(2026, 10, 20), "입항일": date(2026, 11, 6), "배차": date(2026, 11, 12)}))
    invs.append(extra)

    for ym in INVOICE_MONTHS:
        month_invs = [i for i in invs if (i["issue"] + timedelta(days=2)).strftime("%Y-%m") == ym]
        path = OUT / "invoices" / f"sample_invoices_{ym}.pdf"
        c = canvas.Canvas(str(path), pagesize=A4)
        c.setTitle(f"SAMPLE freight invoices {ym} (fictitious)")
        for i in month_invs:
            draw_invoice(c, i)
        c.save()
        print(f"{path.name}: {len(month_invs)}장")


if __name__ == "__main__":
    (OUT / "invoices").mkdir(exist_ok=True)
    lots = make_lots()
    write_plan(lots)
    write_contract()
    make_invoices(lots)
