from core.invoice import normalize_lot, parse_page

PAGE = """SAMPLE FREIGHT INVOICE
B/L No. SMPLA2600001 MB/L No. X
ON-BOARD 2026-09-01 ARRIVAL 2026-09-20 REF NO. A26-001-500
POL TACOMA, WA, USA / US INCOTERMS FCA ITEM PAPER BOARD
POD BUSAN, SOUTH KOREA / KR VESSEL/FLIGHT SAMPLE 001W CONTAINER FCL 40HC x 2
FREIGHT & CHARGE P PER WT/QTY CURR RATE EX.RATE AMT(T) AMT(L) VAT TOTAL(KRW)
OCEAN FREIGHT 40HC 2 USD 220 1,400.0 440 616,000 0 616,000
Low Sulfur Fuel Charge 40HC 2 USD 380 1,400.0 760 1,064,000 0 1,064,000
TRANSPORTATION CHARGE (선적지 트럭비용) 40HC 2 USD 850 1,400.0 1,700 2,380,000 0 2,380,000
TRUCKING CHARGE 40HC 2 KRW 682,000 1 0 1,364,000 0 1,364,000
SUB TOTAL 2,900 5,424,000 0 5,424,000
WHARFAGE P 40HC 2 KRW 9,800 1 0 19,600 0 19,600
SUB TOTAL 0 19,600 0 19,600
GRAND TOTAL 5,443,600 0 5,443,600
"""


def test_parse_page_header_and_lines():
    head, lines, grand = parse_page(PAGE)
    assert head["ref"] == "A26-001-500" and head["containers"] == 2 and head["incoterms"] == "FCA"
    assert head["pod"].startswith("BUSAN")
    names = [l.name for l in lines]
    # 소문자나 한글 메모가 섞인 항목명과 P(선불) 표시가 있는 줄도 읽는다. SUB TOTAL 줄은 건너뛴다.
    assert names == ["OCEAN FREIGHT", "Low Sulfur Fuel Charge", "TRANSPORTATION CHARGE (선적지 트럭비용)",
                     "TRUCKING CHARGE", "WHARFAGE"]
    oc = lines[0]
    assert (oc.currency, oc.rate, oc.ex_rate, oc.amount_fc, oc.amount_krw) == ("USD", 220, 1400.0, 440, 616000)
    assert lines[3].amount_fc == 0 and lines[3].total_krw == 1_364_000
    assert grand == 5_443_600 == sum(l.total_krw for l in lines)


def test_normalize_lot_ignores_memo_and_symbols():
    assert normalize_lot("B26-008-500 (상하이)") == normalize_lot("B26-008-500") == "B26008500"
