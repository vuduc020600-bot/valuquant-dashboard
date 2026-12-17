import json
import os
import time
from datetime import datetime, timedelta
import numpy as np
import pandas as pd
import requests

# Thử import vnstock (v3)
try:
    from vnstock import Vnstock
    HAS_VNSTOCK = True
except Exception:
    HAS_VNSTOCK = False

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WATCHLIST_PATH = os.path.join(ROOT_DIR, "watchlist.json")
DATA_DIR = os.path.join(ROOT_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)


def normalize_vnd_prices(df: pd.DataFrame) -> pd.DataFrame:
    """Chuẩn hóa đơn vị giá về VNĐ (một số API trả về nghìn đồng như 26.5 thay vì 26500)."""
    if df.empty:
        return df
    median_close = df["close"].median()
    if pd.notna(median_close) and median_close < 1000:
        for col in ["open", "high", "low", "close"]:
            if col in df.columns:
                df[col] = (df[col] * 1000).round(0)
    else:
        for col in ["open", "high", "low", "close"]:
            if col in df.columns:
                df[col] = df[col].round(0)
    return df


def fetch_ohlcv_vci_or_tcbs(symbol: str, start_str: str, end_str: str) -> pd.DataFrame:
    """Lấy lịch sử OHLCV đã điều chỉnh (đã chia) qua vnstock (VCI -> fallback TCBS)."""
    if not HAS_VNSTOCK:
        return pd.DataFrame()

    for source in ["VCI", "TCBS"]:
        try:
            stock = Vnstock().stock(symbol=symbol, source=source)
            df = stock.quote.history(start=start_str, end=end_str, interval="1D")
            if df is not None and not df.empty:
                df = df.rename(columns={"time": "date"})
                df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
                df = df[["date", "open", "high", "low", "close", "volume"]].dropna()
                df = df.drop_duplicates(subset=["date"]).sort_values("date").reset_index(drop=True)
                return normalize_vnd_prices(df)
        except Exception as e:
            print(f"  [WARN] {symbol} quote {source} error: {e}")
            time.sleep(0.5)
    return pd.DataFrame()


def fetch_ohlcv_vndirect_fallback(symbol: str, start_str: str) -> pd.DataFrame:
    """Fallback trực tiếp API VNDirect (adOpen, adHigh, adLow, adClose là giá ĐÃ CHIA)."""
    try:
        url = (
            f"https://api-finfo.vndirect.com.vn/v4/stock_prices"
            f"?sort=date:asc&q=code:{symbol}~date:gte:{start_str}&size=2000"
        )
        headers = {"User-Agent": "Mozilla/5.0"}
        r = requests.get(url, headers=headers, timeout=15)
        r.raise_for_status()
        items = r.json().get("data", [])
        if not items:
            return pd.DataFrame()
        df = pd.DataFrame(items)
        out = pd.DataFrame({
            "date": df["date"],
            "open": pd.to_numeric(df.get("adOpen", df["open"]), errors="coerce") * 1000,
            "high": pd.to_numeric(df.get("adHigh", df["high"]), errors="coerce") * 1000,
            "low": pd.to_numeric(df.get("adLow", df["low"]), errors="coerce") * 1000,
            "close": pd.to_numeric(df.get("adClose", df["close"]), errors="coerce") * 1000,
            "volume": pd.to_numeric(df.get("nmVolume", 0), errors="coerce"),
        }).dropna()
        out = out.drop_duplicates(subset=["date"]).sort_values("date").reset_index(drop=True)
        return normalize_vnd_prices(out)
    except Exception as e:
        print(f"  [WARN] {symbol} VNDirect fallback error: {e}")
        return pd.DataFrame()


def flatten_col_name(col) -> str:
    if isinstance(col, tuple):
        return " | ".join([str(c).strip() for c in col if str(c).strip()])
    return str(col).strip()


def extract_col(df: pd.DataFrame, keywords: list) -> pd.Series:
    """Tìm cột khớp từ khóa trong bảng chỉ số tài chính."""
    for col in df.columns:
        low = col.lower()
        for kw in keywords:
            if kw.lower() in low:
                return pd.to_numeric(df[col], errors="coerce")
    return pd.Series([np.nan] * len(df), index=df.index)


def fetch_financial_ratios(symbol: str) -> pd.DataFrame:
    """Lấy bảng chỉ số tài chính theo quý: P/E, P/B, P/S, ROE, ROA, EPS, BVPS, Vốn hóa."""
    if not HAS_VNSTOCK:
        return pd.DataFrame()

    for source in ["VCI", "TCBS"]:
        try:
            stock = Vnstock().stock(symbol=symbol, source=source)
            df = stock.finance.ratio(period="quarter", lang="en", dropna=True)
            if df is None or df.empty:
                continue

            df = df.copy()
            df.columns = [flatten_col_name(c) for c in df.columns]

            year_s = extract_col(df, ["yearreport", "year"])
            quarter_s = extract_col(df, ["lengthreport", "quarter"])

            if year_s.isna().all() or quarter_s.isna().all():
                # Một số bảng dùng index là năm-quý
                df = df.reset_index()
                df.columns = [flatten_col_name(c) for c in df.columns]
                year_s = extract_col(df, ["yearreport", "year"])
                quarter_s = extract_col(df, ["lengthreport", "quarter"])

            res = pd.DataFrame({
                "year": year_s,
                "quarter": quarter_s,
                "pe": extract_col(df, ["p/e", "pe"]),
                "pb": extract_col(df, ["p/b", "pb"]),
                "ps": extract_col(df, ["p/s", "ps"]),
                "roe": extract_col(df, ["roe"]),
                "roa": extract_col(df, ["roa"]),
                "eps": extract_col(df, ["eps"]),
                "bvps": extract_col(df, ["bvps"]),
                "ev_ebitda": extract_col(df, ["ev/ebitda"]),
                "market_cap": extract_col(df, ["market cap", "vốn hóa"]),
            })

            res = res.dropna(subset=["year", "quarter"]).copy()
            res["year"] = res["year"].astype(int)
            res["quarter"] = res["quarter"].astype(int)

            # Quy đổi ngày kết thúc quý
            q_end_map = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}
            res["q_end_date"] = res.apply(
                lambda r: f"{r['year']}-{q_end_map.get(r['quarter'], '12-31')}", axis=1
            )
            res = res.sort_values("q_end_date").drop_duplicates(subset=["q_end_date"]).reset_index(drop=True)
            return res
        except Exception as e:
            print(f"  [WARN] {symbol} ratio {source} error: {e}")
            time.sleep(0.5)
    return pd.DataFrame()


def fetch_company_overview(symbol: str) -> dict:
    """Lấy tên công ty và ngành."""
    info = {"name": f"CTCP {symbol}", "sector": "VN-Stock"}
    if not HAS_VNSTOCK:
        return info
    try:
        stock = Vnstock().stock(symbol=symbol, source="TCBS")
        ov = stock.company.overview()
        if ov is not None and not ov.empty:
            row = ov.iloc[0]
            info["name"] = str(row.get("shortName") or row.get("companyName") or info["name"])
            info["sector"] = str(row.get("industry") or row.get("industryName") or info["sector"])
    except Exception:
        pass
    return info


def detect_price_adjustment(existing_path: str, new_df: pd.DataFrame) -> tuple[bool, str]:
    """
    Kiểm tra xem hôm nay cổ phiếu có bị chia giá (cổ tức/tách cổ phiếu) hay không.
    So sánh giá đóng cửa của 20 phiên gần nhất trong file cũ với dữ liệu mới cào.
    Nếu có ngày sai lệch > 0.5% -> Xác nhận có chia giá -> Cần cập nhật toàn bộ lịch sử 5 năm.
    """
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
                diff_ratio = abs(float(row["close"]) - old_map[d]) / old_map[d]
                if diff_ratio > 0.005:  # Lệch > 0.5%
                    msg = f"Phát hiện chia/điều chỉnh giá ngày {d} (Cũ: {old_map[d]:,.0f} -> Mới: {row['close']:,.0f}). Đã đồng bộ lại toàn bộ lịch sử 5 năm!"
                    return True, msg
        return False, "Giá lịch sử khớp, không có sự kiện chia giá"
    except Exception as e:
        return True, f"Tải lại toàn bộ do lỗi đọc file cũ: {e}"


def map_daily_valuations(df_price: pd.DataFrame, df_ratio: pd.DataFrame) -> pd.DataFrame:
    """
    Tính P/B và P/E cho TỪNG NGÀY trong 5 năm dựa trên giá đã chia và báo cáo quý:
    - Neo P/B, P/E chuẩn tại ngày cuối mỗi quý (không bị lệch do chia tách trong quá khứ).
    - Nội suy theo tỷ lệ biến động giá đã điều chỉnh giữa ngày t và ngày neo quý.
    """
    df = df_price.copy()
    if df_ratio.empty:
        df["pb"] = np.nan
        df["pe"] = np.nan
        return df

    # Tìm giá đóng cửa gần nhất tại ngày kết thúc quý
    q_records = []
    for _, qr in df_ratio.iterrows():
        qd = qr["q_end_date"]
        sub = df[df["date"] <= qd]
        if sub.empty:
            continue
        anchor_close = float(sub.iloc[-1]["close"])
        if anchor_close > 0:
            q_records.append({
                "q_date": sub.iloc[-1]["date"],
                "anchor_close": anchor_close,
                "q_pb": qr["pb"],
                "q_pe": qr["pe"],
            })

    if not q_records:
        df["pb"] = np.nan
        df["pe"] = np.nan
        return df

    q_df = pd.DataFrame(q_records).sort_values("q_date").drop_duplicates("q_date")

    # Merge backward: mỗi ngày lấy mốc báo cáo quý gần nhất đã công bố (tạm dùng q_date <= date)
    df_merged = pd.merge_asof(
        df.sort_values("date"),
        q_df.sort_values("q_date"),
        left_on="date",
        right_on="q_date",
        direction="backward"
    )

    # Những ngày đầu chưa có quý trước đó thì lấy quý gần nhất kế tiếp
    df_merged["anchor_close"] = df_merged["anchor_close"].bfill()
    df_merged["q_pb"] = df_merged["q_pb"].bfill()
    df_merged["q_pe"] = df_merged["q_pe"].bfill()

    df_merged["pb"] = (df_merged["q_pb"] * (df_merged["close"] / df_merged["anchor_close"])).round(2)
    df_merged["pe"] = (df_merged["q_pe"] * (df_merged["close"] / df_merged["anchor_close"])).round(2)

    return df_merged


def process_symbol(symbol: str, years: int) -> dict | None:
    print(f"\n>>> Đang xử lý mã {symbol}...")
    end_dt = datetime.now()
    start_dt = end_dt - timedelta(days=years * 365 + 45)
    start_str = start_dt.strftime("%Y-%m-%d")
    end_str = end_dt.strftime("%Y-%m-%d")

    df_price = fetch_ohlcv_vci_or_tcbs(symbol, start_str, end_str)
    if df_price.empty:
        df_price = fetch_ohlcv_vndirect_fallback(symbol, start_str)

    if df_price.empty:
        print(f"  [ERROR] Không lấy được dữ liệu giá cho {symbol}")
        return None

    out_path = os.path.join(DATA_DIR, f"{symbol}.json")
    adjusted_flag, adjust_msg = detect_price_adjustment(out_path, df_price)
    if adjusted_flag:
        print(f"  [ADJUSTMENT ALERT] {adjust_msg}")

    df_ratio = fetch_financial_ratios(symbol)
    df_final = map_daily_valuations(df_price, df_ratio)
    overview = fetch_company_overview(symbol)

    # Chỉ lấy đúng số năm cấu hình
    cutoff_date = (end_dt - timedelta(days=years * 365)).strftime("%Y-%m-%d")
    df_final = df_final[df_final["date"] >= cutoff_date].reset_index(drop=True)

    # Chuẩn bị lịch sử từng ngày (OHLCV + P/B + P/E)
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

    # Lấy các chỉ số tài chính bổ sung của quý mới nhất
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

    print(f"  [OK] Đã lưu {symbol}.json ({len(history_records)} phiên) | Giá: {latest_bar['close']:,} | P/B: {latest_bar['pb']} | P/E: {latest_bar['pe']}")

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
        time.sleep(0.8)  # Tránh bị rate-limit API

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
