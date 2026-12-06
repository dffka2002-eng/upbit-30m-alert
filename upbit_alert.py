import os
import time
import requests
import pandas as pd

TELEGRAM_TOKEN= os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]

HEADERS = {"User-Agent": "Mozilla/5.0"}


def send_telegram(msg: str):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    requests.post(url, data={"chat_id": CHAT_ID, "text": msg}, timeout=10)


def wma(series: pd.Series, period: int) -> pd.Series:
    weights = pd.Series(range(1, period + 1), dtype=float)
    weights /= weights.sum()
    return series.rolling(period).apply(lambda x: (x * weights).sum(), raw=True)


def get_krw_markets():
    res = requests.get("https://api.upbit.com/v1/market/all", headers=HEADERS, timeout=10)
    res.raise_for_status()
    return [m["market"] for m in res.json() if m["market"].startswith("KRW-")]


def get_candles_30m(market: str, count: int = 120) -> pd.DataFrame:
    url = "https://api.upbit.com/v1/candles/minutes/30"
    res = requests.get(url, params={"market": market, "count": count}, headers=HEADERS, timeout=10)
    res.raise_for_status()
    df = pd.DataFrame(res.json())
    df = df.iloc[::-1].reset_index(drop=True)
    df = df.rename(columns={
        "trade_price": "close",
        "high_price": "high",
        "low_price": "low",
        "candle_acc_trade_volume": "volume"
    })
    return df[["close", "high", "low", "volume"]]


def check_signal(df: pd.DataFrame) -> bool:
    if len(df) < 80:
        return False

    df["wma10"] = wma(df["close"], 10)
    df["wma60"] = wma(df["close"], 60)
    df["vol_ma20"] = df["volume"].rolling(20).mean()

    # 완성된 직전 봉(-2) 기준으로 판정 (진행 중인 현재 봉 -1의 흔들림 완화)
    prev = df.iloc[-3]
    curr = df.iloc[-2]

    # 1. 기간 조정 조건: 직전 8봉(4시간) 고점-저점 변동폭이 8% 이내 (급등 직후 추격 방지)
    consolidation = df.iloc[-10:-2]
    range_pct = (consolidation["high"].max() - consolidation["low"].min()) / consolidation["low"].min()
    is_consolidated = range_pct <= 0.08

    # 2. 60일선(30분봉 60이평) 우상향 전환
    slope_up = curr["wma60"] > prev["wma60"]

    # 3. 10선이 60선 상향 돌파 (정배열 초입) & 종가 60선 위 안착
    cross_up = (prev["wma10"] <= prev["wma60"]) and (curr["wma10"] > curr["wma60"])
    above_60 = curr["close"] > curr["wma60"]

    # 4. 거래량 급증 필터 (20봉 평균 대비 2배 이상)
    vol_spike = curr["volume"] >= curr["vol_ma20"] * 2.0

    return bool(is_consolidated and slope_up and cross_up and above_60 and vol_spike)


def scan_once():
    markets = get_krw_markets()
    hits = []
    for market in markets:
        try:
            df = get_candles_30m(market, count=120)
            if check_signal(df):
                price = df.iloc[-2]["close"]
                hits.append(f"• {market} | 30분봉 60가중선 정배열 초입 (기준가: {price})")
            time.sleep(0.12)  # 업비트 초당 요청 제한 준수
        except Exception:
            continue

    if hits:
        send_telegram("[업비트 30분봉 60선 정배열 초입 포착]\n" + "\n".join(hits))


if __name__ == "__main__":
    markets = get_krw_markets()
    new_hits = []

    for market in markets:
        try:
            df = get_candles_30m(market, count=120)
            if check_signal(df):
                price = df.iloc[-2]["close"]
                new_hits.append(f"• {market} | 30분봉 60가중선 정배열 초입 (기준가: {price})")
            time.sleep(0.12)
        except Exception:
            continue

    if new_hits:
        send_telegram("[업비트 30분봉 60선 정배열 초입 포착]\n" + "\n".join(new_hits))

    print(f"스캔 완료 (포착: {len(new_hits)}개)")
          
