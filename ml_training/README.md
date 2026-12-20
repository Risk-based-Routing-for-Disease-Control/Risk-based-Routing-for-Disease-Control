# HPAI 농장 위험도 예측: 모델 학습·실험

농장별 HPAI 감염 위험도 예측 모델을 고르기 위해 Databricks에서 실행한 학습 실험 노트북과 결과 요약입니다.
최종 모델로 배치 추론하는 노트북은 `databricks` 브랜치의 `05_MLforJob/`에, 공개용 정리본은 `ml-public-backup` 브랜치의 `ml_backup/`에 있습니다.

## 폴더 구조

```text
ml_training/
├─ 01_automl/
│  ├─ hpai_automl_training_v1.ipynb            Databricks AutoML 1차 실험
│  └─ hpai_automl_training_pr_auc_v2.ipynb     AutoML trial을 validation PR-AUC로 다시 고르는 버전
├─ 02_lightgbm/
│  ├─ lgbm_optuna_radius_window_danger_recall.ipynb   LightGBM + Optuna, danger_recall 기준
│  └─ lgbm_optuna_radius_window_pr_auc.ipynb          LightGBM + Optuna, PR-AUC 기준
└─ 03_evaluation/
   └─ ml_results_summary.csv                   기준별 상위 실험 결과 (LightGBM, XGBoost)
```

## 실험 흐름

1. **입력 데이터**: Gold 계층의 `dt4_team1_databricks.gold.ml_dataset_radius_*` 테이블. 농장·기준일 단위이고 target은 `label_infected`입니다.
2. **피처 선택**: `farm_id`, `reference_date`는 키라서 뺐습니다. `duck/goose 7d`, `bird_distance_sum_*`, `species_count_*`, `dominant_species_*`도 학습에서 제외했습니다. 7일 철새 피처는 `bird_obs_count_7d`만 씁니다.
3. **분할**: 기준일 순서대로 train / validate / test를 나눕니다(시간 기준 분할).
4. **AutoML (01)**: Databricks AutoML 분류로 기준선을 잡았습니다. AutoML의 `primary_metric`은 PR-AUC를 지원하지 않아서, v2는 `roc_auc`로 실행한 뒤 trial들을 validation PR-AUC로 다시 평가해 고릅니다.
5. **LightGBM + Optuna (02)**: 반경 6개(`1km`, `3km`, `5km`, `7km`, `10km`, `all`) × 기간 3개(`7d_only`, `30d_only`, `7d_plus_30d`) = 18개 실험이고, 실험마다 Optuna 50 trial을 돌립니다. MLflow nested run으로 기록하고 SHAP과 Permutation Importance를 함께 계산합니다.
   - `danger_recall` 버전: 목표 지표가 Recall@Top 20%(실제 감염 농장 중 상위 20% 위험군에 든 비율)입니다.
   - `pr_auc` 버전: 목표 지표가 PR-AUC이고, 동점이면 danger_recall로 가립니다.
6. **결과 비교 (03)**: 기준별 상위 3개 실험을 정리했습니다.

## 주요 결과 (LightGBM, final test)

| 기준 | 순위 | 실험 | Recall@Top20% | PR-AUC |
|---|---|---|---|---|
| danger_recall | 1 | `all_7d_plus_30d` | 0.693 | 0.099 |
| danger_recall | 2 | `10km_7d_plus_30d` | 0.640 | 0.095 |
| danger_recall | 3 | `7km_7d_plus_30d` | 0.600 | 0.094 |
| pr_auc | 1 | `all_7d_plus_30d` | 0.660 | 0.102 |
| pr_auc | 2 | `5km_7d_only` | 0.567 | 0.084 |
| pr_auc | 3 | `1km_7d_only` | 0.560 | 0.084 |

- 두 기준 모두 `all_7d_plus_30d`(전 반경, 7일+30일)가 1위입니다. 서비스 모델의 입력 피처 30개(`ml-public-backup/ml_backup/config/model_input_features.json`)가 이 구성입니다.
- SHAP과 Permutation Importance 모두 상위 피처는 `infected_farm_count_3km`, `flock_size`입니다.
- XGBoost 결과는 피처 조합 순위만 CSV에 있고 학습 코드는 이 폴더에 없습니다. 테스트 기간은 2024-12-19 ~ 2026-04-16(26,757행, 양성 540건)이고, 위 LightGBM 표와 데이터 구성이 같은지는 확인되지 않았으니 수치를 직접 비교하지 마세요.

## 참고

- 노트북은 출력을 지운 상태입니다. 실행하려면 Databricks 클러스터와 Unity Catalog 테이블 권한이 필요합니다.
- `danger_recall` 노트북은 처음 버전에서 두 가지를 고쳤습니다. Permutation scorer가 정의되지 않은 `danger_recall_score`를 불러서 `recall_at_k`로 바꿨고, `perm_df`와 `perm_*` 함수를 실험 함수 안으로 옮겼습니다. 결과 CSV는 고친 버전으로 실행한 결과입니다.
- 공개 저장소라서 결과 CSV에서 MLflow Run ID와 모델 URI 열을 지웠습니다.
