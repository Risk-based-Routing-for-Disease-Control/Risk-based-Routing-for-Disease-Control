# BIRD: 철새 위치추적·도래지 데이터

농장별 철새 노출 피처(`bird_obs_count_*`, `duck/goose_obs_count_*`, `farm_bird_nearest_dist_km`, `within_migratory_bird_site_10km`)의 원천이 되는 철새 데이터를 수집하고 전처리한 코드입니다.
여기서 만든 결과는 Databricks `01_bronze_ingest_birds`, `03_gold_create_bird_features`, `03_gold_create_bird_habitat` 노트북이 사용합니다.

## 폴더 구조

```text
BIRD/
├─ crawl_bird_recv_features/
│  ├─ crawl_bird_recv_features.py      철새 위치추적(발신기) 데이터 수집·가공
│  ├─ recv_ids_all.json                수집 대상 발신기 ID 2,050개
│  └─ bird_recv_outputs/               산출물 (요약 CSV 3개만 포함)
├─ crawl_bird_habitat/
│  └─ crawl_bird_habitat.py            철새 도래지 정보 수집
├─ notebooks/
│  ├─ bird_data_preprocessing_eda_v2.ipynb   산출물 통합, 타입 변환, 플래그, 결측치 처리
│  └─ bird_tracking_pre_merge_eda.ipynb      농장 데이터와 결합하기 전 EDA
└─ requirements.txt
```

## 데이터 출처

| 데이터 | 출처 | 수집 방식 |
|---|---|---|
| 철새 위치추적 | 국립생물자원관 철새 위치추적 지도 (`species.nibr.go.kr/bird`) | 발신기(`recv_id`)마다 위치 기록 요청 |
| 철새 도래지 | 생활안전지도 OpenAPI `IF_0099` (`safemap.go.kr`) | 페이지 단위 조회, 서비스키 필요 |

## 실행

```bash
pip install -r requirements.txt requests

# 1) 철새 위치추적: recv_ids_all.json이 있는 폴더에서 실행 (요청 간 0.5초 대기)
cd crawl_bird_recv_features
python crawl_bird_recv_features.py

# 2) 철새 도래지: 스크립트의 SERVICE_KEY에 발급받은 키를 넣은 뒤 실행
#    키는 커밋하지 마세요. 결과는 migratory_bird_habitat.csv로 저장됩니다.
cd ../crawl_bird_habitat
python crawl_bird_habitat.py
```

노트북은 `notebooks/` 폴더에서 실행합니다. 경로는 `..` 기준의 상대경로로 되어 있고, 전처리 결과는 `data_preprocessed/`에 저장됩니다(저장소에는 포함하지 않음).

## 산출물 (`bird_recv_outputs/`)

| 파일 | 단위 | 행 수 | 저장소 |
|---|---|---|---|
| `01_recv_feature_points.csv` | 관측점 | 652,308 | 제외 (97MB) |
| `02_recv_feature_segments.csv` | 연속 관측점 사이 이동 구간 (거리·속도) | - | 제외 (115MB) |
| `03_recv_feature_summary_by_recv.csv` | 발신기 | 2,050 | 포함 |
| `04_recv_feature_daily_summary.csv` | 발신기 × 일 | 213,124 | 포함 |
| `05_recv_feature_monthly_summary.csv` | 발신기 × 월 | 9,874 | 포함 |
| `06_recv_feature_points.geojson` | 관측점 (지도용) | - | 제외 (324MB) |
| `07_recv_feature_lines.geojson` | 이동 경로 (지도용) | - | 제외 (48MB) |
| `bird_tracking_analysis.csv` | 01~05를 합친 분석 테이블 | - | 제외 (321MB) |

- 제외한 파일은 GitHub 용량 제한(100MB)을 넘거나 스크립트로 다시 만들 수 있는 것들입니다. 필요하면 위 스크립트를 실행하거나 팀 Azure Blob Storage의 원본을 쓰세요.
- 시간은 모두 KST(`+09:00`)이고, 거리는 하버사인 공식으로 계산한 km입니다.
- 종 분포(발신기 기준): 청둥오리 858, 흰뺨검둥오리 401, 고방오리 299, 쇠기러기 101, 원앙 98, …
- `recv_id`는 `049A`, `0526`처럼 앞자리 0이나 문자가 있으므로 반드시 문자열로 읽어야 합니다.
