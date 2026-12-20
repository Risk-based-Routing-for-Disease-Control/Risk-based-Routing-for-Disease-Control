import json
import time
import math
from pathlib import Path

import requests
import pandas as pd


MAIN_URL = "https://species.nibr.go.kr/bird/home/geo/index.do"
FEATURE_URL = "https://species.nibr.go.kr/bird/home/geo/searchAjax.do?type=recv_feature"

INPUT_RECV_ID_FILE = "recv_ids_all.json"
OUTPUT_DIR = Path("bird_recv_outputs")
OUTPUT_DIR.mkdir(exist_ok=True)

DELAY_SECONDS = 0.5

headers = {
    "User-Agent": "Mozilla/5.0",
    "Referer": MAIN_URL,
    "Origin": "https://species.nibr.go.kr",
    "Content-Type": "application/json; charset=UTF-8",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "X-Requested-With": "XMLHttpRequest",
}


def haversine_km(lon1, lat1, lon2, lat2):
    r = 6371.0088

    lon1, lat1, lon2, lat2 = map(
        math.radians,
        [lon1, lat1, lon2, lat2]
    )

    dlon = lon2 - lon1
    dlat = lat2 - lat1

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    )

    c = 2 * math.asin(math.sqrt(a))
    return r * c


def load_recv_ids(path):
    with open(path, "r", encoding="utf-8") as f:
        recv_ids = json.load(f)

    recv_ids = [str(x).strip() for x in recv_ids if str(x).strip()]
    recv_ids = list(dict.fromkeys(recv_ids))

    return recv_ids


def fetch_recv_feature(session, recv_id):
    payload = {
        "recv_id": recv_id,
        "edit": False
    }

    res = session.post(
        FEATURE_URL,
        json=payload,
        headers=headers,
        timeout=30
    )

    res.raise_for_status()
    raw = res.json()

    meta = raw.get("meta", {})
    if meta.get("err") is True:
        raise ValueError(f"API error: {meta}")

    return raw


def parse_points(raw, fallback_recv_id):
    data = raw.get("data", {})

    features = data.get("features", [])
    coords = data.get("coords", [])
    info = data.get("info", {})

    recv_id = info.get("recv_id", fallback_recv_id)
    taxon_nm = info.get("taxon_nm")
    visitant_sno = info.get("visitant_sno")

    rows = []

    n = min(len(features), len(coords))

    for i in range(n):
        feature = features[i]
        coord = coords[i]

        if not feature or len(coord) < 2:
            continue

        observed_ms = feature[0]
        longitude = coord[0]
        latitude = coord[1]

        observed_at_utc = pd.to_datetime(observed_ms, unit="ms", utc=True)
        observed_at_kst = observed_at_utc.tz_convert("Asia/Seoul")

        rows.append({
            "recv_id": recv_id,
            "taxon_nm": taxon_nm,
            "visitant_sno": visitant_sno,
            "point_order": i + 1,
            "observed_timestamp_ms": observed_ms,
            "observed_at_utc": observed_at_utc,
            "observed_at_kst": observed_at_kst,
            "observed_date_kst": observed_at_kst.date(),
            "observed_year_kst": observed_at_kst.year,
            "observed_month_kst": observed_at_kst.month,
            "observed_year_month_kst": observed_at_kst.strftime("%Y-%m"),
            "longitude": longitude,
            "latitude": latitude,
            "feature_1": feature[1] if len(feature) > 1 else None,
            "feature_2": feature[2] if len(feature) > 2 else None,
        })

    return rows


def make_segments(points_df):
    if points_df.empty:
        return pd.DataFrame()

    segments = []

    points_df = points_df.sort_values(
        ["recv_id", "observed_at_kst", "point_order"]
    ).reset_index(drop=True)

    for recv_id, group in points_df.groupby("recv_id"):
        group = group.sort_values(["observed_at_kst", "point_order"]).reset_index(drop=True)

        for i in range(1, len(group)):
            prev = group.iloc[i - 1]
            curr = group.iloc[i]

            distance_km = haversine_km(
                prev["longitude"],
                prev["latitude"],
                curr["longitude"],
                curr["latitude"]
            )

            time_diff_hours = (
                curr["observed_at_kst"] - prev["observed_at_kst"]
            ).total_seconds() / 3600

            speed_kmh = None
            if time_diff_hours and time_diff_hours > 0:
                speed_kmh = distance_km / time_diff_hours

            segments.append({
                "recv_id": recv_id,
                "taxon_nm": curr["taxon_nm"],
                "visitant_sno": curr["visitant_sno"],
                "from_point_order": prev["point_order"],
                "to_point_order": curr["point_order"],
                "from_observed_at_kst": prev["observed_at_kst"],
                "to_observed_at_kst": curr["observed_at_kst"],
                "time_diff_hours": time_diff_hours,
                "from_longitude": prev["longitude"],
                "from_latitude": prev["latitude"],
                "to_longitude": curr["longitude"],
                "to_latitude": curr["latitude"],
                "distance_km": distance_km,
                "speed_kmh": speed_kmh,
                "to_date_kst": curr["observed_date_kst"],
                "to_year_month_kst": curr["observed_year_month_kst"],
            })

    return pd.DataFrame(segments)


def make_recv_summary(points_df, segments_df):
    if points_df.empty:
        return pd.DataFrame()

    point_summary = points_df.groupby("recv_id").agg(
        taxon_nm=("taxon_nm", "first"),
        visitant_sno=("visitant_sno", "first"),
        point_count=("recv_id", "count"),
        start_at_kst=("observed_at_kst", "min"),
        end_at_kst=("observed_at_kst", "max"),
        start_longitude=("longitude", "first"),
        start_latitude=("latitude", "first"),
        end_longitude=("longitude", "last"),
        end_latitude=("latitude", "last"),
        min_longitude=("longitude", "min"),
        max_longitude=("longitude", "max"),
        min_latitude=("latitude", "min"),
        max_latitude=("latitude", "max"),
    ).reset_index()

    if segments_df.empty:
        point_summary["segment_count"] = 0
        point_summary["total_distance_km"] = 0
        point_summary["avg_segment_distance_km"] = None
        point_summary["max_segment_distance_km"] = None
        point_summary["avg_speed_kmh"] = None
        point_summary["max_speed_kmh"] = None
        return point_summary

    segment_summary = segments_df.groupby("recv_id").agg(
        segment_count=("recv_id", "count"),
        total_distance_km=("distance_km", "sum"),
        avg_segment_distance_km=("distance_km", "mean"),
        max_segment_distance_km=("distance_km", "max"),
        avg_speed_kmh=("speed_kmh", "mean"),
        max_speed_kmh=("speed_kmh", "max"),
    ).reset_index()

    summary = point_summary.merge(segment_summary, on="recv_id", how="left")

    return summary


def make_daily_summary(points_df, segments_df):
    if points_df.empty:
        return pd.DataFrame()

    daily_points = points_df.groupby(
        ["recv_id", "taxon_nm", "observed_date_kst"]
    ).agg(
        point_count=("recv_id", "count"),
        first_observed_at_kst=("observed_at_kst", "min"),
        last_observed_at_kst=("observed_at_kst", "max"),
    ).reset_index()

    if segments_df.empty:
        daily_points["daily_distance_km"] = 0
        return daily_points

    daily_distance = segments_df.groupby(
        ["recv_id", "to_date_kst"]
    ).agg(
        daily_distance_km=("distance_km", "sum"),
        daily_avg_speed_kmh=("speed_kmh", "mean"),
        daily_max_speed_kmh=("speed_kmh", "max"),
    ).reset_index().rename(columns={"to_date_kst": "observed_date_kst"})

    daily = daily_points.merge(
        daily_distance,
        on=["recv_id", "observed_date_kst"],
        how="left"
    )

    daily["daily_distance_km"] = daily["daily_distance_km"].fillna(0)

    return daily


def make_monthly_summary(points_df, segments_df):
    if points_df.empty:
        return pd.DataFrame()

    monthly_points = points_df.groupby(
        ["recv_id", "taxon_nm", "observed_year_month_kst"]
    ).agg(
        point_count=("recv_id", "count"),
        first_observed_at_kst=("observed_at_kst", "min"),
        last_observed_at_kst=("observed_at_kst", "max"),
    ).reset_index()

    if segments_df.empty:
        monthly_points["monthly_distance_km"] = 0
        return monthly_points

    monthly_distance = segments_df.groupby(
        ["recv_id", "to_year_month_kst"]
    ).agg(
        monthly_distance_km=("distance_km", "sum"),
        monthly_avg_speed_kmh=("speed_kmh", "mean"),
        monthly_max_speed_kmh=("speed_kmh", "max"),
    ).reset_index().rename(columns={"to_year_month_kst": "observed_year_month_kst"})

    monthly = monthly_points.merge(
        monthly_distance,
        on=["recv_id", "observed_year_month_kst"],
        how="left"
    )

    monthly["monthly_distance_km"] = monthly["monthly_distance_km"].fillna(0)

    return monthly


def save_points_geojson(points_df, output_path):
    features = []

    for _, row in points_df.iterrows():
        features.append({
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [
                    float(row["longitude"]),
                    float(row["latitude"])
                ]
            },
            "properties": {
                "recv_id": row["recv_id"],
                "taxon_nm": row["taxon_nm"],
                "visitant_sno": row["visitant_sno"],
                "point_order": int(row["point_order"]),
                "observed_at_kst": str(row["observed_at_kst"]),
                "observed_timestamp_ms": int(row["observed_timestamp_ms"]),
                "feature_1": None if pd.isna(row["feature_1"]) else row["feature_1"],
                "feature_2": None if pd.isna(row["feature_2"]) else row["feature_2"],
            }
        })

    geojson = {
        "type": "FeatureCollection",
        "features": features
    }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(geojson, f, ensure_ascii=False, indent=2)


def save_lines_geojson(points_df, segments_df, output_path):
    features = []

    for recv_id, group in points_df.groupby("recv_id"):
        group = group.sort_values(["observed_at_kst", "point_order"])

        if len(group) < 2:
            continue

        coords = [
            [float(row["longitude"]), float(row["latitude"])]
            for _, row in group.iterrows()
        ]

        first = group.iloc[0]
        last = group.iloc[-1]

        matched_segments = segments_df[segments_df["recv_id"] == recv_id]
        total_distance_km = float(matched_segments["distance_km"].sum()) if not matched_segments.empty else 0.0

        features.append({
            "type": "Feature",
            "geometry": {
                "type": "LineString",
                "coordinates": coords
            },
            "properties": {
                "recv_id": recv_id,
                "taxon_nm": first["taxon_nm"],
                "visitant_sno": first["visitant_sno"],
                "point_count": int(len(group)),
                "start_at_kst": str(first["observed_at_kst"]),
                "end_at_kst": str(last["observed_at_kst"]),
                "total_distance_km": total_distance_km,
            }
        })

    geojson = {
        "type": "FeatureCollection",
        "features": features
    }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(geojson, f, ensure_ascii=False, indent=2)


def main():
    recv_ids = load_recv_ids(INPUT_RECV_ID_FILE)

    print(f"recv_id 개수: {len(recv_ids)}")

    session = requests.Session()

    session.get(
        MAIN_URL,
        headers={"User-Agent": headers["User-Agent"]},
        timeout=30
    )

    all_point_rows = []
    failed_rows = []

    for idx, recv_id in enumerate(recv_ids, start=1):
        try:
            raw = fetch_recv_feature(session, recv_id)
            point_rows = parse_points(raw, recv_id)

            if not point_rows:
                print(f"[{idx}/{len(recv_ids)}] 데이터 없음: {recv_id}")
                failed_rows.append({
                    "recv_id": recv_id,
                    "reason": "empty_points"
                })
                continue

            all_point_rows.extend(point_rows)

            taxon_nm = point_rows[0].get("taxon_nm")
            print(f"[{idx}/{len(recv_ids)}] 성공: {recv_id} / {taxon_nm} / {len(point_rows)}개 좌표")

        except Exception as e:
            print(f"[{idx}/{len(recv_ids)}] 실패: {recv_id} / {e}")
            failed_rows.append({
                "recv_id": recv_id,
                "reason": str(e)
            })

        time.sleep(DELAY_SECONDS)

    points_df = pd.DataFrame(all_point_rows)

    if points_df.empty:
        print("수집된 관측점이 없습니다.")
        return

    points_df = points_df.sort_values(
        ["recv_id", "observed_at_kst", "point_order"]
    ).reset_index(drop=True)

    segments_df = make_segments(points_df)
    recv_summary_df = make_recv_summary(points_df, segments_df)
    daily_summary_df = make_daily_summary(points_df, segments_df)
    monthly_summary_df = make_monthly_summary(points_df, segments_df)
    failed_df = pd.DataFrame(failed_rows)

    points_df.to_csv(
        OUTPUT_DIR / "01_recv_feature_points.csv",
        index=False,
        encoding="utf-8-sig"
    )

    segments_df.to_csv(
        OUTPUT_DIR / "02_recv_feature_segments.csv",
        index=False,
        encoding="utf-8-sig"
    )

    recv_summary_df.to_csv(
        OUTPUT_DIR / "03_recv_feature_summary_by_recv.csv",
        index=False,
        encoding="utf-8-sig"
    )

    daily_summary_df.to_csv(
        OUTPUT_DIR / "04_recv_feature_daily_summary.csv",
        index=False,
        encoding="utf-8-sig"
    )

    monthly_summary_df.to_csv(
        OUTPUT_DIR / "05_recv_feature_monthly_summary.csv",
        index=False,
        encoding="utf-8-sig"
    )

    save_points_geojson(
        points_df,
        OUTPUT_DIR / "06_recv_feature_points.geojson"
    )

    save_lines_geojson(
        points_df,
        segments_df,
        OUTPUT_DIR / "07_recv_feature_lines.geojson"
    )

    failed_df.to_csv(
        OUTPUT_DIR / "99_failed_recv_ids.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print()
    print("저장 완료")
    print("폴더:", OUTPUT_DIR)
    print("관측점 행 수:", len(points_df))
    print("이동구간 행 수:", len(segments_df))
    print("실패 recv_id 수:", len(failed_df))


if __name__ == "__main__":
    main()