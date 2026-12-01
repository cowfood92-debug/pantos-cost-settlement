# 판토스 물류비 정산 자동화

판토스가 Lot마다 보내는 운임 인보이스(PDF)를 반입계획서와 맞춰서 월별 운송비 엑셀로 정리하는 앱입니다.
매달 손으로 하던 정산을 옮겼고 계약 단가와 다르게 청구된 항목도 같이 찾습니다.
실제 업무에 쓰면서 매달 2~3시간 걸리던 정산 검증이 20분 정도로 줄었습니다.

데이터는 모두 가상 샘플입니다. 실제 계약 단가나 인보이스는 들어 있지 않습니다.

바로 써 보기: https://pyo-pantos-settlement.streamlit.app

## 하는 일
- 인보이스 PDF 여러 장을 한 번에 읽어서 Lot 번호와 운임 항목, 총액을 가져옵니다.
- Lot 번호로 반입계획서에서 선적일과 입항일, 공장입고일(배차)을 찾습니다.
- 공장입고월이나 통관월 기준으로 해상운임과 국내운송비를 나눠 엑셀로 만듭니다.
- 아래 경우는 따로 표시합니다.
  - 계약 단가와 다른 청구
  - 단가표에 없는 항목
  - 항목 합계와 인보이스 총액이 다른 경우
  - 노선표에 없는 트러킹 단가
  - 반입계획서에 없는 Lot

계약 단가는 `계약단가.xlsx`에 따로 둡니다. 분기마다 단가가 바뀌면 이 파일만 고치면 됩니다.

![판토스 물류비 정산 자동화](docs/images/settlement.png)

## 실행
```bash
pip install -r requirements.txt
streamlit run app.py
```
파일을 올리지 않으면 샘플 데이터로 실행됩니다. 계산 규칙과 파일 양식은 [상세 설명](docs/상세설명.md)에 있습니다.

수입 현황과 부가세 도구는 별도 저장소에 있습니다: [scm-automation-toolkit](https://github.com/cowfood92-debug/scm-automation-toolkit)

Python과 Streamlit으로 만들었고 PDF는 pdfplumber로 읽습니다.
