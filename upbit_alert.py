import os
import time
import requests
import pandas as pd

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]

HEADERS = {"User-Agent": "Mozilla/5.0"}
MIN_TRADE_PRICE_24H = 10_000_000_000  # 24시간 거래대금 100억 원 이상


def send_telegram(msg: str):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    requests.post(url, data={"chat_id": CHAT_ID, "text": msg}, timeout=10)


def wma(series: pd.Series, period: int) -> pd.Series:
    weights = pd.Series(range(1, period + 1), dtype=float)
    weights /= weights.sum()
    return series.rolling(period).apply(lambda x: (x * weights).sum(), raw=True)


def get_high_volume_krw_markets() -> dict:
    markets_res = requests.get("https://api.upbit.com/v1/market/all", headers=HEADERS, timeout=10)
    markets_res.raise_for_status()
    krw_markets = [
        item["market"]
        for item in markets_res.json()
        if item["market"].startswith("KRW-")
    ]

    filtered = {}
    for i in range(0, len(krw_markets), 100):
        chunk = ",".join(krw_markets[i:i + 100])
        ticker_res = requests.get(
            "https://api.upbit.com/v1/ticker",
            params={"markets": chunk},
            headers=HEADERS,
            timeout=10,
        )
        ticker_res.raise_for_status()
        for t in ticker_res.json():
            acc_24h = float(t.get("acc_trade_price_24h", 0))
            if acc_24h >= MIN_TRADE_PRICE_24H:
                filtered[t["market"]] = acc_24h
        time.sleep(0.12)
    return filtered


def get_candles_30m(market: str, count: int = 120) -> pd.DataFrame:
    url = "https://api.upbit.com/v1/candles/minutes/30"
    res = requests.get(
        url,
        params={"market": market, "count": count},
        headers=HEADERS,
        timeout=10,
    )
    res.raise_for_status()
    data = res.json()
    df = pd.DataFrame(data)
    df = df.iloc[::-1].reset_index(drop=True)
    df["close"] = df["trade_price"].astype(float)
    df["value"] = df["candle_acc_trade_price"].astype(float)
    df["wma60"] = wma(df["close"], 60)
    return df


def check_signal(df: pd.DataFrame):
    if len(df) < 65:
        return None

    prev_candle = df.iloc[-3]  # 2봉 전 마감 봉
    last_candle = df.iloc[-2]  # 직전 마감 봉

    if pd.isna(prev_candle["wma60"]) or pd.isna(last_candle["wma60"]):
        return None

    # 1) 30분봉 60가중이평선 돌파 및 상승 전환 초입
    crossed_up = (
        prev_candle["close"] <= prev_candle["wma60"]
        and last_candle["close"] > last_candle["wma60"]
        and last_candle["wma60"] > prev_candle["wma60"]
    )
    if not crossed_up:
        return None

    # 2) 직전 봉 대비 거래대금 2배 이상 급증
    if prev_candle["value"] <= 0:
        return None
    vol_ratio = last_candle["value"] / prev_candle["value"]
    if vol_ratio < 2.0:
        return None

    return {
        "close": last_candle["close"],
        "vol_ratio": vol_ratio,
    }


def scan_once():
    high_vol_markets = get_high_volume_krw_markets()
    hits = []

    for market, acc_24h in high_vol_markets.items():
        try:
            df = get_candles_30m(market, count=120)
            signal = check_signal(df)
            if signal:
                acc_100m = acc_24h / 100_000_000  # 억 원 단위 변환
                hits.append(
                    f"• {market} | 현재가 {signal['close']:,.0f}원 | "
                    f"24h거래대금 {acc_100m:,.0f}억 | 직전봉 대비 {signal['vol_ratio']:.1f}배"
                )
            time.sleep(0.12)
        except Exception:
            continue

    if hits:
        header = "[업비트 30분봉 60가중선 돌파 + 수급포착]\n"
        send_telegram(header + "\n".join(hits))
    print(f"스캔 완료 (대상 {len(high_vol_markets)}종목 / 포착 {len(hits)}종목)")


if __name__ == "__main__":
    scan_once()




    
       
   
