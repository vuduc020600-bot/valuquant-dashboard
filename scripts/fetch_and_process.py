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
# 2. LẤY CHỈ SỐ TÀI CHÍNH (VCI IQ + VNDIRECT)
# ==========================================
def pick_col_exact_first(df: pd.DataFrame, exact_keys: list, long_keys: list = ()) -> pd.Series:
    """Ưu tiên khớp chính xác tên cột trước để tránh 'pe' khớp nhầm vào 'ratioType'."""
    col_lower = {str(c).strip().lower(): c for c in df.columns}
    for k in exact_keys:
        kl = k.lower()
        if kl in col_lower:
            return pd.to_numeric(df[col_lower[kl]], errors="coerce")
    for c in df.columns:
        cl = str(c).strip().lower()
        for k in long_keys:
            if k.lower() in cl:
                return pd.to_numeric(df[c], errors="coerce")
    return pd.Series([np.nan] * len(df), index=df.index)


def fetch_ratios_vci_iq(symbol: str) -> pd.DataFrame:
    """Nguồn chính: Vietcap IQ statistics-financial (32 quý P/E, P/B, P/S, EV/EBITDA, MarketCap...)."""
    url = f"https://iq.vietcap.com.vn/api/iq-insight-service/v1/company/{symbol}/statistics-financial"
    try:
        r = requests.get(url, headers=VCI_HEADERS, timeout=15)
        if not r.ok:
            print(f"  [WARN] {symbol} VCI IQ HTTP {r.status_code}")
            return pd.DataFrame()

        payload = r.json()
        rows = payload.get("data", payload) if isinstance(payload, dict) else payload
        if isinstance(rows, dict):
            rows = rows.get("quarters") or rows.get("items") or rows.get("data") or []
        if not rows or not isinstance(rows, list):
            return pd.DataFrame()

        df = pd.DataFrame(rows)
        year_s = pick_col_exact_first(df, ["year", "yearreport"])
        q_s = pick_col_exact_first(df, ["quarter", "lengthreport"])
        if year_s.isna().all() or q_s.isna().all():
            return pd.DataFrame()

        roe_s = pick_col_exact_first(df, ["roe"])
        roa_s = pick_col_exact_first(df, ["roa"])
        if not roe_s.dropna().empty and roe_s.dropna().abs().median() <= 1.5:
            roe_s = roe_s * 100
        if not roa_s.dropna().empty and roa_s.dropna().abs().median() <= 1.5:
            roa_s = roa_s * 100

        res = pd.DataFrame({
            "year": year_s,
            "quarter": q_s,
            "pe": pick_col_exact_first(df, ["pe", "p/e"], ["pricetoearning"]),
            "pb": pick_col_exact_first(df, ["pb", "p/b"], ["pricetobook"]),
            "ps": pick_col_exact_first(df, ["ps", "p/s"], ["pricetosales"]),
            "roe": roe_s,
            "roa": roa_s,
            "eps": pick_col_exact_first(df, ["eps"], ["earningpershare"]),
            "bvps": pick_col_exact_first(df, ["bvps"], ["bookvaluepershare"]),
            "ev_ebitda": pick_col_exact_first(df, ["evtoebitda", "ev/ebitda", "evebitda"]),
            "market_cap": pick_col_exact_first(df, ["marketcap"]),
            "div_yield": pick_col_exact_first(df, ["dividendyield"]),
        }).dropna(subset=["year", "quarter"]).copy()

        res["year"] = res["year"].astype(int)
        res["quarter"] = res["quarter"].astype(int)
        res = res[(res["quarter"] >= 1) & (res["quarter"] <= 4)]

        q_end_map = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}
        res["q_end_date"] = res.apply(lambda row: f"{row['year']}-{q_end_map[row['quarter']]}", axis=1)
        res = res.sort_values("q_end_date").drop_duplicates("q_end_date").reset_index(drop=True)

        if not res.empty and (res["pb"].notna().any() or res["pe"].notna().any()):
            print(f"  [INFO] {symbol} VCI IQ ratios OK ({len(res)} quý | P/B mới nhất={res.iloc[-1]['pb']}, P/E={res.iloc[-1]['pe']})")
            return res
    except Exception as e:
        print(f"  [WARN] {symbol} VCI IQ error: {e}")
    return pd.DataFrame()


def fetch_extra_ratios_vndirect(symbol: str, start_str: str) -> dict:
    """Lấy thêm ROE, ROA, EPS, BVPS mới nhất từ cột itemName của VNDirect /v4/ratios."""
    extras = {}
    try:
        url = (
            f"https://api-finfo.vndirect.com.vn/v4/ratios"
            f"?q=code:{symbol}~reportDate:gte:{start_str}&sort=reportDate:desc&size=200"
        )
        r = requests.get(url, headers=PLAIN_HEADERS, timeout=15)
        if not r.ok:
            return extras
        items = r.json().get("data", [])
        for it in items:
            name = str(it.get("itemName") or "").strip().lower()
            val = it.get("value")
            if val is None:
                continue
            try:
                fval = float(val)
            except Exception:
                continue

            if "roe" not in extras and ("roe" in name and "roa" not in name):
                extras["roe"] = round(fval * 100 if abs(fval) <= 1.5 else fval, 2)
            elif "roa" not in extras and ("roa" in name):
                extras["roa"] = round(fval * 100 if abs(fval) <= 1.5 else fval, 2)
            elif "eps" not in extras and ("eps" in name and "tăng" not in name and "growth" not in name):
                extras["eps"] = round(fval, 0)
            elif "bvps" not in extras and ("giá trị sổ sách" in name or "bvps" in name or "book value" in name):
                extras["bvps"] = round(fval, 0)
            elif "pe" not in extras and name in ("p/e", "hệ số p/e", "pe"):
                extras["pe"] = round(fval, 2)
            elif "pb" not in extras and name in ("p/b", "hệ số p/b", "pb"):
                extras["pb"] = round(fval, 2)
    except Exception:
        pass
    return extras


def fetch_company_overview(symbol: str) -> dict:
    """Lấy Tên công ty, Ngành từ VNDirect stocks + snapshot SSI iBoard."""
    info = {"name": f"CTCP {symbol}", "sector": "VN-Stock", "pe": None, "pb": None, "roe": None, "roa": None, "eps": None, "bvps": None}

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
    """Fix tương thích pandas 3.0: chuyển cột ngày sang datetime64 trước khi merge_asof."""
    df = df_price.copy().sort_values("date").reset_index(drop=True)
    df["date_dt"] = pd.to_datetime(df["date"])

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
                    "q_pb": float(qr["pb"]) if pd.notna(qr["pb"]) else np.nan,
                    "q_pe": float(qr["pe"]) if pd.notna(qr["pe"]) else np.nan,
                })

    if overview.get("pb") or overview.get("pe"):
        last_date = df.iloc[-1]["date"]
        last_close = float(df.iloc[-1]["close"])
        if last_close > 0 and (not q_records or q_records[-1]["q_date"] < last_date):
            q_records.append({
                "q_date": last_date,
                "anchor_close": last_close,
                "q_pb": float(overview["pb"]) if overview.get("pb") is not None else np.nan,
                "q_pe": float(overview["pe"]) if overview.get("pe") is not None else np.nan,
            })

    if not q_records:
        df["pb"] = np.nan
        df["pe"] = np.nan
        return df

    q_df = pd.DataFrame(q_records).drop_duplicates("q_date").copy()
    q_df["q_date_dt"] = pd.to_datetime(q_df["q_date"])
    q_df = q_df.sort_values("q_date_dt").reset_index(drop=True)

    df_merged = pd.merge_asof(
        df.sort_values("date_dt"),
        q_df,
        left_on="date_dt",
        right_on="q_date_dt",
        direction="backward",
    )

    df_merged["anchor_close"] = pd.to_numeric(df_merged["anchor_close"], errors="coerce").bfill()
    df_merged["q_pb"] = pd.to_numeric(df_merged["q_pb"], errors="coerce").bfill()
    df_merged["q_pe"] = pd.to_numeric(df_merged["q_pe"], errors="coerce").bfill()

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

    df_ratio = fetch_ratios_vci_iq(symbol)
    overview = fetch_company_overview(symbol)
    vnd_extras = fetch_extra_ratios_vndirect(symbol, (end_dt - timedelta(days=365)).strftime("%Y-%m-%d"))

    # Bổ sung fallback từ VNDirect nếu VCI IQ thiếu
    if not overview.get("pb") and vnd_extras.get("pb"):
        overview["pb"] = vnd_extras["pb"]
    if not overview.get("pe") and vnd_extras.get("pe"):
        overview["pe"] = vnd_extras["pe"]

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

    latest_bar = history_records[-1]
    extra_ratios = {}
    quarterly_history = []

    if not df_ratio.empty:
        latest_q = df_ratio.iloc[-1]
        for k in ["pe", "pb", "ps", "roe", "roa", "eps", "bvps", "ev_ebitda", "market_cap", "div_yield"]:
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

    # Bổ sung ROE, ROA, EPS, BVPS từ VNDirect / SSI / Công thức Giá chia P/E, P/B nếu còn thiếu
    for k in ["roe", "roa", "eps", "bvps"]:
        if extra_ratios.get(k) is None:
            if vnd_extras.get(k) is not None:
                extra_ratios[k] = vnd_extras[k]
            elif overview.get(k) is not None:
                extra_ratios[k] = round(float(overview[k]), 2)

    if extra_ratios.get("eps") is None and latest_bar["pe"] and latest_bar["pe"] > 0:
        extra_ratios["eps"] = round(latest_bar["close"] / latest_bar["pe"], 0)
    if extra_ratios.get("bvps") is None and latest_bar["pb"] and latest_bar["pb"] > 0:
        extra_ratios["bvps"] = round(latest_bar["close"] / latest_bar["pb"], 0)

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
