import json
import os
import sys
import time
from datetime import datetime, timedelta
import numpy as np
import pandas as pd
import requests

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WATCHLIST_PATH = os.path.join(ROOT_DIR, "watchlist.json")
DATA_DIR = os.path.join(ROOT_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)

PLAIN_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
}

VCI_HEADERS = {
    **PLAIN_HEADERS,
    "Origin": "https://iq.vietcap.com.vn",
    "Referer": "https://iq.vietcap.com.vn/",
}

SSI_HEADERS = {
    **PLAIN_HEADERS,
    "Origin": "https://iboard.ssi.com.vn",
    "Referer": "https://iboard.ssi.com.vn/",
}

# Cache từ điển itemCode của VNDirect để không phải gọi lại cho từng mã
VNDIRECT_ITEM_MAP_CACHE = None


def normalize_vnd_prices(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    median_close = df["close"].median()
    if pd.notna(median_close) and median_close < 1000:
        for col in ["open", "high", "low", "close"]:
            df[col] = (df[col] * 1000).round(0)
    else:
        for col in ["open", "high", "low", "close"]:
            df[col] = df[col].round(0)
    return df


# ==========================================
# 1. LẤY GIÁ OHLCV ĐÃ ĐIỀU CHỈNH (ĐÃ CHIA)
# ==========================================
def fetch_ohlcv_vndirect(symbol: str, start_str: str) -> pd.DataFrame:
    try:
        url = (
            f"https://api-finfo.vndirect.com.vn/v4/stock_prices"
            f"?sort=date:asc&q=code:{symbol}~date:gte:{start_str}&size=2000"
        )
        r = requests.get(url, headers=PLAIN_HEADERS, timeout=20)
        if not r.ok:
            print(f"  [DEBUG] {symbol} VNDirect OHLCV HTTP {r.status_code}")
            return pd.DataFrame()
        items = r.json().get("data", [])
        if not items:
            return pd.DataFrame()
        df = pd.DataFrame(items)
        out = pd.DataFrame({
            "date": df["date"],
            "open": pd.to_numeric(df.get("adOpen", df["open"]), errors="coerce"),
            "high": pd.to_numeric(df.get("adHigh", df["high"]), errors="coerce"),
            "low": pd.to_numeric(df.get("adLow", df["low"]), errors="coerce"),
            "close": pd.to_numeric(df.get("adClose", df["close"]), errors="coerce"),
            "volume": pd.to_numeric(df.get("nmVolume", 0), errors="coerce").fillna(0),
        }).dropna(subset=["date", "open", "high", "low", "close"])
        out = out.drop_duplicates(subset=["date"]).sort_values("date").reset_index(drop=True)
        print(f"  [INFO] {symbol} OHLCV từ VNDirect OK ({len(out)} phiên)")
        return normalize_vnd_prices(out)
    except Exception as e:
        print(f"  [WARN] {symbol} VNDirect OHLCV error: {e}")
        return pd.DataFrame()


def fetch_ohlcv_vci(symbol: str, end_dt: datetime, count_back: int = 1500) -> pd.DataFrame:
    try:
        url = "https://trading.vietcap.com.vn/api/chart/OHLCChart/gap-chart"
        payload = {
            "timeFrame": "ONE_DAY",
            "symbols": [symbol],
            "to": int(end_dt.timestamp()),
            "countBack": count_back,
        }
        headers = {
            **PLAIN_HEADERS,
            "Content-Type": "application/json",
            "Origin": "https://trading.vietcap.com.vn",
            "Referer": "https://trading.vietcap.com.vn/",
        }
        r = requests.post(url, json=payload, headers=headers, timeout=20)
        if not r.ok:
            return pd.DataFrame()
        data = r.json()
        if not data or not isinstance(data, list) or not data[0].get("t"):
            return pd.DataFrame()
        item = data[0]
        df = pd.DataFrame({
            "date": pd.to_datetime(item["t"], unit="s").strftime("%Y-%m-%d"),
            "open": pd.to_numeric(item["o"], errors="coerce"),
            "high": pd.to_numeric(item["h"], errors="coerce"),
            "low": pd.to_numeric(item["l"], errors="coerce"),
            "close": pd.to_numeric(item["c"], errors="coerce"),
            "volume": pd.to_numeric(item["v"], errors="coerce").fillna(0),
        }).dropna(subset=["date", "open", "high", "low", "close"])
        df = df.drop_duplicates(subset=["date"]).sort_values("date").reset_index(drop=True)
        print(f"  [INFO] {symbol} OHLCV từ VCI OK ({len(df)} phiên)")
        return normalize_vnd_prices(df)
    except Exception as e:
        print(f"  [WARN] {symbol} VCI OHLCV error: {e}")
        return pd.DataFrame()


# ==========================================
# 2. LẤY CHỈ SỐ TÀI CHÍNH (VNDIRECT + VCI + SSI)
# ==========================================
def get_vndirect_ratio_item_map() -> dict:
    """Tải từ điển itemCode -> tên chỉ số từ VNDirect (chỉ tải 1 lần)."""
    global VNDIRECT_ITEM_MAP_CACHE
    if VNDIRECT_ITEM_MAP_CACHE is not None:
        return VNDIRECT_ITEM_MAP_CACHE

    mapping = {}
    candidate_urls = [
        "https://api-finfo.vndirect.com.vn/v4/ratio_items?size=1000",
        "https://api-finfo.vndirect.com.vn/v4/model_items?q=modelType:RATIO&size=1000",
    ]
    for url in candidate_urls:
        try:
            r = requests.get(url, headers=PLAIN_HEADERS, timeout=15)
            print(f"  [PROBE] VNDirect dict {url} -> HTTP {r.status_code}")
            if not r.ok:
                continue
            items = r.json().get("data", [])
            if not items:
                continue
            for it in items:
                code = str(it.get("itemCode") or it.get("code") or "").strip()
                name = str(it.get("itemName") or it.get("enName") or it.get("vnName") or it.get("name") or "").lower()
                if not code or not name:
                    continue
                if name in ("p/e", "pe", "price to earning", "hệ số p/e") or ("p/e" in name and "ngành" not in name and "industry" not in name):
                    mapping.setdefault("pe", code)
                elif name in ("p/b", "pb", "price to book", "hệ số p/b") or ("p/b" in name and "ngành" not in name and "industry" not in name):
                    mapping.setdefault("pb", code)
                elif name in ("p/s", "ps", "price to sales"):
                    mapping.setdefault("ps", code)
                elif "roe" in name and "roa" not in name:
                    mapping.setdefault("roe", code)
                elif "roa" in name:
                    mapping.setdefault("roa", code)
                elif "eps" in name and "tăng" not in name and "growth" not in name:
                    mapping.setdefault("eps", code)
                elif "bvps" in name or "giá trị sổ sách" in name or "book value per share" in name:
                    mapping.setdefault("bvps", code)
            if mapping:
                print(f"  [INFO] VNDirect ratio item mapping: {mapping}")
                break
        except Exception as e:
            print(f"  [PROBE] VNDirect dict error: {e}")

    VNDIRECT_ITEM_MAP_CACHE = mapping
    return mapping


def fetch_ratios_vndirect(symbol: str, start_str: str) -> pd.DataFrame:
    """Lấy chuỗi chỉ số tài chính theo quý từ VNDirect Finfo v4."""
    try:
        item_map = get_vndirect_ratio_item_map()
        url = (
            f"https://api-finfo.vndirect.com.vn/v4/ratios"
            f"?q=code:{symbol}~reportDate:gte:{start_str}&sort=reportDate:asc&size=1500"
        )
        r = requests.get(url, headers=PLAIN_HEADERS, timeout=20)
        if not r.ok:
            print(f"  [PROBE] {symbol} VNDirect ratios HTTP {r.status_code}")
            return pd.DataFrame()
        items = r.json().get("data", [])
        if not items:
            print(f"  [PROBE] {symbol} VNDirect ratios empty data")
            return pd.DataFrame()

        df_raw = pd.DataFrame(items)
        # Nếu API không trả về từ điển item_map, in 3 dòng mẫu để chẩn đoán
        if not item_map:
            sample_cols = list(df_raw.columns)
            sample_codes = df_raw["itemCode"].dropna().unique()[:15].tolist() if "itemCode" in df_raw.columns else []
            print(f"  [PROBE] {symbol} VNDirect ratios cols={sample_cols}, sample itemCodes={sample_codes}")
            return pd.DataFrame()

        rev_map = {v: k for k, v in item_map.items()}
        df_raw["itemCode"] = df_raw["itemCode"].astype(str)
        df_sub = df_raw[df_raw["itemCode"].isin(rev_map.keys())].copy()
        if df_sub.empty:
            return pd.DataFrame()

        df_sub["metric"] = df_sub["itemCode"].map(rev_map)
        df_sub["value"] = pd.to_numeric(df_sub["value"], errors="coerce")
        date_col = "fiscalDate" if "fiscalDate" in df_sub.columns else "reportDate"
        df_sub["q_end_date"] = pd.to_datetime(df_sub[date_col]).dt.strftime("%Y-%m-%d")

        # Ưu tiên dữ liệu quý (QUARTER)
        if "period" in df_sub.columns:
            q_only = df_sub[df_sub["period"].astype(str).str.upper().str.contains("Q|QUARTER", na=False)]
            if not q_only.empty:
                df_sub = q_only

        piv = df_sub.pivot_table(index="q_end_date", columns="metric", values="value", aggfunc="last").reset_index()
        for col in ["pe", "pb", "ps", "roe", "roa", "eps", "bvps"]:
            if col not in piv.columns:
                piv[col] = np.nan

        for pct_col in ["roe", "roa"]:
            s = piv[pct_col].dropna()
            if not s.empty and s.abs().median() <= 1.5:
                piv[pct_col] = piv[pct_col] * 100

        dt_idx = pd.to_datetime(piv["q_end_date"])
        piv["year"] = dt_idx.dt.year
        piv["quarter"] = dt_idx.dt.quarter
        piv["ev_ebitda"] = np.nan
        piv["market_cap"] = np.nan
        piv = piv.sort_values("q_end_date").reset_index(drop=True)
        print(f"  [INFO] {symbol} VNDirect ratios OK ({len(piv)} kỳ)")
        return piv
    except Exception as e:
        print(f"  [WARN] {symbol} VNDirect ratios error: {e}")
        return pd.DataFrame()


def fetch_ratios_vci_iq(symbol: str) -> pd.DataFrame:
    """Nguồn dự phòng: Vietcap IQ financial-statement (section=RATIO)."""
    urls = [
        f"https://iq.vietcap.com.vn/api/iq-insight-service/v1/company/{symbol}/financial-statement?section=RATIO",
        f"https://iq.vietcap.com.vn/api/iq-insight-service/v1/company/{symbol}/statistics-financial",
    ]
    for url in urls:
        try:
            r = requests.get(url, headers=VCI_HEADERS, timeout=15)
            print(f"  [PROBE] {symbol} VCI IQ {url.split('/')[-1]} -> HTTP {r.status_code}")
            if not r.ok:
                continue
            payload = r.json()
            data = payload.get("data", payload) if isinstance(payload, dict) else payload
            # Nếu là dict chứa quarters/years
            if isinstance(data, dict):
                rows = data.get("quarters") or data.get("items") or data.get("data") or []
            elif isinstance(data, list):
                rows = data
            else:
                rows = []

            if not rows or not isinstance(rows, list):
                if isinstance(data, dict):
                    print(f"  [PROBE] {symbol} VCI IQ keys={list(data.keys())[:10]}")
                continue

            df = pd.DataFrame(rows)
            print(f"  [PROBE] {symbol} VCI IQ cols={list(df.columns)[:15]}")

            def pick(keys):
                for c in df.columns:
                    cl = str(c).lower()
                    for k in keys:
                        if k == cl or k in cl:
                            return pd.to_numeric(df[c], errors="coerce")
                return pd.Series([np.nan] * len(df))

            year_s = pick(["yearreport", "year"])
            q_s = pick(["lengthreport", "quarter"])
            if year_s.isna().all() or q_s.isna().all():
                continue

            roe_s, roa_s = pick(["roe"]), pick(["roa"])
            if not roe_s.dropna().empty and roe_s.dropna().abs().median() <= 1.5:
                roe_s = roe_s * 100
            if not roa_s.dropna().empty and roa_s.dropna().abs().median() <= 1.5:
                roa_s = roa_s * 100

            res = pd.DataFrame({
                "year": year_s,
                "quarter": q_s,
                "pe": pick(["pe", "p/e", "pricetoearning"]),
                "pb": pick(["pb", "p/b", "pricetobook"]),
                "ps": pick(["ps", "p/s", "pricetosales"]),
                "roe": roe_s,
                "roa": roa_s,
                "eps": pick(["eps", "earningpershare"]),
                "bvps": pick(["bvps", "bookvaluepershare"]),
                "ev_ebitda": pick(["evebitda", "ev/ebitda"]),
                "market_cap": pick(["marketcap"]),
            }).dropna(subset=["year", "quarter"]).copy()

            res["year"] = res["year"].astype(int)
            res["quarter"] = res["quarter"].astype(int)
            res = res[(res["quarter"] >= 1) & (res["quarter"] <= 4)]
            q_end_map = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}
            res["q_end_date"] = res.apply(lambda row: f"{row['year']}-{q_end_map[row['quarter']]}", axis=1)
            res = res.sort_values("q_end_date").drop_duplicates("q_end_date").reset_index(drop=True)
            if not res.empty and (res["pb"].notna().any() or res["pe"].notna().any()):
                print(f"  [INFO] {symbol} VCI IQ ratios OK ({len(res)} quý)")
                return res
        except Exception as e:
            print(f"  [PROBE] {symbol} VCI IQ error: {e}")
    return pd.DataFrame()


def fetch_company_overview(symbol: str) -> dict:
    """Lấy Tên công ty, Ngành và snapshot hiện tại từ VNDirect + SSI iBoard."""
    info = {"name": f"CTCP {symbol}", "sector": "VN-Stock", "pe": None, "pb": None, "roe": None, "roa": None, "eps": None, "bvps": None}

    # 1. VNDirect stocks API
    try:
        r = requests.get(f"https://api-finfo.vndirect.com.vn/v4/stocks?q=code:{symbol}", headers=PLAIN_HEADERS, timeout=12)
        if r.ok:
            data = r.json().get("data", [])
            if data:
                d = data[0]
                info["name"] = d.get("shortName") or d.get("companyName") or info["name"]
                info["sector"] = d.get("industryName") or d.get("floor") or info["sector"]
    except Exception:
        pass

    # 2. SSI iBoard snapshot (thường có pe, pb, eps, bvps hiện tại)
    try:
        r = requests.get(f"https://iboard-query.ssi.com.vn/stock/{symbol}", headers=SSI_HEADERS, timeout=12)
        if r.ok:
            payload = r.json()
            d = payload.get("data", payload) if isinstance(payload, dict) else {}
            if isinstance(d, dict):
                info["pe"] = d.get("pe") or d.get("pE") or info["pe"]
                info["pb"] = d.get("pb") or d.get("pB") or info["pb"]
                info["eps"] = d.get("eps") or info["eps"]
                info["bvps"] = d.get("bvps") or info["bvps"]
                info["roe"] = d.get("roe") or info["roe"]
                info["roa"] = d.get("roa") or info["roa"]
                if info["pe"] or info["pb"]:
                    print(f"  [INFO] {symbol} SSI iBoard snapshot OK (P/B={info['pb']}, P/E={info['pe']})")
    except Exception:
        pass

    return info


def detect_price_adjustment(existing_path: str, new_df: pd.DataFrame) -> tuple[bool, str]:
    if not os.path.exists(existing_path):
        return False, "Khởi tạo dữ liệu mới"
    try:
        with open(existing_path, "r", encoding="utf-8") as f:
            old_json = json.load(f)
        old_hist = old_json.get("history", [])
        if not old_hist:
            return False, "File cũ rỗng"

        old_map = {r["date"]: float(r["close"]) for r in old_hist[-25:]}
        for _, row in new_df.tail(25).iterrows():
            d = row["date"]
            if d in old_map and old_map[d] > 0:
                if abs(float(row["close"]) - old_map[d]) / old_map[d] > 0.005:
                    return True, (
                        f"Phát hiện chia/điều chỉnh giá ngày {d} "
                        f"(Cũ: {old_map[d]:,.0f} -> Mới: {row['close']:,.0f}). Đã đồng bộ lại 5 năm!"
                    )
        return False, "Không phát hiện chia giá"
    except Exception as e:
        return True, f"Tải lại toàn bộ: {e}"


def map_daily_valuations(df_price: pd.DataFrame, df_ratio: pd.DataFrame, overview: dict) -> pd.DataFrame:
    df = df_price.copy().sort_values("date").reset_index(drop=True)
    q_records = []

    if not df_ratio.empty:
        for _, qr in df_ratio.iterrows():
            qd = qr["q_end_date"]
            sub = df[df["date"] <= qd]
            if sub.empty:
                continue
            anchor_close = float(sub.iloc[-1]["close"])
            if anchor_close > 0 and (pd.notna(qr["pb"]) or pd.notna(qr["pe"])):
                q_records.append({
                    "q_date": sub.iloc[-1]["date"],
                    "anchor_close": anchor_close,
                    "q_pb": qr["pb"],
                    "q_pe": qr["pe"],
                })

    if overview.get("pb") or overview.get("pe"):
        last_date = df.iloc[-1]["date"]
        last_close = float(df.iloc[-1]["close"])
        if last_close > 0 and (not q_records or q_records[-1]["q_date"] < last_date):
            q_records.append({
                "q_date": last_date,
                "anchor_close": last_close,
                "q_pb": overview.get("pb"),
                "q_pe": overview.get("pe"),
            })

    if not q_records:
        df["pb"] = np.nan
        df["pe"] = np.nan
        return df

    q_df = pd.DataFrame(q_records).sort_values("q_date").drop_duplicates("q_date")
    df_merged = pd.merge_asof(df, q_df, left_on="date", right_on="q_date", direction="backward")
    df_merged["anchor_close"] = df_merged["anchor_close"].bfill()
    df_merged["q_pb"] = df_merged["q_pb"].bfill()
    df_merged["q_pe"] = df_merged["q_pe"].bfill()

    df_merged["pb"] = (df_merged["q_pb"] * (df_merged["close"] / df_merged["anchor_close"])).round(2)
    df_merged["pe"] = (df_merged["q_pe"] * (df_merged["close"] / df_merged["anchor_close"])).round(2)
    return df_merged


def process_symbol(symbol: str, years: int) -> dict | None:
    print(f"\n>>> Đang xử lý mã {symbol}...")
    end_dt = datetime.now()
    start_dt = end_dt - timedelta(days=years * 365 + 90)
    start_str = start_dt.strftime("%Y-%m-%d")

    df_price = fetch_ohlcv_vndirect(symbol, start_str)
    if df_price.empty:
        df_price = fetch_ohlcv_vci(symbol, end_dt, count_back=years * 260 + 60)

    if df_price.empty:
        print(f"  [ERROR] Không lấy được giá OHLCV cho {symbol}")
        return None

    out_path = os.path.join(DATA_DIR, f"{symbol}.json")
    adjusted_flag, adjust_msg = detect_price_adjustment(out_path, df_price)
    if adjusted_flag:
        print(f"  [ADJUSTMENT ALERT] {adjust_msg}")

    # Lấy chỉ số tài chính: ưu tiên VNDirect -> dự phòng Vietcap IQ
    df_ratio = fetch_ratios_vndirect(symbol, start_str)
    if df_ratio.empty:
        df_ratio = fetch_ratios_vci_iq(symbol)

    overview = fetch_company_overview(symbol)
    df_final = map_daily_valuations(df_price, df_ratio, overview)

    cutoff_date = (end_dt - timedelta(days=years * 365)).strftime("%Y-%m-%d")
    df_final = df_final[df_final["date"] >= cutoff_date].reset_index(drop=True)

    history_records = []
    for _, r in df_final.iterrows():
        history_records.append({
            "date": r["date"],
            "open": int(r["open"]),
            "high": int(r["high"]),
            "low": int(r["low"]),
            "close": int(r["close"]),
            "volume": int(r["volume"]),
            "pb": None if pd.isna(r["pb"]) else float(r["pb"]),
            "pe": None if pd.isna(r["pe"]) else float(r["pe"]),
        })

    extra_ratios = {}
    quarterly_history = []
    if not df_ratio.empty:
        latest_q = df_ratio.iloc[-1]
        for k in ["pe", "pb", "ps", "roe", "roa", "eps", "bvps", "ev_ebitda", "market_cap"]:
            val = latest_q.get(k)
            extra_ratios[k] = None if pd.isna(val) else round(float(val), 2)

        for _, qr in df_ratio.tail(20).iterrows():
            quarterly_history.append({
                "period": f"Q{int(qr['quarter'])}/{int(qr['year'])}",
                "pe": None if pd.isna(qr["pe"]) else round(float(qr["pe"]), 2),
                "pb": None if pd.isna(qr["pb"]) else round(float(qr["pb"]), 2),
                "roe": None if pd.isna(qr["roe"]) else round(float(qr["roe"]), 2),
                "roa": None if pd.isna(qr["roa"]) else round(float(qr["roa"]), 2),
                "eps": None if pd.isna(qr["eps"]) else round(float(qr["eps"]), 0),
                "bvps": None if pd.isna(qr["bvps"]) else round(float(qr["bvps"]), 0),
            })
    else:
        for k in ["pe", "pb", "roe", "roa", "eps", "bvps"]:
            if overview.get(k) is not None:
                extra_ratios[k] = round(float(overview[k]), 2)

    latest_bar = history_records[-1]
    payload = {
        "ticker": symbol,
        "name": overview["name"],
        "sector": overview["sector"],
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "price_adjusted_today": adjusted_flag,
        "adjustment_note": adjust_msg,
        "current": {
            "date": latest_bar["date"],
            "open": latest_bar["open"],
            "high": latest_bar["high"],
            "low": latest_bar["low"],
            "close": latest_bar["close"],
            "volume": latest_bar["volume"],
            "pb": latest_bar["pb"],
            "pe": latest_bar["pe"],
            "ratios": extra_ratios,
        },
        "quarterly_ratios": quarterly_history,
        "history": history_records,
    }

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)

    print(
        f"  [OK] {symbol}.json ({len(history_records)} phiên) | "
        f"Đóng: {latest_bar['close']:,} | P/B: {latest_bar['pb']} | P/E: {latest_bar['pe']}"
    )

    return {
        "ticker": symbol,
        "name": overview["name"],
        "sector": overview["sector"],
        "bars": len(history_records),
        "price_adjusted_today": adjusted_flag,
        "adjustment_note": adjust_msg if adjusted_flag else None,
        "current": payload["current"],
    }


def main():
    with open(WATCHLIST_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    tickers = [t.strip().upper() for t in cfg.get("tickers", []) if t.strip()]
    years = int(cfg.get("years_history", 5))

    meta_tickers = []
    adjusted_events = []

    for sym in tickers:
        summary = process_symbol(sym, years)
        if summary:
            meta_tickers.append(summary)
            if summary["price_adjusted_today"]:
                adjusted_events.append(f"{sym}: {summary['adjustment_note']}")
        time.sleep(0.4)

    if not meta_tickers:
        print("[FATAL] Không cào được dữ liệu cho bất kỳ mã nào!")
        sys.exit(1)

    meta = {
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "years_history": years,
        "total_tickers": len(meta_tickers),
        "adjusted_events": adjusted_events,
        "tickers": meta_tickers,
    }

    with open(os.path.join(DATA_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print(f"\n=== HOÀN TẤT: {len(meta_tickers)}/{len(tickers)} mã ===")


if __name__ == "__main__":
    main()
