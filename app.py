"""판토스 물류비 정산 자동화.

실행:  streamlit run app.py
"""
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core.export import to_excel
from core.invoice import parse_pdfs
from core.plan import load_plan
from core.rates import load_contract
from core.settle import monthly, settle
from core.ui import BLUE, INK_2, ORANGE, STATUS, style, won

SAMPLE = Path(__file__).parent / "sample_data"

st.set_page_config(page_title="판토스 물류비 정산 자동화", page_icon="🚢", layout="wide")
st.title("판토스 물류비 정산 자동화")
st.caption("판토스 운임 인보이스(PDF)와 반입계획서(엑셀)를 맞춰서 Lot별 운송비를 정리하고 계약 단가와 다른 청구를 찾습니다. "
           "화면의 데이터는 모두 가상 샘플입니다.")


@st.cache_data(show_spinner="인보이스를 읽는 중…")
def run(pdfs: tuple, plan_bytes: bytes | None, contract_bytes: bytes | None, mtime: float):
    from io import BytesIO
    plan = load_plan(BytesIO(plan_bytes) if plan_bytes else SAMPLE / "sample_반입계획서.xlsx")
    contract = load_contract(BytesIO(contract_bytes) if contract_bytes else SAMPLE / "sample_계약단가.xlsx")
    return settle(parse_pdfs(list(pdfs)), plan, contract)


# ---------------- 사이드바 ----------------
with st.sidebar:
    st.header("이번 달 정산 파일")
    up_plan = st.file_uploader("① 반입계획서 (엑셀)", type=["xlsx"])
    up_pdfs = st.file_uploader("② 판토스 인보이스 (PDF, 여러 개)", type=["pdf"], accept_multiple_files=True)
    up_rate = st.file_uploader("③ 계약 단가표 (선택)", type=["xlsx"],
                               help="지역, 운임단가, 트러킹 시트가 있는 엑셀입니다. 비워 두면 샘플 단가표를 씁니다. 양식은 sample_계약단가.xlsx와 같습니다.")
    using_sample = not up_pdfs
    if using_sample:
        st.info("샘플 데이터로 표시 중입니다. 가상 인보이스 2개월분입니다.")
    by = st.radio("집계 기준", ["공장입고월", "통관월"], horizontal=True,
                  help="공장입고월은 반입계획서의 '배차'일 기준입니다.")

if using_sample:
    pdfs = tuple((p.name, p.read_bytes()) for p in sorted((SAMPLE / "invoices").glob("*.pdf")))
else:
    pdfs = tuple((f.name, f.getvalue()) for f in up_pdfs)
mtime = max(p.stat().st_mtime for p in SAMPLE.rglob("sample_*"))
try:
    res = run(pdfs, up_plan.getvalue() if up_plan else None, up_rate.getvalue() if up_rate else None, mtime)
except ValueError as e:
    st.error(str(e))
    st.stop()
rows, issues = res.rows, res.issues_df()
if rows.empty:
    st.warning("인보이스에서 REF NO.(Lot)를 찾지 못했습니다. 판토스 인보이스 PDF인지 확인해 주세요.")
    st.stop()

months = monthly(rows, by)
labels = list(months["월"])
default = [m for m in labels if m != "미정"][-1] if any(m != "미정" for m in labels) else labels[0]
sel = st.segmented_control("정산월", labels, default=default) or default
cur = rows[rows[by] == sel]
undecided = rows[rows[by] == "미정"]
if len(undecided) and sel != "미정":
    st.warning(f"{STATUS['주의']['icon']} {by}을 정할 수 없는 Lot {len(undecided)}건이 있습니다 "
               f"({', '.join(undecided['Lot'])}). 정산월에서 '미정'을 눌러 확인하세요.")
m = months.set_index("월").loc[sel]

# ---------------- 요약 ----------------
k1, k2, k3, k4 = st.columns(4)
k1.metric("오더 (Lot)", f"{len(cur)}건")
k2.metric("컨테이너", f"{int(m['컨테이너'])}대")
k3.metric("운송 톤수", f"{m['톤']:,.1f}톤")
k4.metric("운송비 합계", won(m["총계"]))

# ---------------- 검증 결과 ----------------
cur_issues = issues[issues["Lot"].isin(cur["Lot"])]
n_err = (cur_issues["구분"] == "오류").sum()
n_chk = (cur_issues["구분"] == "확인").sum()
st.subheader("검증 결과")
if cur_issues.empty:
    st.success(f"{STATUS['정상']['icon']} {sel} 인보이스 {len(cur)}건 모두 계약 단가와 총액이 맞습니다.")
else:
    st.markdown(f"{STATUS['긴급']['icon']} 오류 {n_err}건 &nbsp; {STATUS['주의']['icon']} 확인 {n_chk}건 &nbsp; "
                f"{STATUS['정상']['icon']} 정상 {(cur['검증'] == '정상').sum()} Lot")
    view = cur_issues.assign(구분=cur_issues["구분"].map({"오류": "🔴 오류", "확인": "🟡 확인"}))
    st.dataframe(view, hide_index=True, width="stretch",
                 column_config={"내용": st.column_config.TextColumn(width="large")})

# ---------------- Lot별 운송비 ----------------
st.subheader(f"Lot별 운송비 ({sel})")
fig = go.Figure()
order = cur.sort_values("총계")
for col, name, color in (("해상 원화", "해상운임(원화 환산)", BLUE), ("국내 합계", "국내운송", ORANGE)):
    fig.add_bar(y=order["Lot"], x=order[col], name=name, orientation="h", marker=dict(color=color),
                customdata=order[["컨테이너", "운송방식"]].values,
                hovertemplate="%{y}<br>" + name + " %{x:,.0f}원<br>컨테이너 %{customdata[0]}대 (%{customdata[1]})"
                              "<extra></extra>")
style(fig, height=max(320, 26 * len(order) + 80))
fig.update_layout(barmode="stack", legend=dict(traceorder="normal"))
fig.update_traces(marker_line=dict(color="#ffffff", width=1))
fig.update_xaxes(title="원", showgrid=True, gridcolor="#eeeeee", tickformat=",")
fig.update_yaxes(tickformat=None)
st.plotly_chart(fig, width="stretch")

show = ["검증", "Lot", "공급사", "공장입고", "통관", "도착항", "kg", "컨테이너", "외화 합계", "환율", "해상 원화",
        "운송방식", "트러킹 합계", "국내 합계", "총계", "대당 평균", "원/kg"]
tbl = cur[show].assign(검증=cur["검증"].map({"정상": "🟢 정상", "확인": "🟡 확인", "오류": "🔴 오류"}))
st.dataframe(tbl, hide_index=True, width="stretch", column_config={
    **{c: st.column_config.NumberColumn(format="localized")
       for c in ("kg", "해상 원화", "트러킹 합계", "국내 합계", "총계", "대당 평균")},
    "외화 합계": st.column_config.NumberColumn("외화 합계($)", format="%.2f"),
    "환율": st.column_config.NumberColumn(format="%.1f"),
    "원/kg": st.column_config.NumberColumn(format="%.1f"),
})

# ---------------- 월별 추이 ----------------
st.subheader(f"월별 운송비 ({by} 기준)")
mm = months[months["월"] != "미정"]
f2 = go.Figure()
f2.add_bar(x=mm["월"], y=mm["해상운임(원화)"] / 1e6, name="해상운임", marker=dict(color=BLUE, cornerradius=4),
           hovertemplate="%{x}<br>해상운임 %{y:,.1f}백만원<extra></extra>")
f2.add_bar(x=mm["월"], y=mm["국내운송"] / 1e6, name="국내운송", marker=dict(color=ORANGE, cornerradius=4),
           hovertemplate="%{x}<br>국내운송 %{y:,.1f}백만원<extra></extra>")
for _, r in mm.iterrows():
    f2.add_annotation(x=r["월"], y=r["총계"] / 1e6, text=f"대당 {r['대당 평균'] / 1e4:,.0f}만원", showarrow=False,
                      yshift=10, font=dict(size=11, color=INK_2))
style(f2, height=300, y_title="백만원")
f2.update_layout(barmode="stack", bargap=0.5, legend=dict(traceorder="normal"))
f2.update_xaxes(type="category")
st.plotly_chart(f2, width="stretch")
with st.expander("월별 요약표"):
    st.dataframe(months, hide_index=True, width="stretch", column_config={
        **{c: st.column_config.NumberColumn(format="localized")
           for c in ("해상운임(원화)", "국내운송", "총계", "톤당 비용", "대당 평균")},
        "톤": st.column_config.NumberColumn(format="%.1f")})

# ---------------- 다운로드 ----------------
st.download_button("정산 엑셀 다운로드 (월별 수입 운송비와 검증 리포트)",
                   to_excel(rows, months, issues, by), file_name="판토스_물류비정산.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary")
