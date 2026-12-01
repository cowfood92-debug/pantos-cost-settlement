import pandas as pd
import pytest
from datetime import date

from core.invoice import ChargeLine, Invoice
from core.rates import Contract, Route
from core.settle import classify, monthly, settle

CONTRACT = Contract(
    regions={"미주": ["A"], "중국": ["B"]},
    rates={("미주", "OCEAN FREIGHT"): ("USD", [220.0]), ("미주", "CHASSIS"): ("USD", [85.0]),
           ("미주", "THC"): ("KRW", [205000.0]), ("중국", "OCEAN FREIGHT"): ("USD", [180.0, 550.0, 900.0])},
    routes=[Route("BUSAN", "부산 철송", "철송", 682000, 565000, 117000)],
)
PLAN = pd.DataFrame([{"공급사": "A사", "Lot": "A26-001-500", "선적일": date(2026, 9, 1), "입항일": date(2026, 9, 20),
                      "공장입고": date(2026, 10, 2), "통관": date(2026, 9, 30), "ROLL": 50, "kg": 45000.0,
                      "SQM": 130000.0, "외화물품대": 70000.0, "발주월": "7월", "key": "A26001500"}])


def line(name, cur, qty, rate, ex=1400.0):
    fc = qty * rate if cur != "KRW" else 0
    krw = fc * ex if cur != "KRW" else qty * rate
    return ChargeLine(name, "40HC", qty, cur, rate, ex if cur != "KRW" else 1, fc, krw, krw)


def invoice(lines, grand=None, ref="A26-001-500"):
    inv = Invoice(ref=ref, pod="BUSAN, SOUTH KOREA / KR", containers=2, lines=lines)
    inv.grand_total = inv.lines_total if grand is None else grand
    return inv


def test_classify():
    assert classify("DOCUMENT FEE AT ORIGIN PORT")[0] == "ORIGIN DOC"
    assert classify("DOCUMENT FEE")[0] == "DOC FEE"
    assert classify("Low Sulfur Fuel Charge")[0] == "LSS"
    assert classify("PORT SECURITY CHARGE") is None


def test_clean_invoice_amounts_and_route():
    inv = invoice([line("OCEAN FREIGHT", "USD", 2, 220), line("TERMINAL HANDLING CHARGE", "KRW", 2, 205000),
                   line("TRUCKING CHARGE", "KRW", 2, 682000)])
    res = settle([inv], PLAN, CONTRACT)
    r = res.rows.iloc[0]
    assert res.issues == [] and r["검증"] == "정상"
    assert r["외화 합계"] == 440 and r["환율"] == 1400 and r["해상 원화"] == 616000
    assert r["운송방식"] == "철송" and r["안전운임(대당)"] == 117000
    assert r["총계"] == 616000 + 410000 + 1364000 and r["대당 평균"] == r["총계"] / 2
    assert r["공장입고월"] == "2026-10" and r["통관월"] == "2026-09"


@pytest.mark.parametrize("lines,grand,kind", [
    ([line("CHASSIS CHARGE", "USD", 2, 95)], None, "단가 불일치"),
    ([line("PORT SECURITY CHARGE", "KRW", 2, 15000)], None, "신규 항목"),
    ([line("TRUCKING CHARGE", "KRW", 2, 812000)], None, "트러킹 단가"),
    ([line("OCEAN FREIGHT", "USD", 2, 220)], 999_999, "총액 불일치"),
])
def test_issues_detected(lines, grand, kind):
    res = settle([invoice(lines, grand)], PLAN, CONTRACT)
    assert kind in [i.kind for i in res.issues]


def test_unmatched_lot_goes_to_undecided_month():
    res = settle([invoice([line("OCEAN FREIGHT", "USD", 1, 220)], ref="A26-990-SMPL")], PLAN, CONTRACT)
    assert "매칭 실패" in [i.kind for i in res.issues]
    assert monthly(res.rows).iloc[0]["월"] == "미정"
