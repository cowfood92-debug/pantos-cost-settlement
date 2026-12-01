"""정산 결과 엑셀: 월별 '○월 수입 운송비' 시트 + 월별 요약 + 검증 리포트."""
from __future__ import annotations

from datetime import date
from io import BytesIO

import pandas as pd

from core.settle import LOCAL_COLS, SEA_COLS

# (묶음 제목, [(열 이름, 형식)])  형식: t=글자, d=날짜, n=정수, f=소수, u=달러
GROUPS = [
    ("Lot 정보", [("Lot", "t"), ("공급사", "t"), ("선적일", "d"), ("입항일", "d"), ("공장입고", "d"), ("통관", "d"),
                ("도착항", "t"), ("ROLL", "n"), ("kg", "n"), ("SQM", "n"), ("외화물품대", "u"), ("컨테이너", "n")]),
    ("해상운임 (외화)", [(c, "u") for c in SEA_COLS] + [("외화 합계", "u"), ("환율", "f"), ("해상 원화", "n")]),
    ("국내운송 (원화)", [("운송방식", "t"), ("기본 트러킹(대당)", "n"), ("안전운임(대당)", "n"), ("트러킹 합계", "n")]
     + [(c, "n") for c in LOCAL_COLS] + [("국내 합계", "n")]),
    ("총계", [("총계", "n"), ("원/kg", "f"), ("원/SQM", "f"), ("대당 평균", "n")]),
    ("검증", [("인보이스 총액", "n"), ("검증", "t")]),
]
SUM_COLS = {"ROLL", "kg", "SQM", "외화물품대", "컨테이너", *SEA_COLS, "외화 합계", "해상 원화", "트러킹 합계",
            *LOCAL_COLS, "국내 합계", "총계", "인보이스 총액"}


def to_excel(rows: pd.DataFrame, monthly: pd.DataFrame, issues: pd.DataFrame, by: str = "공장입고월") -> bytes:
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="xlsxwriter") as xw:
        wb = xw.book
        F = {
            "title": wb.add_format({"bold": True, "font_size": 14}),
            "group": wb.add_format({"bold": True, "align": "center", "valign": "vcenter", "border": 1,
                                    "bg_color": "#D9E1F2"}),
            "head": wb.add_format({"bold": True, "align": "center", "valign": "vcenter", "border": 1,
                                   "bg_color": "#EEF3FB", "text_wrap": True}),
            "t": wb.add_format({"border": 1, "align": "center"}),
            "d": wb.add_format({"border": 1, "align": "center", "num_format": "yyyy-mm-dd"}),
            "n": wb.add_format({"border": 1, "num_format": "#,##0"}),
            "f": wb.add_format({"border": 1, "num_format": "#,##0.00"}),
            "u": wb.add_format({"border": 1, "num_format": "#,##0.00"}),
            "tot": wb.add_format({"bold": True, "border": 1, "bg_color": "#FFF2CC", "num_format": "#,##0"}),
            "tot_t": wb.add_format({"bold": True, "border": 1, "bg_color": "#FFF2CC", "align": "center"}),
            "err": wb.add_format({"border": 1, "align": "center", "font_color": "#C00000", "bold": True}),
        }
        cols = [c for _, g in GROUPS for c in g]
        for month, part in rows.groupby(by, sort=True):
            label = "공장입고 미정" if month == "미정" else f"{int(month[5:])}월 수입 운송비"
            ws = wb.add_worksheet(label[:31])
            ws.write(0, 0, f"판토스 {label} ({by[:-1]} 기준{'' if month == '미정' else ', ' + month})", F["title"])
            c0 = 0
            for gname, g in GROUPS:  # 2줄 머리글: 묶음 제목 / 열 이름
                if len(g) > 1:
                    ws.merge_range(2, c0, 2, c0 + len(g) - 1, gname, F["group"])
                else:
                    ws.write(2, c0, gname, F["group"])
                for i, (name, _) in enumerate(g):
                    ws.write(3, c0 + i, name, F["head"])
                c0 += len(g)
            ws.set_row(3, 30)
            r = 4
            for _, row in part.iterrows():
                for ci, (name, fmt) in enumerate(cols):
                    v = row.get(name)
                    if fmt == "d":
                        ws.write_datetime(r, ci, pd.Timestamp(v).to_pydatetime(), F["d"]) if isinstance(v, date) \
                            else ws.write(r, ci, "", F["t"])
                    elif fmt == "t":
                        ws.write(r, ci, "" if v is None else str(v), F["err"] if name == "검증" and v == "오류" else F["t"])
                    else:
                        ws.write_number(r, ci, float(v or 0), F[fmt])
                r += 1
            ws.write(r, 0, "총계", F["tot_t"])
            for ci, (name, _) in enumerate(cols[1:], start=1):
                if name in SUM_COLS:
                    col = chr(65 + ci) if ci < 26 else "A" + chr(65 + ci - 26)
                    ws.write_formula(r, ci, f"=SUM({col}5:{col}{r})", F["tot"])
                else:
                    ws.write(r, ci, "", F["tot"])
            ws.set_column(0, 0, 16)
            ws.set_column(1, len(cols) - 1, 12)
            ws.freeze_panes(4, 1)

        monthly.to_excel(xw, sheet_name="월별_요약", index=False)
        xw.sheets["월별_요약"].set_column(0, len(monthly.columns), 14)
        issues.to_excel(xw, sheet_name="검증_리포트", index=False)
        ws = xw.sheets["검증_리포트"]
        ws.set_column(0, 2, 14)
        ws.set_column(3, 3, 90)
    return buf.getvalue()
