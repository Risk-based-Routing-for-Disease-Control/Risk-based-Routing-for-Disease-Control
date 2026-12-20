import requests
import pandas as pd
import time

SERVICE_KEY = "여기에_발급받은_서비스키"
BASE_URL = "http://safemap.go.kr/openapi2/IF_0099"

all_rows = []

page_no = 1
num_of_rows = 100

while True:
    params = {
        "serviceKey": SERVICE_KEY,
        "pageNo": page_no,
        "numOfRows": num_of_rows,
        "returnType": "json"
    }

    response = requests.get(BASE_URL, params=params)
    data = response.json()

    header = data.get("header", {})
    body = data.get("body", {})

    if header.get("resultCode") != "00":
        print("API 오류:", header)
        break

    items = body.get("items", {})
    total_count = int(body.get("totalCount", 0))

    # items 구조가 list인지 dict인지 API 응답에 따라 다를 수 있음
    item_list = items.get("item", [])

    if isinstance(item_list, dict):
        item_list = [item_list]

    if not item_list:
        break

    all_rows.extend(item_list)

    print(f"{page_no}페이지 수집 완료 / 누적 {len(all_rows)}개")

    if len(all_rows) >= total_count:
        break

    page_no += 1
    time.sleep(0.2)

df = pd.DataFrame(all_rows)

columns = [
    "objt_id",
    "manage_no",
    "hbtt_nm",
    "examin_yy",
    "examin_mm",
    "population",
    "x",
    "y"
]

df = df[columns]

df.to_csv("migratory_bird_habitat.csv", index=False, encoding="utf-8-sig")

print("CSV 저장 완료:", len(df), "건")