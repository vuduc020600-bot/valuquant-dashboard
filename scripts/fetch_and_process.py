import json
import os
import sys
import time
from datetime import datetime, timedelta
import numpy as np
import pandas as pd
import requests

try:
    from vnstock import Vnstock
    HAS_VNSTOCK_V3 = True
except Exception:
    HAS_VNSTOCK_V3 = False

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WATCHLIST_PATH = os.path.join(ROOT_DIR, "watchlist.json")
DATA_DIR = os.path.join(ROOT_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)

TCBS_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json",
    "Origin": "https://tcinvest.tcbs.com.vn",
    "Referer": "https://tcinvest.tcbs.com.vn/",
}

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json",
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
        r = requests.get(url, headers=DEFAULT_HEADERS, timeout=20)
        r.raise_for_status()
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
            **DEFAULT_HEADERS,
            "Content-Type": "application/json",
            "Origin": "https://trading.vietcap.com.vn",
            "Referer": "https://trading.vietcap.com.vn/",
        }
        r = requests.post(url, json=payload, headers=headers, timeout=20)
        r.raise_for_status()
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
        return normalize_vnd_prices(df)
    except Exception as e:
        print(f"  [WARN] {symbol} VCI OHLCV error: {e}")
        return pd.DataFrame()


def fetch_ohlcv_tcbs(symbol: str, start_dt: datetime, end_dt: datetime) -> pd.DataFrame:
    try:
        url = (
            f"https://apipubaws.tcbs.com.vn/stock-insight/v1/stock/bars-long-term"
            f"?ticker={symbol}&type=stock&resolution=D&from={int(start_dt.timestamp())}&to={int(end_dt.timestamp())}"
        )
        r = requests.get(url, headers=TCBS_HEADERS, timeout=15)
        r.raise_for_status()
        items = r.json().get("data", [])
        if not items:
            return pd.DataFrame()
        df = pd.DataFrame(items)
        df["date"] = pd.to_datetime(df["tradingDate"]).dt.strftime("%Y-%m-%d")
        out = pd.DataFrame({
            "date": df["date"],
            "open": pd.to_numeric(df["open"], errors="coerce"),
            "high": pd.to_numeric(df["high"], errors="coerce"),
            "low": pd.to_numeric(df["low"], errors="coerce"),
            "close": pd.to_numeric(df["close"], errors="coerce"),
            "volume": pd.to_numeric(df["volume"], errors="coerce").fillna(0),
        }).dropna(subset=["date", "open", "high", "low", "close"])
        out = out.drop_duplicates(subset=["date"]).sort_values("date").reset_index(drop=True)
        return normalize_vnd_prices(out)
    except Exception as e:
        print(f"  [WARN] {symbol} TCBS OHLCV error: {e}")
        return pd.DataFrame()


# ==========================================
# 2. LẤY CHỈ SỐ TÀI CHÍNH (P/B, P/E, ROE...)
# ==========================================
def flatten_col(col) -> str:
    if isinstance(col, tuple):
        return " | ".join([str(c).strip() for c in col if str(c).strip()])
    return str(col).strip()


def find_col(df: pd.DataFrame, keywords: list) -> pd.Series:
    for col in df.columns:
        low = col.lower()
        for kw in keywords:
            if kw.lower() in low:
                return pd.to_numeric(df[col], errors="coerce")
    return pd.Series([np.nan] * len(df), index=df.index)


def fetch_ratios_vnstock_vci(symbol: str) -> pd.DataFrame:
    """Nguồn chính: lấy bảng chỉ số tài chính theo quý từ Vietcap (VCI) qua vnstock."""
    if not HAS_VNSTOCK_V3:
        return pd.DataFrame()
    try:
        stock = Vnstock().stock(symbol=symbol, source="VCI")
        df = stock.finance.ratio(period="quarter", lang="en", dropna=True)
        if df is None or df.empty:
            return pd.DataFrame()

        df = df.copy()
        df.columns = [flatten_col(c) for c in df.columns]

        year_s = find_col(df, ["yearreport", "year", "năm"])
        quarter_s = find_col(df, ["lengthreport", "quarter", "kỳ"])
        if year_s.isna().all() or quarter_s.isna().all():
            df = df.reset_index()
            df.columns = [flatten_col(c) for c in df.columns]
            year_s = find_col(df, ["yearreport", "year", "năm"])
            quarter_s = find_col(df, ["lengthreport", "quarter", "kỳ"])

        roe_s = find_col(df, ["roe"])
        roa_s = find_col(df, ["roa"])
        if not roe_s.dropna().empty and roe_s.dropna().abs().median() <= 1.5:
            roe_s = roe_s * 100
        if not roa_s.dropna().empty and roa_s.dropna().abs().median() <= 1.5:
            roa_s = roa_s * 100

        res = pd.DataFrame({
            "year": year_s,
            "quarter": quarter_s,
            "pe": find_col(df, ["p/e"]),
            "pb": find_col(df, ["p/b"]),
            "ps": find_col(df, ["p/s"]),
            "roe": roe_s,
            "roa": roa_s,
            "eps": find_col(df, ["eps"]),
            "bvps": find_col(df, ["bvps"]),
            "ev_ebitda": find_col(df, ["ev/ebitda"]),
            "market_cap": find_col(df, ["market cap", "vốn hóa"]),
        }).dropna(subset=["year", "quarter"]).copy()

        res["year"] = res["year"].astype(int)
        res["quarter"] = res["quarter"].astype(int)
        res = res[(res["quarter"] >= 1) & (res["quarter"] <= 4)]
        q_end_map = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}
        res["q_end_date"] = res.apply(lambda r: f"{r['year']}-{q_end_map[r['quarter']]}", axis=1)
        res = res.sort_values("q_end_date").drop_duplicates(subset=["q_end_date"]).reset_index(drop=True)
        print(f"  [INFO] {symbol} VCI ratios OK ({len(res)} quý)")
        return res
    except Exception as e:
        print(f"  [WARN] {symbol} VCI ratios error: {e}")
        return pd.DataFrame()


def fetch_ratios_tcbs(symbol: str) -> pd.DataFrame:
    """Nguồn dự phòng: TCBS financialratio."""
    try:
        url = f"https://apipubaws.tcbs.com.vn/tcanalysis/v1/finance/{symbol}/financialratio?yearly=0&isAll=true"
        r = requests.get(url, headers=TCBS_HEADERS, timeout=15)
        r.raise_for_status()
        items = r.json()
        if not items or not isinstance(items, list):
            return pd.DataFrame()
        df = pd.DataFrame(items)
        if "year" not in df.columns or "quarter" not in df.columns:
            return pd.DataFrame()

        def num_col(name):
            return pd.to_numeric(df[name], errors="coerce") if name in df.columns else pd.Series([np.nan] * len(df))

        roe_s, roa_s = num_col("roe"), num_col("roa")
        if not roe_s.dropna().empty and roe_s.dropna().abs().median() <= 1.5:
            roe_s = roe_s * 100
        if not roa_s.dropna().empty and roa_s.dropna().abs().median() <= 1.5:
            roa_s = roa_s * 100

        res = pd.DataFrame({
            "year": pd.to_numeric(df["year"], errors="coerce"),
            "quarter": pd.to_numeric(df["quarter"], errors="coerce"),
            "pe": num_col("priceToEarning"),
            "pb": num_col("priceToBook"),
            "ps": num_col("priceToSales"),
            "roe": roe_s,
            "roa": roa_s,
            "eps": num_col("earningPerShare"),
            "bvps": num_col("bookValuePerShare"),
            "ev_ebitda": num_col("evOnEbitda"),
            "market_cap": num_col("marketCap"),
        }).dropna(subset=["year", "quarter"]).copy()

        res["year"] = res["year"].astype(int)
        res["quarter"] = res["quarter"].astype(int)
        res = res[(res["quarter"] >= 1) & (res["quarter"] <= 4)]
        q_end_map = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}
        res["q_end_date"] = res.apply(lambda r: f"{r['year']}-{q_end_map[r['quarter']]}", axis=1)
        return res.sort_values("q_end_date").drop_duplicates(subset=["q_end_date"]).reset_index(drop=True)
    except Exception as e:
        print(f"  [WARN] {symbol} TCBS ratio error: {e}")
        return pd.DataFrame()


def fetch_company_overview(symbol: str) -> dict:
    """Lấy tên công ty & ngành: VNDirect -> vnstock VCI -> TCBS."""
    info = {"name": f"CTCP {symbol}", "sector": "VN-Stock", "pe": None, "pb": None}

    # 1. Thử VNDirect stocks API
    try:
        r = requests.get(f"https://api-finfo.vndirect.com.vn/v4/stocks?q=code:{symbol}", headers=DEFAULT_HEADERS, timeout=12)
        if r.ok:
            data = r.json().get("data", [])
            if data:
                d = data[0]
                info["name"] = d.get("shortName") or d.get("companyName") or info["name"]
                info["sector"] = d.get("industryName") or d.get("floor") or info["sector"]
    except Exception:
        pass

    # 2. Thử vnstock VCI overview
    if HAS_VNSTOCK_V3 and info["sector"] in ("VN-Stock", "HOSE", "HNX", "UPCOM"):
        try:
            ov = Vnstock().stock(symbol=symbol, source="VCI").company.overview()
            if ov is not None and not ov.empty:
                row = ov.iloc[0]
                info["name"] = str(row.get("short_name") or row.get("company_name") or info["name"])
                info["sector"] = str(row.get("icb_name3") or row.get("icb_name2") or info["sector"])
        except Exception:
            pass

    # 3. Thử TCBS overview để lấy snapshot pe/pb mới nhất nếu có
    try:
        r = requests.get(f"https://apipubaws.tcbs.com.vn/tcanalysis/v1/ticker/{symbol}/overview", headers=TCBS_HEADERS, timeout=10)
        if r.ok:
            d = r.json()
            if isinstance(d, dict):
                info["name"] = d.get("shortName") or info["name"]
                info["sector"] = d.get("industry") or info["sector"]
                info["pe"] = d.get("pe")
                info["pb"] = d.get("pb")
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
    start_dt = end_dt - timedelta(days=years * 365 + 60)
    start_str = start_dt.strftime("%Y-%m-%d")

    df_price = fetch_ohlcv_vndirect(symbol, start_str)
    if df_price.empty:
        df_price = fetch_ohlcv_vci(symbol, end_dt, count_back=years * 260 + 60)
    if df_price.empty:
        df_price = fetch_ohlcv_tcbs(symbol, start_dt, end_dt)

    if df_price.empty:
        print(f"  [ERROR] Không lấy được giá OHLCV cho {symbol}")
        return None

    out_path = os.path.join(DATA_DIR, f"{symbol}.json")
    adjusted_flag, adjust_msg = detect_price_adjustment(out_path, df_price)
    if adjusted_flag:
        print(f"  [ADJUSTMENT ALERT] {adjust_msg}")

    # Lấy chỉ số tài chính: ưu tiên VCI (vnstock), dự phòng TCBS
    df_ratio = fetch_ratios_vnstock_vci(symbol)
    if df_ratio.empty:
        df_ratio = fetch_ratios_tcbs(symbol)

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
        time.sleep(0.6)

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
