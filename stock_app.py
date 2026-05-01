# ─── stock_app.py  v24.1 급등 예측 탐색기 (공유용) ─────────────
import streamlit as st
import pandas as pd
import numpy as np
import datetime, json, os, time, re, requests

# ── matplotlib 한글 폰트 ──
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

font_path = None
for fp in [
    "C:/Windows/Fonts/malgun.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    "/System/Library/Fonts/AppleGothic.ttf",
]:
    if os.path.exists(fp):
        font_path = fp
        break
if font_path:
    from matplotlib import font_manager
    font_manager.fontManager.addfont(font_path)
    prop = font_manager.FontProperties(fname=font_path)
    plt.rcParams["font.family"] = prop.get_name()
plt.rcParams["axes.unicode_minus"] = False

# ── FinanceDataReader ──
FDR_OK = False
try:
    import FinanceDataReader as fdr
    FDR_OK = True
except Exception:
    pass

# ── streamlit-autorefresh ──
AUTOREFRESH_OK = False
try:
    from streamlit_autorefresh import st_autorefresh
    AUTOREFRESH_OK = True
except Exception:
    pass

# ── 코인 선물 (Binance) ──
COIN_FUTURES = [
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT",
    "ADAUSDT", "AVAXUSDT", "DOTUSDT", "LINKUSDT", "MATICUSDT",
    "BNBUSDT", "LTCUSDT", "ETCUSDT", "FILUSDT", "APTUSDT",
    "ARBUSDT", "OPUSDT", "SUIUSDT", "PEPEUSDT", "SHIBUSDT",
    "NEARUSDT", "ATOMUSDT", "FTMUSDT", "INJUSDT", "TIAUSDT",
    "SEIUSDT", "JUPUSDT", "WIFUSDT", "RUNEUSDT", "AAVEUSDT",
    "MKRUSDT", "RENDERUSDT", "FETUSDT", "ONDOUSDT", "ENAUSDT",
    "TRXUSDT", "TONUSDT", "ICPUSDT", "UNIUSDT", "XLMUSDT",
    "HBARUSDT", "ALGOUSDT", "VETUSDT", "GRTUSDT", "SANDUSDT",
    "MANAUSDT", "AXSUSDT", "GALAUSDT", "IMXUSDT", "LDOUSDT",
]

# ═══════════════════════════════════════════════════════
#  바이낸스 데이터 함수
# ═══════════════════════════════════════════════════════
@st.cache_data(ttl=60)
def get_coin_klines(symbol, interval="1d", limit=200):
    try:
        url = "https://fapi.binance.com/fapi/v1/klines"
        params = {"symbol": symbol, "interval": interval, "limit": limit}
        r = requests.get(url, params=params, timeout=10)
        data = r.json()
        df = pd.DataFrame(data, columns=[
            "Open_time", "Open", "High", "Low", "Close", "Volume",
            "Close_time", "Quote_vol", "Trades", "Buy_vol", "Buy_quote", "Ignore"
        ])
        for col in ["Open", "High", "Low", "Close", "Volume"]:
            df[col] = df[col].astype(float)
        return df
    except:
        return None

@st.cache_data(ttl=30)
def get_funding_rate(symbol):
    try:
        url = "https://fapi.binance.com/fapi/v1/premiumIndex"
        r = requests.get(url, params={"symbol": symbol}, timeout=5)
        data = r.json()
        return round(float(data.get("lastFundingRate", 0)) * 100, 4)
    except:
        return None

@st.cache_data(ttl=30)
def get_long_short_ratio(symbol, period="5m"):
    try:
        url = "https://fapi.binance.com/futures/data/globalLongShortAccountRatio"
        r = requests.get(url, params={"symbol": symbol, "period": period, "limit": 1}, timeout=5)
        data = r.json()
        if data:
            return round(float(data[0].get("longShortRatio", 1)), 3)
    except:
        pass
    return None

@st.cache_data(ttl=30)
def get_open_interest(symbol):
    try:
        url = "https://fapi.binance.com/fapi/v1/openInterest"
        r = requests.get(url, params={"symbol": symbol}, timeout=5)
        data = r.json()
        return round(float(data.get("openInterest", 0)), 2)
    except:
        return None

@st.cache_data(ttl=30)
def get_oi_history(symbol, period="5m", limit=30):
    try:
        url = "https://fapi.binance.com/futures/data/openInterestHist"
        r = requests.get(url, params={"symbol": symbol, "period": period, "limit": limit}, timeout=5)
        data = r.json()
        if data:
            return [float(d.get("sumOpenInterest", 0)) for d in data]
    except:
        pass
    return None

@st.cache_data(ttl=30)
def get_funding_history(symbol, limit=20):
    try:
        url = "https://fapi.binance.com/fapi/v1/fundingRate"
        r = requests.get(url, params={"symbol": symbol, "limit": limit}, timeout=5)
        data = r.json()
        return [round(float(d.get("fundingRate", 0)) * 100, 4) for d in data]
    except:
        return []

def get_funding_trend(symbol, limit=10):
    hist = get_funding_history(symbol, limit=limit)
    if not hist or len(hist) < 3:
        return "데이터 부족", "⚪", 0
    consecutive = 1
    direction = "양" if hist[-1] > 0 else "음"
    for i in range(len(hist)-2, -1, -1):
        if (direction == "양" and hist[i] > 0) or (direction == "음" and hist[i] < 0):
            consecutive += 1
        else:
            break
    if consecutive >= 3 and direction == "양":
        return f"펀딩비 {consecutive}회 연속 양수 → 롱 과열, 숏 유리", "🔴", consecutive
    elif consecutive >= 3 and direction == "음":
        return f"펀딩비 {consecutive}회 연속 음수 → 숏 과열, 롱 유리", "🟢", consecutive
    else:
        return f"펀딩비 방향 혼재 (최근 {direction})", "🟡", consecutive

def get_oi_change(symbol, period="5m", limit=30):
    hist = get_oi_history(symbol, period=period, limit=limit)
    if not hist or len(hist) < 2:
        return None, None
    latest = hist[-1]
    prev = hist[0]
    change_pct = round((latest - prev) / (prev + 1e-9) * 100, 2)
    return latest, change_pct

def get_top_trader_ratio(symbol, period="5m"):
    try:
        url = "https://fapi.binance.com/futures/data/topLongShortPositionRatio"
        r = requests.get(url, params={"symbol": symbol, "period": period, "limit": 1}, timeout=5)
        data = r.json()
        if data:
            return round(float(data[0].get("longShortRatio", 1)), 3)
    except:
        pass
    return None

# ═══════════════════════════════════════════════════════
#  기술 지표 계산 함수
# ═══════════════════════════════════════════════════════
def calc_rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / (loss + 1e-9)
    return 100 - (100 / (1 + rs))

def calc_stoch_rsi(series, period=14):
    rsi = calc_rsi(series, period)
    min_rsi = rsi.rolling(period).min()
    max_rsi = rsi.rolling(period).max()
    return (rsi - min_rsi) / (max_rsi - min_rsi + 1e-9)

def calc_macd(series, fast=12, slow=26, signal=9):
    ema_f = series.ewm(span=fast).mean()
    ema_s = series.ewm(span=slow).mean()
    macd = ema_f - ema_s
    sig = macd.ewm(span=signal).mean()
    hist = macd - sig
    return macd, sig, hist

def calc_bb(series, period=20, std_n=2):
    ma = series.rolling(period).mean()
    std = series.rolling(period).std()
    return ma + std_n * std, ma, ma - std_n * std

def calc_ichimoku(high, low, close):
    tenkan = (high.rolling(9).max() + low.rolling(9).min()) / 2
    kijun = (high.rolling(26).max() + low.rolling(26).min()) / 2
    span_a = ((tenkan + kijun) / 2).shift(26)
    span_b = ((high.rolling(52).max() + low.rolling(52).min()) / 2).shift(26)
    return tenkan, kijun, span_a, span_b

def calc_supertrend(df, period=10, multiplier=3):
    hl2 = (df["High"] + df["Low"]) / 2
    atr = df["High"].combine(df["Close"].shift(), max) - df["Low"].combine(df["Close"].shift(), min)
    atr = atr.rolling(period).mean()
    up = hl2 - multiplier * atr
    dn = hl2 + multiplier * atr
    st_dir = pd.Series(1, index=df.index)
    final_up = up.copy()
    final_dn = dn.copy()
    for i in range(1, len(df)):
        if up.iloc[i] > final_up.iloc[i - 1] if not np.isnan(final_up.iloc[i - 1]) else True:
            final_up.iloc[i] = up.iloc[i]
        else:
            final_up.iloc[i] = final_up.iloc[i - 1]
        if dn.iloc[i] < final_dn.iloc[i - 1] if not np.isnan(final_dn.iloc[i - 1]) else True:
            final_dn.iloc[i] = dn.iloc[i]
        else:
            final_dn.iloc[i] = final_dn.iloc[i - 1]
        if st_dir.iloc[i - 1] == 1:
            if df["Close"].iloc[i] < final_up.iloc[i]:
                st_dir.iloc[i] = -1
            else:
                st_dir.iloc[i] = 1
        else:
            if df["Close"].iloc[i] > final_dn.iloc[i]:
                st_dir.iloc[i] = 1
            else:
                st_dir.iloc[i] = -1
    st_line = pd.Series(np.where(st_dir == 1, final_up, final_dn), index=df.index)
    return st_line, st_dir

def calc_obv(close, volume):
    obv = [0]
    for i in range(1, len(close)):
        if close.iloc[i] > close.iloc[i - 1]:
            obv.append(obv[-1] + volume.iloc[i])
        elif close.iloc[i] < close.iloc[i - 1]:
            obv.append(obv[-1] - volume.iloc[i])
        else:
            obv.append(obv[-1])
    return pd.Series(obv, index=close.index)

def calc_vwap(df):
    tp = (df["High"] + df["Low"] + df["Close"]) / 3
    return (tp * df["Volume"]).cumsum() / (df["Volume"].cumsum() + 1e-9)

def calc_mfi(df, period=14):
    tp = (df["High"] + df["Low"] + df["Close"]) / 3
    mf = tp * df["Volume"]
    pos = pd.Series(0.0, index=df.index)
    neg = pd.Series(0.0, index=df.index)
    for i in range(1, len(df)):
        if tp.iloc[i] > tp.iloc[i - 1]:
            pos.iloc[i] = mf.iloc[i]
        else:
            neg.iloc[i] = mf.iloc[i]
    pos_sum = pos.rolling(period).sum()
    neg_sum = neg.rolling(period).sum()
    mfi = 100 - (100 / (1 + pos_sum / (neg_sum + 1e-9)))
    return mfi

def calc_adx(df, period=14):
    high, low, close = df["High"], df["Low"], df["Close"]
    plus_dm = high.diff().clip(lower=0)
    minus_dm = (-low.diff()).clip(lower=0)
    tr = pd.concat([high - low, (high - close.shift()).abs(), (low - close.shift()).abs()], axis=1).max(axis=1)
    atr = tr.rolling(period).mean()
    plus_di = 100 * (plus_dm.rolling(period).mean() / (atr + 1e-9))
    minus_di = 100 * (minus_dm.rolling(period).mean() / (atr + 1e-9))
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di + 1e-9)
    adx = dx.rolling(period).mean()
    return adx, plus_di, minus_di

def calc_support_resist(df, period=20):
    recent = df.tail(period)
    support = int(recent["Low"].min())
    resist = int(recent["High"].max())
    bb_upper, bb_mid, bb_lower = calc_bb(df["Close"])
    bb_low = bb_lower.iloc[-1]
    bb_high = bb_upper.iloc[-1]
    if not np.isnan(bb_low):
        support = max(support, int(bb_low))
    if not np.isnan(bb_high):
        resist = min(resist, int(bb_high))
    if support >= resist:
        support = int(recent["Low"].min())
        resist = int(recent["High"].max())
    stop_loss = int(support * 0.97)
    return support, resist, stop_loss

def calc_liquidation_zones(price, leverage_list=None):
    if leverage_list is None:
        leverage_list = [5, 10, 20, 25, 50, 100]
    zones = []
    for lev in leverage_list:
        liq_long = round(price * (1 - 1/lev), 4)
        liq_short = round(price * (1 + 1/lev), 4)
        zones.append({"leverage": lev, "long_liq": liq_long, "short_liq": liq_short})
    return zones

# ═══════════════════════════════════════════════════════
#  코인 분석 함수
# ═══════════════════════════════════════════════════════
def analyze_coin(df, symbol, funding, ls_ratio, oi):
    if df is None or len(df) < 30:
        return None
    try:
        c = df["Close"]
        h = df["High"]
        l = df["Low"]
        v = df["Volume"]

        price = round(c.iloc[-1], 4)
        prev = c.iloc[-2]
        change = round((price - prev) / prev * 100, 2)
        vol_avg = v.iloc[-20:].mean()
        vol_ratio = round(v.iloc[-1] / (vol_avg + 1e-9), 2)

        rsi = calc_rsi(c)
        rsi_val = round(rsi.iloc[-1], 1) if not np.isnan(rsi.iloc[-1]) else 50
        stoch_rsi = calc_stoch_rsi(c)
        stoch_val = round(stoch_rsi.iloc[-1] * 100, 1) if not np.isnan(stoch_rsi.iloc[-1]) else 50
        macd_line, macd_sig, macd_hist = calc_macd(c)
        bb_upper, bb_mid, bb_lower = calc_bb(c)

        ema5 = c.ewm(span=5).mean()
        ema20 = c.ewm(span=20).mean()
        ema60 = c.ewm(span=60).mean()

        coin_df = pd.DataFrame({"High": h, "Low": l, "Close": c, "Volume": v})
        st_line, st_dir = calc_supertrend(coin_df)
        obv = calc_obv(c, v)
        obv_ma = obv.rolling(20).mean()
        vwap = calc_vwap(coin_df)
        mfi = calc_mfi(coin_df)
        mfi_val = round(mfi.iloc[-1], 1) if not np.isnan(mfi.iloc[-1]) else 50
        adx, plus_di, minus_di = calc_adx(coin_df)
        adx_val = round(adx.iloc[-1], 1) if not np.isnan(adx.iloc[-1]) else 0

        score = 50
        buy_reasons = []
        sell_reasons = []

        # RSI
        if rsi_val < 30:
            score += 12; buy_reasons.append(f"RSI 과매도({rsi_val})")
        elif rsi_val > 70:
            score -= 12; sell_reasons.append(f"RSI 과매수({rsi_val})")

        # StochRSI
        if stoch_val < 20:
            score += 8; buy_reasons.append(f"StochRSI 과매도({stoch_val})")
        elif stoch_val > 80:
            score -= 8; sell_reasons.append(f"StochRSI 과매수({stoch_val})")

        # MACD
        mh = macd_hist
        if len(mh) > 1 and not np.isnan(mh.iloc[-1]) and not np.isnan(mh.iloc[-2]):
            if mh.iloc[-1] > 0 and mh.iloc[-2] <= 0:
                score += 15; buy_reasons.append("MACD 골든크로스")
            elif mh.iloc[-1] < 0 and mh.iloc[-2] >= 0:
                score -= 15; sell_reasons.append("MACD 데드크로스")

        # 볼린저밴드
        if not np.isnan(bb_lower.iloc[-1]) and price <= bb_lower.iloc[-1]:
            score += 10; buy_reasons.append("볼린저 하단 터치")
        elif not np.isnan(bb_upper.iloc[-1]) and price >= bb_upper.iloc[-1]:
            score -= 10; sell_reasons.append("볼린저 상단 돌파")

        # EMA 배열
        e5, e20, e60 = ema5.iloc[-1], ema20.iloc[-1], ema60.iloc[-1]
        if e5 > e20 > e60:
            score += 10; buy_reasons.append("EMA 정배열 (5>20>60)")
        elif e5 < e20 < e60:
            score -= 10; sell_reasons.append("EMA 역배열 (5<20<60)")

        # SuperTrend
        if len(st_dir) > 1:
            if st_dir.iloc[-1] == 1 and st_dir.iloc[-2] == -1:
                score += 12; buy_reasons.append("슈퍼트렌드 매수 전환")
            elif st_dir.iloc[-1] == -1 and st_dir.iloc[-2] == 1:
                score -= 12; sell_reasons.append("슈퍼트렌드 매도 전환")
            elif st_dir.iloc[-1] == 1:
                score += 3
            elif st_dir.iloc[-1] == -1:
                score -= 3

        # OBV
        if not np.isnan(obv_ma.iloc[-1]):
            if obv.iloc[-1] > obv_ma.iloc[-1] * 1.05:
                score += 8; buy_reasons.append("OBV 상승 (매집 중)")
            elif obv.iloc[-1] < obv_ma.iloc[-1] * 0.95:
                score -= 8; sell_reasons.append("OBV 하락 (매도 중)")

        # VWAP
        vwap_val = vwap.iloc[-1]
        if not np.isnan(vwap_val):
            if price > vwap_val:
                score += 5; buy_reasons.append("VWAP 위 (매수 영역)")
            else:
                score -= 5; sell_reasons.append("VWAP 아래 (매도 영역)")

        # MFI
        if mfi_val < 20:
            score += 10; buy_reasons.append(f"MFI 자금유입 과매도({mfi_val})")
        elif mfi_val > 80:
            score -= 10; sell_reasons.append(f"MFI 자금유출 과매수({mfi_val})")

        # ADX
        if adx_val > 25:
            if plus_di.iloc[-1] > minus_di.iloc[-1]:
                score += 10; buy_reasons.append(f"ADX 강한 상승추세({adx_val})")
            else:
                score -= 10; sell_reasons.append(f"ADX 강한 하락추세({adx_val})")

        # 거래량
        if vol_ratio >= 5 and change > 0:
            score += 10; buy_reasons.append(f"거래량 폭발({vol_ratio}x) + 양봉")
        elif vol_ratio >= 3 and change > 0:
            score += 5; buy_reasons.append(f"거래량 급증({vol_ratio}x) + 양봉")
        elif vol_ratio >= 3 and change < 0:
            score -= 8; sell_reasons.append(f"거래량 급증({vol_ratio}x) + 음봉")

        # 다이버전스
        def detect_div(prices, indicator, window=14):
            if len(prices) < window + 5 or len(indicator) < window + 5:
                return None
            p_recent = prices.iloc[-window:]
            i_recent = indicator.iloc[-window:]
            p_lows = []
            for k in range(1, len(p_recent) - 1):
                if p_recent.iloc[k] <= p_recent.iloc[k-1] and p_recent.iloc[k] <= p_recent.iloc[k+1]:
                    p_lows.append(k)
            if len(p_lows) >= 2:
                l1, l2 = p_lows[-2], p_lows[-1]
                if p_recent.iloc[l2] < p_recent.iloc[l1] and i_recent.iloc[l2] > i_recent.iloc[l1]:
                    return "bullish"
            p_highs = []
            for k in range(1, len(p_recent) - 1):
                if p_recent.iloc[k] >= p_recent.iloc[k-1] and p_recent.iloc[k] >= p_recent.iloc[k+1]:
                    p_highs.append(k)
            if len(p_highs) >= 2:
                h1, h2 = p_highs[-2], p_highs[-1]
                if p_recent.iloc[h2] > p_recent.iloc[h1] and i_recent.iloc[h2] < i_recent.iloc[h1]:
                    return "bearish"
            return None

        rsi_div = detect_div(c, rsi, window=20)
        macd_div = detect_div(c, macd_hist, window=20)
        divergence_text = ""
        if rsi_div == "bullish":
            buy_reasons.append("RSI 상승 다이버전스 (반전↑)"); score += 12
            divergence_text = "🟢 RSI 상승 다이버전스"
        elif rsi_div == "bearish":
            sell_reasons.append("RSI 하락 다이버전스 (반전↓)"); score -= 12
            divergence_text = "🔴 RSI 하락 다이버전스"
        if macd_div == "bullish":
            buy_reasons.append("MACD 상승 다이버전스 (반전↑)"); score += 12
            divergence_text += " 🟢 MACD 상승 다이버전스"
        elif macd_div == "bearish":
            sell_reasons.append("MACD 하락 다이버전스 (반전↓)"); score -= 12
            divergence_text += " 🔴 MACD 하락 다이버전스"

        # 거래량 연속 증가
        vol_up_3 = all(v.iloc[-(i+1)] > v.iloc[-(i+2)] for i in range(3)) if len(v) > 4 else False
        vol_up_5 = all(v.iloc[-(i+1)] > v.iloc[-(i+2)] for i in range(5)) if len(v) > 6 else False
        if vol_up_5:
            score += 8; buy_reasons.append("거래량 5연속 증가")
        elif vol_up_3:
            score += 5; buy_reasons.append("거래량 3연속 증가")

        # 펀딩비
        if funding is not None:
            if funding > 0.05:
                score -= 12; sell_reasons.append(f"펀딩비 과열({funding}%) → 숏 유리")
            elif funding > 0.03:
                score -= 6; sell_reasons.append(f"펀딩비 높음({funding}%)")
            elif funding < -0.03:
                score += 12; buy_reasons.append(f"펀딩비 음수({funding}%) → 롱 유리")
            elif funding < -0.01:
                score += 6; buy_reasons.append(f"펀딩비 낮음({funding}%)")

        # 롱숏 비율
        if ls_ratio is not None:
            if ls_ratio > 2.0:
                score -= 10; sell_reasons.append(f"롱 과밀({ls_ratio}) → 하락 주의")
            elif ls_ratio > 1.5:
                score -= 5; sell_reasons.append(f"롱 우위({ls_ratio})")
            elif ls_ratio < 0.5:
                score += 10; buy_reasons.append(f"숏 과밀({ls_ratio}) → 숏스퀴즈 가능")
            elif ls_ratio < 0.7:
                score += 5; buy_reasons.append(f"숏 우위({ls_ratio})")

        # 충돌 보정
        has_rsi_sell = any("RSI 과매수" in s for s in sell_reasons)
        has_macd_buy = any("MACD 골든크로스" in b for b in buy_reasons)
        if has_rsi_sell and has_macd_buy:
            score -= 5

        score = max(0, min(100, score))

        if score >= 75 and len(buy_reasons) >= 3:
            position = "🟢 롱 (매수)"
        elif score <= 40 and len(sell_reasons) >= 3:
            position = "🔴 숏 (매도)"
        elif score >= 60 and len(buy_reasons) >= 2:
            position = "🟡 롱 관심"
        elif score <= 45 and len(sell_reasons) >= 2:
            position = "🟡 숏 관심"
        else:
            position = "⚪ 관망"

        grade = "A+" if score >= 85 else "A" if score >= 75 else "B" if score >= 60 else "C" if score >= 45 else "D"

        return {
            "symbol": symbol, "name": symbol.replace("USDT", ""),
            "price": price, "change": change,
            "vol_ratio": vol_ratio, "rsi": rsi_val,
            "stoch_rsi": stoch_val, "mfi": mfi_val, "adx": adx_val,
            "score": score, "grade": grade, "position": position,
            "buy": buy_reasons, "sell": sell_reasons,
            "funding": funding, "ls_ratio": ls_ratio, "oi": oi,
            "divergence": divergence_text.strip(),
            "df": df, "ema5": ema5, "ema20": ema20, "ema60": ema60,
            "bb_upper": bb_upper, "bb_mid": bb_mid, "bb_lower": bb_lower,
            "macd_line": macd_line, "macd_sig": macd_sig, "macd_hist": macd_hist,
            "rsi_series": rsi, "mfi_series": mfi,
            "obv": obv, "st_line": st_line, "st_dir": st_dir,
        }
    except:
        return None

# ═══════════════════════════════════════════════════════
#  코인 차트
# ═══════════════════════════════════════════════════════
def draw_coin_chart(r, last_n=60):
    df = r["df"].tail(last_n).reset_index(drop=True)
    fig, axes = plt.subplots(3, 1, figsize=(12, 7), gridspec_kw={"height_ratios": [3, 1, 1]})
    fig.patch.set_facecolor("#0e1117")
    for ax in axes:
        ax.set_facecolor("#0e1117")
        ax.tick_params(colors="white", labelsize=7)
        for spine in ax.spines.values():
            spine.set_color("#333")
    n = len(df)

    ax1 = axes[0]
    draw_candle_bars(ax1, df)
    e5 = r["ema5"].tail(last_n).reset_index(drop=True)
    e20 = r["ema20"].tail(last_n).reset_index(drop=True)
    e60 = r["ema60"].tail(last_n).reset_index(drop=True)
    bu = r["bb_upper"].tail(last_n).reset_index(drop=True)
    bl = r["bb_lower"].tail(last_n).reset_index(drop=True)
    ax1.plot(range(n), e5[:n], color="#ffeb3b", linewidth=0.8, label="EMA5")
    ax1.plot(range(n), e20[:n], color="#ff9800", linewidth=0.8, label="EMA20")
    ax1.plot(range(n), e60[:n], color="#9c27b0", linewidth=0.8, label="EMA60")
    ax1.plot(range(n), bu[:n], color="#616161", linewidth=0.5, linestyle="--")
    ax1.plot(range(n), bl[:n], color="#616161", linewidth=0.5, linestyle="--")
    ax1.set_title(f"{r['symbol']}  ${r['price']:,.4f}  {r['change']:+.2f}%", color="white", fontsize=11)
    ax1.legend(fontsize=7, loc="upper left")

    ax2 = axes[1]
    mh = r["macd_hist"].tail(last_n).reset_index(drop=True)
    colors = ["#ff1744" if v >= 0 else "#2979ff" for v in mh]
    ax2.bar(range(n), mh[:n], color=colors, width=0.7)
    ax2.set_title("MACD", color="white", fontsize=9)

    ax3 = axes[2]
    rs = r["rsi_series"].tail(last_n).reset_index(drop=True)
    ax3.plot(range(n), rs[:n], color="#ffeb3b", linewidth=0.8)
    ax3.axhline(70, color="#ff1744", linewidth=0.5, linestyle="--")
    ax3.axhline(30, color="#4caf50", linewidth=0.5, linestyle="--")
    ax3.set_title("RSI", color="white", fontsize=9)

    plt.tight_layout()
    return fig

def draw_candle_bars(ax, df):
    for i in range(len(df)):
        o, h, l, c = df["Open"].iloc[i], df["High"].iloc[i], df["Low"].iloc[i], df["Close"].iloc[i]
        color = "#ff1744" if c >= o else "#2979ff"
        ax.plot([i, i], [l, h], color=color, linewidth=0.7)
        ax.plot([i, i], [min(o, c), max(o, c)], color=color, linewidth=2.5)

# ═══════════════════════════════════════════════════════
#  주식 분석 함수
# ═══════════════════════════════════════════════════════
STYLES = {
    "단타 (1~3일)": {"key": "short", "tp": 3, "sl": 1.5, "rsi_buy": 35, "rsi_sell": 72, "min_trade_val": 50},
    "스윙 (3~15일)": {"key": "swing", "tp": 10, "sl": 5, "rsi_buy": 40, "rsi_sell": 70, "min_trade_val": 20},
    "중장기 (15일+)": {"key": "long", "tp": 20, "sl": 10, "rsi_buy": 45, "rsi_sell": 75, "min_trade_val": 10},
}

THEME_KW = {
    "2차전지": ["배터리", "리튬", "양극", "음극", "전해", "에코프로", "엘앤에프"],
    "반도체": ["반도체", "칩", "웨이퍼", "팹", "HBM", "SK하이닉스"],
    "AI": ["AI", "인공지능", "딥러닝", "GPT", "엔비디아"],
    "바이오": ["바이오", "제약", "셀트리온", "신약", "임상"],
    "자동차": ["자동차", "EV", "전기차", "현대차", "기아"],
    "로봇": ["로봇", "두산로보", "레인보우"],
    "조선": ["조선", "HD한국조선", "한화오션"],
    "방산": ["방산", "한화에어로", "LIG넥스원"],
    "원전": ["원전", "원자력", "두산에너빌"],
}

EASY = {
    "rsi_buy": "RSI 낮아서 반등 가능", "rsi_sell": "RSI 높아서 과열",
    "macd_buy": "MACD 골든크로스 (상승 전환)", "macd_sell": "MACD 데드크로스 (하락 전환)",
    "bb_buy": "볼린저밴드 하단 터치 (저점 근접)", "bb_sell": "볼린저밴드 상단 돌파 (고점 근접)",
    "ichi_buy": "일목균형 매수 신호", "ichi_sell": "일목균형 매도 신호",
    "st_buy": "슈퍼트렌드 매수 전환", "st_sell": "슈퍼트렌드 매도 전환",
    "obv_buy": "OBV 상승 (매집 중)", "obv_sell": "OBV 하락 (매도 중)",
    "mfi_buy": "자금유입 (MFI 매수)", "mfi_sell": "자금유출 (MFI 매도)",
    "adx_buy": "강한 상승 추세 (ADX)", "adx_sell": "강한 하락 추세 (ADX)",
    "vwap_buy": "VWAP 위 (기관 매수 영역)", "vwap_sell": "VWAP 아래 (기관 매도 영역)",
    "ema_buy": "EMA 정배열 (단기>중기>장기)", "ema_sell": "EMA 역배열 (단기<중기<장기)",
}

def get_theme(name):
    for theme, keywords in THEME_KW.items():
        for kw in keywords:
            if kw in name:
                return theme
    return ""

@st.cache_data(ttl=3600)
def get_stocks(market="KOSDAQ"):
    if not FDR_OK:
        return pd.DataFrame(columns=["Code", "Name"])
    try:
        df = fdr.StockListing(market)
        if df is not None and len(df) > 0:
            if "Code" not in df.columns and "Symbol" in df.columns:
                df = df.rename(columns={"Symbol": "Code"})
            if "Name" not in df.columns and "종목명" in df.columns:
                df = df.rename(columns={"종목명": "Name"})
            return df[["Code", "Name"]].dropna().reset_index(drop=True)
    except:
        pass
    return pd.DataFrame(columns=["Code", "Name"])

def fetch(code, days=200):
    code = str(code).strip()
    if not FDR_OK:
        return None
    try:
        end = datetime.datetime.now()
        start = end - datetime.timedelta(days=days)
        df = fdr.DataReader(code, start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d"))
        if df is not None and len(df) > 20:
            return df
    except:
        pass
    return None

def analyze(df, code, name, cfg):
    code = str(code).strip()
    close = df["Close"]
    high = df["High"]
    low = df["Low"]
    volume = df["Volume"]
    price = int(close.iloc[-1])
    prev_price = int(close.iloc[-2]) if len(close) > 1 else price
    change = round((price - prev_price) / (prev_price + 1e-9) * 100, 2)
    vol_mean = volume.rolling(20).mean().iloc[-1]
    vol_ratio = round(volume.iloc[-1] / (vol_mean + 1e-9), 2)
    trade_val = round(price * volume.iloc[-1] / 1e8, 1)

    ema5 = close.ewm(span=5).mean()
    ema20 = close.ewm(span=20).mean()
    ema60 = close.ewm(span=60).mean()
    rsi = calc_rsi(close)
    rsi_val = round(rsi.iloc[-1], 1) if not np.isnan(rsi.iloc[-1]) else 50
    macd_line, macd_sig, macd_hist = calc_macd(close)
    bb_upper, bb_mid, bb_lower = calc_bb(close)
    st_line, st_dir = calc_supertrend(df)
    obv = calc_obv(close, volume)
    vwap = calc_vwap(df)
    mfi = calc_mfi(df)
    mfi_val = round(mfi.iloc[-1], 1) if not np.isnan(mfi.iloc[-1]) else 50
    adx, plus_di, minus_di = calc_adx(df)
    adx_val = round(adx.iloc[-1], 1) if not np.isnan(adx.iloc[-1]) else 0

    support, resist, stop_loss = calc_support_resist(df)
    tp_price = max(resist, int(price * (1 + cfg["tp"] / 100)))
    sl_price = min(stop_loss, int(price * (1 - cfg["sl"] / 100)))
    theme = get_theme(name)

    buy_reasons = []
    sell_reasons = []
    score = 50

    if rsi_val < cfg["rsi_buy"]:
        buy_reasons.append("rsi_buy"); score += 12
    elif rsi_val > cfg["rsi_sell"]:
        sell_reasons.append("rsi_sell"); score -= 12

    mh = macd_hist
    if len(mh) > 1 and not np.isnan(mh.iloc[-1]) and not np.isnan(mh.iloc[-2]):
        if mh.iloc[-1] > 0 and mh.iloc[-2] <= 0:
            buy_reasons.append("macd_buy"); score += 15
        elif mh.iloc[-1] < 0 and mh.iloc[-2] >= 0:
            sell_reasons.append("macd_sell"); score -= 15

    if not np.isnan(bb_lower.iloc[-1]) and price <= bb_lower.iloc[-1]:
        buy_reasons.append("bb_buy"); score += 10
    elif not np.isnan(bb_upper.iloc[-1]) and price >= bb_upper.iloc[-1]:
        sell_reasons.append("bb_sell"); score -= 10

    if st_dir.iloc[-1] == 1 and len(st_dir) > 1 and st_dir.iloc[-2] == -1:
        buy_reasons.append("st_buy"); score += 12
    elif st_dir.iloc[-1] == -1 and len(st_dir) > 1 and st_dir.iloc[-2] == 1:
        sell_reasons.append("st_sell"); score -= 12

    obv_ma = obv.rolling(20).mean()
    if not np.isnan(obv_ma.iloc[-1]):
        if obv.iloc[-1] > obv_ma.iloc[-1] * 1.05:
            buy_reasons.append("obv_buy"); score += 8
        elif obv.iloc[-1] < obv_ma.iloc[-1] * 0.95:
            sell_reasons.append("obv_sell"); score -= 8

    if mfi_val < 25:
        buy_reasons.append("mfi_buy"); score += 10
    elif mfi_val > 80:
        sell_reasons.append("mfi_sell"); score -= 10

    if adx_val > 25:
        if plus_di.iloc[-1] > minus_di.iloc[-1]:
            buy_reasons.append("adx_buy"); score += 10
        else:
            sell_reasons.append("adx_sell"); score -= 10

    vwap_val = vwap.iloc[-1]
    if not np.isnan(vwap_val):
        if price > vwap_val:
            buy_reasons.append("vwap_buy"); score += 6
        else:
            sell_reasons.append("vwap_sell"); score -= 6

    e5, e20, e60 = ema5.iloc[-1], ema20.iloc[-1], ema60.iloc[-1]
    if e5 > e20 > e60:
        buy_reasons.append("ema_buy"); score += 8
    elif e5 < e20 < e60:
        sell_reasons.append("ema_sell"); score -= 8

    if "rsi_sell" in sell_reasons and "macd_buy" in buy_reasons:
        score -= 5

    score = max(0, min(100, score))
    grade = "A+" if score >= 85 else "A" if score >= 75 else "B+" if score >= 65 else "B" if score >= 55 else "C" if score >= 45 else "D"

    buy_count = len(buy_reasons)
    sell_count = len(sell_reasons)
    if buy_count >= 4:
        verdict = "적극 매수"
    elif buy_count >= 2 and buy_count > sell_count:
        verdict = "매수 관심"
    elif sell_count >= 4:
        verdict = "적극 매도"
    elif sell_count >= 2 and sell_count > buy_count:
        verdict = "매도 관심"
    else:
        verdict = "중립 관망"

    return {
        "code": code, "name": name, "price": price, "change": change,
        "volume": int(volume.iloc[-1]), "vol_ratio": vol_ratio, "trade_val": trade_val,
        "rsi": rsi_val, "mfi": mfi_val, "adx": adx_val,
        "score": score, "grade": grade, "verdict": verdict,
        "buy_reasons": buy_reasons, "sell_reasons": sell_reasons,
        "theme": theme, "tp_price": tp_price, "sl_price": sl_price,
        "support": support, "resist": resist, "stop_loss": stop_loss,
        "df": df, "ema5": ema5, "ema20": ema20, "ema60": ema60,
        "bb_upper": bb_upper, "bb_mid": bb_mid, "bb_lower": bb_lower,
        "macd_line": macd_line, "macd_sig": macd_sig, "macd_hist": macd_hist,
        "rsi_series": rsi, "mfi_series": mfi,
        "obv": obv, "st_line": st_line, "st_dir": st_dir,
    }

def draw_chart(r, cfg, last_n=60):
    df = r["df"].tail(last_n).reset_index(drop=True)
    fig, axes = plt.subplots(4, 1, figsize=(12, 9), gridspec_kw={"height_ratios": [3, 1, 1, 1]})
    fig.patch.set_facecolor("#0e1117")
    for ax in axes:
        ax.set_facecolor("#0e1117")
        ax.tick_params(colors="white", labelsize=7)
        for spine in ax.spines.values():
            spine.set_color("#333")
    n = len(df)

    ax1 = axes[0]
    draw_candle_bars(ax1, df)
    e5 = r["ema5"].tail(last_n).reset_index(drop=True)
    e20 = r["ema20"].tail(last_n).reset_index(drop=True)
    e60 = r["ema60"].tail(last_n).reset_index(drop=True)
    bu = r["bb_upper"].tail(last_n).reset_index(drop=True)
    bl = r["bb_lower"].tail(last_n).reset_index(drop=True)
    ax1.plot(range(n), e5[:n], color="#ffeb3b", linewidth=0.8, label="EMA5")
    ax1.plot(range(n), e20[:n], color="#ff9800", linewidth=0.8, label="EMA20")
    ax1.plot(range(n), e60[:n], color="#9c27b0", linewidth=0.8, label="EMA60")
    ax1.plot(range(n), bu[:n], color="#616161", linewidth=0.5, linestyle="--")
    ax1.plot(range(n), bl[:n], color="#616161", linewidth=0.5, linestyle="--")
    ax1.axhline(r["support"], color="#4caf50", linewidth=1, linestyle="--", label=f"지지 {r['support']:,}")
    ax1.axhline(r["resist"], color="#ff9800", linewidth=1, linestyle="--", label=f"저항 {r['resist']:,}")
    ax1.set_title(f"{r['name']} ({r['code']})  {r['price']:,}원  {r['change']:+.2f}%", color="white", fontsize=11)
    ax1.legend(fontsize=7, loc="upper left")

    ax2 = axes[1]
    mh = r["macd_hist"].tail(last_n).reset_index(drop=True)
    colors = ["#ff1744" if v >= 0 else "#2979ff" for v in mh]
    ax2.bar(range(n), mh[:n], color=colors, width=0.7)
    ax2.set_title("MACD", color="white", fontsize=9)

    ax3 = axes[2]
    rs = r["rsi_series"].tail(last_n).reset_index(drop=True)
    ax3.plot(range(n), rs[:n], color="#ffeb3b", linewidth=0.8)
    ax3.axhline(70, color="#ff1744", linewidth=0.5, linestyle="--")
    ax3.axhline(30, color="#4caf50", linewidth=0.5, linestyle="--")
    ax3.set_title("RSI", color="white", fontsize=9)

    ax4 = axes[3]
    ob = r["obv"].tail(last_n).reset_index(drop=True)
    ax4.plot(range(n), ob[:n], color="#ab47bc", linewidth=0.8)
    ax4.set_title("OBV", color="white", fontsize=9)

    plt.tight_layout()
    return fig

# ═══════════════════════════════════════════════════════
#  파일/워치리스트/가상매매 관리
# ═══════════════════════════════════════════════════════
COIN_WL_FILE = "coin_watchlist.json"
COIN_TRADE_FILE = "coin_paper_trades.json"
WL_FILE = "watchlist.json"

def load_coin_wl():
    if os.path.exists(COIN_WL_FILE):
        with open(COIN_WL_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def save_coin_wl(wl):
    with open(COIN_WL_FILE, "w", encoding="utf-8") as f:
        json.dump(wl, f, ensure_ascii=False, indent=2)

def load_coin_trades():
    try:
        if os.path.exists(COIN_TRADE_FILE):
            with open(COIN_TRADE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return [t for t in data if isinstance(t, dict)]
                elif isinstance(data, dict):
                    converted = []
                    for t in data.get("open", []):
                        if isinstance(t, dict):
                            t["status"] = "open"; converted.append(t)
                    for t in data.get("closed", []):
                        if isinstance(t, dict):
                            t["status"] = "closed"; converted.append(t)
                    save_coin_trades(converted)
                    return converted
        return []
    except:
        return []

def save_coin_trades(trades):
    try:
        with open(COIN_TRADE_FILE, "w", encoding="utf-8") as f:
            json.dump(trades, f, ensure_ascii=False, indent=2)
    except:
        pass

def open_paper_trade(symbol, side, entry_price, leverage, qty_usdt, tp_price=0, sl_price=0):
    trades = load_coin_trades()
    trade = {
        "id": int(time.time() * 1000),
        "symbol": symbol, "side": side,
        "entry_price": entry_price, "leverage": leverage,
        "qty_usdt": qty_usdt,
        "open_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "tp_price": tp_price if tp_price else 0,
        "sl_price": sl_price if sl_price else 0,
        "status": "open",
    }
    trades.append(trade)
    save_coin_trades(trades)
    return trade

def close_paper_trade(trade_id, exit_price):
    trades = load_coin_trades()
    target = None
    for t in trades:
        if isinstance(t, dict) and t.get("id") == trade_id and t.get("status") == "open":
            target = t; break
    if not target:
        return None
    if target["side"] == "LONG":
        pnl_pct = round((exit_price - target["entry_price"]) / target["entry_price"] * 100 * target["leverage"], 2)
    else:
        pnl_pct = round((target["entry_price"] - exit_price) / target["entry_price"] * 100 * target["leverage"], 2)
    pnl_usdt = round(target.get("qty_usdt", 0) * pnl_pct / 100, 2)
    target.update({
        "status": "closed", "exit_price": exit_price,
        "close_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "pnl_pct": pnl_pct, "pnl_usdt": pnl_usdt,
    })
    save_coin_trades(trades)
    return target

def get_paper_stats():
    try:
        trades = load_coin_trades()
        closed = [t for t in trades if isinstance(t, dict) and t.get("status") == "closed"]
        opened = [t for t in trades if isinstance(t, dict) and t.get("status") == "open"]
        if not closed:
            return {"total": 0, "wins": 0, "losses": 0, "win_rate": 0, "total_pnl": 0, "avg_pnl": 0, "open_count": len(opened)}
        wins = [t for t in closed if t.get("pnl_pct", 0) > 0]
        losses = [t for t in closed if t.get("pnl_pct", 0) <= 0]
        total_pnl = round(sum(t.get("pnl_usdt", 0) for t in closed), 2)
        avg_pnl = round(sum(t.get("pnl_pct", 0) for t in closed) / len(closed), 2)
        win_rate = round(len(wins) / len(closed) * 100, 1)
        return {"total": len(closed), "wins": len(wins), "losses": len(losses), "win_rate": win_rate, "total_pnl": total_pnl, "avg_pnl": avg_pnl, "open_count": len(opened)}
    except:
        return {"total": 0, "wins": 0, "losses": 0, "win_rate": 0, "total_pnl": 0, "avg_pnl": 0, "open_count": 0}

def check_paper_tpsl():
    trades = load_coin_trades()
    closed_any = False
    open_trades = [t for t in trades if isinstance(t, dict) and t.get("status") == "open"]
    for t in open_trades:
        tp = t.get("tp_price", 0) or 0
        sl = t.get("sl_price", 0) or 0
        if tp <= 0 and sl <= 0:
            continue
        try:
            resp = requests.get(f"https://fapi.binance.com/fapi/v1/ticker/price?symbol={t['symbol']}", timeout=5)
            current_price = float(resp.json()["price"])
        except:
            continue
        hit = None
        if t["side"] == "LONG":
            if tp > 0 and current_price >= tp: hit = "TP"
            elif sl > 0 and current_price <= sl: hit = "SL"
        else:
            if tp > 0 and current_price <= tp: hit = "TP"
            elif sl > 0 and current_price >= sl: hit = "SL"
        if hit:
            result = close_paper_trade(t["id"], current_price)
            if result:
                closed_any = True
    return closed_any

def load_wl():
    if os.path.exists(WL_FILE):
        with open(WL_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def save_wl(wl):
    with open(WL_FILE, "w", encoding="utf-8") as f:
        json.dump(wl, f, ensure_ascii=False, indent=2)

def add_to_wl(code, name):
    wl = load_wl()
    if not any(w["code"] == code for w in wl):
        wl.append({"code": code, "name": name}); save_wl(wl)

def remove_from_wl(code):
    wl = load_wl()
    wl = [w for w in wl if w["code"] != code]
    save_wl(wl)

# ═══════════════════════════════════════════════════════
#  Streamlit UI
# ═══════════════════════════════════════════════════════
st.set_page_config(page_title="급등 예측 탐색기 v24.1", layout="wide")

st.markdown("""
<style>
@keyframes blink{0%,100%{opacity:1}50%{opacity:0.3}}
.buy-blink{animation:blink 1s infinite;color:#ff1744;font-weight:bold;font-size:1.05em}
.sell-blink{animation:blink 1s infinite;color:#2979ff;font-weight:bold;font-size:1.05em}
.card{background:#1a1a2e;border-radius:12px;padding:16px;margin-bottom:12px;border:1px solid #333}
</style>
""", unsafe_allow_html=True)

# ── 사이드바 ──
with st.sidebar:
    st.markdown("## 🔥 급등 예측 탐색기")
    st.caption("v24.1 공유용 | API 키 불필요")
    st.divider()
    menu = st.radio("", [
        "🪙 코인 선물",
        "📡 주식 스캔/검색",
        "👀 주식 관심종목",
    ], label_visibility="collapsed")
    st.divider()
    if menu == "📡 주식 스캔/검색":
        market = st.selectbox("시장", ["KOSDAQ", "KOSPI"], index=0)
    st.markdown(f"**FDR:** {'🟢' if FDR_OK else '🔴 pip install finance-datareader'}")
    st.markdown(f"**자동갱신:** {'🟢' if AUTOREFRESH_OK else '⚪'}")

# ═══════════════════════════════════════════════════════
#  코인 선물
# ═══════════════════════════════════════════════════════
if menu == "🪙 코인 선물":
    st.header("🪙 코인 선물 분석")
    st.caption("바이낸스 USDT 무기한 선물 | API 키 불필요")
    check_paper_tpsl()

    coin_tabs = st.tabs(["📊 전체 스캔", "🔍 개별 분석", "⭐ 관심종목", "💰 가상매매"])

    # ── 탭 1: 전체 스캔 ──
    with coin_tabs[0]:
        st.subheader("📊 코인 선물 전체 스캔")
        cs_c1, cs_c2 = st.columns(2)
        with cs_c1:
            timeframe = st.selectbox("분석 기간", ["1m","3m","5m","15m","1h","4h","1d"], index=6, key="coin_tf")
        with cs_c2:
            min_score_coin = st.slider("최소 점수", 0, 100, 50, key="coin_min_score")

        if st.button("🔍 코인 전체 스캔 시작", key="coin_scan_btn", use_container_width=True):
            results = []
            prog = st.progress(0)
            status = st.empty()
            total = len(COIN_FUTURES)
            for i, symbol in enumerate(COIN_FUTURES):
                status.text(f"분석 중: {symbol} ({i+1}/{total})")
                prog.progress((i+1)/total)
                try:
                    df = get_coin_klines(symbol, interval=timeframe)
                    if df is None or len(df) < 30:
                        continue
                    funding = get_funding_rate(symbol)
                    ls_ratio = get_long_short_ratio(symbol)
                    oi = get_open_interest(symbol)
                    r = analyze_coin(df, symbol, funding, ls_ratio, oi)
                    if r is not None and isinstance(r, dict) and r.get("score", 0) >= min_score_coin:
                        results.append(r)
                except:
                    continue
                time.sleep(0.1)
            prog.empty(); status.empty()
            st.session_state["coin_scan_results"] = [r for r in results if r is not None and isinstance(r, dict)]
            results = st.session_state["coin_scan_results"]
            if results:
                results.sort(key=lambda x: x.get("score", 0), reverse=True)
                st.success(f"✅ 스캔 완료! {len(results)}개 종목 감지")
            else:
                st.warning("조건에 맞는 종목이 없습니다.")

        if "coin_scan_results" in st.session_state and st.session_state["coin_scan_results"]:
            for r in st.session_state["coin_scan_results"]:
                if not isinstance(r, dict) or "score" not in r:
                    continue
                with st.expander(f"{r['position']} {r['symbol']} | 점수: {r['score']} | ${r['price']:,.4f} ({r['change']:+.2f}%)", expanded=False):
                    m1, m2, m3, m4, m5 = st.columns(5)
                    m1.metric("RSI", f"{r.get('rsi', '-')}")
                    m2.metric("점수", f"{r['score']}")
                    m3.metric("펀딩비", f"{r.get('funding', '-')}")
                    m4.metric("롱숏비", f"{r.get('ls_ratio', '-')}")
                    m5.metric("거래량비", f"{r.get('vol_ratio', '-')}x")
                    if r.get("buy"):
                        st.success("매수: " + " | ".join(r["buy"][:5]))
                    if r.get("sell"):
                        st.error("매도: " + " | ".join(r["sell"][:5]))
                    try:
                        fig = draw_coin_chart(r)
                        st.pyplot(fig); plt.close(fig)
                    except:
                        pass
                    if st.button(f"⭐ 관심종목 추가", key=f"scan_add_wl_{r['symbol']}"):
                        wl = load_coin_wl()
                        if r["symbol"] not in wl:
                            wl.append(r["symbol"]); save_coin_wl(wl)
                            st.success(f"{r['symbol']} 관심종목 추가!")
                        else:
                            st.info("이미 관심종목에 있습니다.")

    # ── 탭 2: 개별 분석 ──
    with coin_tabs[1]:
        st.subheader("🔍 코인 개별 분석")
        coin_input = st.text_input("코인 심볼 입력 (예: BTCUSDT)", value="BTCUSDT", key="coin_single")
        coin_tf2 = st.selectbox("분석 기간", ["1m","3m","5m","15m","1h","4h","1d"], index=6, key="coin_tf2")
        use_mtf = st.checkbox("📊 멀티 타임프레임 분석", value=False, key="use_mtf")

        if st.button("🔍 분석", key="coin_analyze"):
            symbol = coin_input.upper().strip()
            if not symbol.endswith("USDT"):
                symbol += "USDT"
            with st.spinner(f"{symbol} 분석 중..."):
                df = get_coin_klines(symbol, interval=coin_tf2)
                funding = get_funding_rate(symbol)
                ls_ratio = get_long_short_ratio(symbol)
                oi = get_open_interest(symbol)
                fund_hist = get_funding_history(symbol)
                oi_hist = get_oi_history(symbol)
                top_trader = get_top_trader_ratio(symbol)
                fund_trend_text, fund_trend_icon, fund_consec = get_funding_trend(symbol)
                oi_val, oi_chg = get_oi_change(symbol)
                mtf_data = {}
                if use_mtf:
                    for mtf_tf in ["5m", "15m", "1h", "4h", "1d"]:
                        try:
                            mtf_df = get_coin_klines(symbol, interval=mtf_tf)
                            mtf_r = analyze_coin(mtf_df, symbol, funding, ls_ratio, oi)
                            if mtf_r:
                                mtf_data[mtf_tf] = {"score": mtf_r["score"], "position": mtf_r["position"], "rsi": mtf_r.get("rsi", "-")}
                        except:
                            pass
                        time.sleep(0.1)

            if df is None:
                st.error(f"{symbol} 데이터를 가져올 수 없습니다")
            else:
                r = analyze_coin(df, symbol, funding, ls_ratio, oi)
                if r is None:
                    st.error("분석 데이터 부족")
                else:
                    st.session_state["coin_detail"] = {
                        "r": r, "symbol": symbol, "funding": funding,
                        "ls_ratio": ls_ratio, "oi": oi,
                        "fund_hist": fund_hist, "oi_hist": oi_hist,
                        "top_trader": top_trader,
                        "fund_trend_text": fund_trend_text,
                        "fund_trend_icon": fund_trend_icon,
                        "fund_consec": fund_consec,
                        "oi_chg": oi_chg, "mtf_data": mtf_data,
                    }

        if "coin_detail" in st.session_state:
            d = st.session_state["coin_detail"]
            r = d["r"]; symbol = d["symbol"]
            funding = d["funding"]; ls_ratio = d["ls_ratio"]; oi = d["oi"]
            top_trader = d["top_trader"]
            fund_trend_text = d["fund_trend_text"]; fund_trend_icon = d["fund_trend_icon"]
            fund_consec = d["fund_consec"]; oi_chg = d["oi_chg"]
            fund_hist = d["fund_hist"]; oi_hist = d["oi_hist"]
            mtf_data = d.get("mtf_data", {})

            score_color = "#ff4444" if r["score"] >= 80 else "#ff8800" if r["score"] >= 60 else "#4488ff"
            chg_color = "#ff4444" if r["change"] > 0 else "#4488ff"
            st.markdown(f"""
            <div style="background:linear-gradient(135deg,#1a1a2e,#16213e);padding:20px;border-radius:15px;margin-bottom:20px">
                <h2 style="color:white;margin:0">{symbol} <span style="color:{chg_color}">${r['price']:,.4f} ({r['change']:+.2f}%)</span></h2>
                <p style="color:{score_color};font-size:24px;margin:5px 0">점수: {r['score']} | {r['position']}</p>
            </div>""", unsafe_allow_html=True)

            mc1, mc2, mc3, mc4, mc5 = st.columns(5)
            with mc1:
                st.metric("펀딩비", f"{funding}" if funding else "N/A")
            with mc2:
                st.metric("롱숏비율", f"{ls_ratio}" if ls_ratio else "N/A")
            with mc3:
                st.metric("미체결약정", f"{oi}" if oi else "N/A")
            with mc4:
                st.metric("고래비율", f"{top_trader}" if top_trader else "N/A")
            with mc5:
                st.metric("RSI", f"{r.get('rsi', 'N/A')}")

            if fund_consec and fund_consec >= 3:
                st.markdown(f"<div style='background:#2a2a3e;padding:10px;border-radius:8px;margin:10px 0'>{fund_trend_icon} {fund_trend_text}</div>", unsafe_allow_html=True)
            if oi_chg is not None:
                oi_icon = "📈" if oi_chg > 0 else "📉"
                st.markdown(f"{oi_icon} OI 변화율: **{oi_chg:+.2f}%**")

            if mtf_data:
                st.markdown("**📊 멀티 타임프레임 분석**")
                mtf_cols = st.columns(len(mtf_data))
                for i, (tf, info) in enumerate(mtf_data.items()):
                    with mtf_cols[i]:
                        st.markdown(f"<div style='background:#1e1e2e;padding:10px;border-radius:8px;text-align:center'><b>{tf}</b><br>점수: {info['score']}<br>{info['position']}<br>RSI: {info['rsi']}</div>", unsafe_allow_html=True)

            if r.get("buy"):
                st.success("🟢 매수 신호: " + " | ".join(r["buy"][:5]))
            if r.get("sell"):
                st.error("🔴 매도 신호: " + " | ".join(r["sell"][:5]))

            with st.expander("📋 레버리지별 예상 청산가"):
                liq_zones = calc_liquidation_zones(r["price"])
                st.dataframe(pd.DataFrame(liq_zones), use_container_width=True, hide_index=True)

            if fund_hist:
                with st.expander("📊 펀딩비 히스토리"):
                    try:
                        import plotly.graph_objects as go
                        colors = ["green" if x < 0 else "red" for x in fund_hist]
                        fig_f = go.Figure()
                        fig_f.add_trace(go.Bar(y=fund_hist, marker_color=colors))
                        fig_f.update_layout(title="펀딩비 추이", height=300, template="plotly_dark")
                        st.plotly_chart(fig_f, use_container_width=True, key=f"fund_hist_{symbol}")
                    except:
                        st.info("펀딩비 차트를 그릴 수 없습니다.")

            if oi_hist:
                with st.expander("📊 미체결약정 히스토리"):
                    try:
                        import plotly.graph_objects as go
                        fig_oi = go.Figure()
                        fig_oi.add_trace(go.Scatter(y=oi_hist, mode="lines", line=dict(color="cyan")))
                        fig_oi.update_layout(title="미체결약정 추이", height=300, template="plotly_dark")
                        st.plotly_chart(fig_oi, use_container_width=True, key=f"oi_hist_{symbol}")
                    except:
                        st.info("OI 차트를 그릴 수 없습니다.")

            try:
                fig = draw_coin_chart(r)
                st.pyplot(fig); plt.close(fig)
            except:
                pass

            st.markdown("---")
            st.markdown("**⚡ 바로 가상매매 진입**")
            pt_c1, pt_c2 = st.columns(2)
            with pt_c1:
                pt_lev = st.selectbox("레버리지", [5, 10, 20, 25, 50, 100], index=1, key=f"pt_lev_{symbol}")
            with pt_c2:
                pt_qty = st.number_input("투자금 (USDT)", min_value=10.0, value=100.0, step=10.0, key=f"pt_qty_{symbol}")
            tp_c1, tp_c2 = st.columns(2)
            with tp_c1:
                pt_tp = st.number_input("목표가 (TP) - 0이면 없음", min_value=0.0, value=0.0, step=0.01, format="%.4f", key=f"pt_tp_{symbol}")
            with tp_c2:
                pt_sl = st.number_input("손절가 (SL) - 0이면 없음", min_value=0.0, value=0.0, step=0.01, format="%.4f", key=f"pt_sl_{symbol}")
            btn_long, btn_short = st.columns(2)
            with btn_long:
                if st.button("🟢 롱 진입", key=f"pt_long_{symbol}", use_container_width=True, type="primary"):
                    open_paper_trade(symbol, "LONG", r["price"], pt_lev, pt_qty, pt_tp if pt_tp > 0 else None, pt_sl if pt_sl > 0 else None)
                    st.success(f"🟢 롱 진입 완료! 진입가: ${r['price']:,.4f}")
                    time.sleep(1); st.rerun()
            with btn_short:
                if st.button("🔴 숏 진입", key=f"pt_short_{symbol}", use_container_width=True):
                    open_paper_trade(symbol, "SHORT", r["price"], pt_lev, pt_qty, pt_tp if pt_tp > 0 else None, pt_sl if pt_sl > 0 else None)
                    st.success(f"🔴 숏 진입 완료! 진입가: ${r['price']:,.4f}")
                    time.sleep(1); st.rerun()

    # ── 탭 3: 관심종목 ──
    with coin_tabs[2]:
        st.subheader("⭐ 코인 관심종목")
        cwl = load_coin_wl()
        cwl_c1, cwl_c2 = st.columns([3, 1])
        with cwl_c1:
            new_coin = st.text_input("종목 추가 (예: BTCUSDT)", key="cwl_add_input")
        with cwl_c2:
            st.markdown("<br>", unsafe_allow_html=True)
            if st.button("➕ 추가", key="cwl_add_btn"):
                sym = new_coin.upper().strip()
                if sym and not sym.endswith("USDT"):
                    sym += "USDT"
                if sym and sym not in cwl:
                    cwl.append(sym); save_coin_wl(cwl)
                    st.success(f"{sym} 추가 완료!"); st.rerun()

        if not cwl:
            st.info("관심종목이 없습니다. 전체 스캔이나 개별 분석에서 추가하세요.")
        else:
            cwl_tf = st.selectbox("분석 기간", ["1m","3m","5m","15m","1h","4h","1d"], index=6, key="cwl_tf")
            if AUTOREFRESH_OK:
                cwl_auto = st.checkbox("⏱️ 자동 갱신 (30초)", value=False, key="cwl_auto")
                if cwl_auto:
                    st_autorefresh(interval=30000, key="cwl_refresh")

            if st.button("🔄 관심종목 분석", key="cwl_scan_btn", use_container_width=True):
                cwl_results = []
                prog = st.progress(0)
                for i, sym in enumerate(cwl):
                    prog.progress((i+1)/len(cwl))
                    try:
                        df = get_coin_klines(sym, interval=cwl_tf)
                        funding = get_funding_rate(sym)
                        ls_ratio = get_long_short_ratio(sym)
                        oi = get_open_interest(sym)
                        r = analyze_coin(df, sym, funding, ls_ratio, oi)
                        if r:
                            cwl_results.append(r)
                    except:
                        continue
                    time.sleep(0.1)
                prog.empty()
                st.session_state["cwl_results"] = cwl_results

            if "cwl_results" in st.session_state and st.session_state["cwl_results"]:
                for r in st.session_state["cwl_results"]:
                    with st.expander(f"{r['position']} {r['symbol']} | 점수: {r['score']} | ${r['price']:,.4f} ({r['change']:+.2f}%)", expanded=False):
                        wm1, wm2, wm3, wm4 = st.columns(4)
                        wm1.metric("점수", r["score"])
                        wm2.metric("RSI", r.get("rsi", "-"))
                        wm3.metric("펀딩비", r.get("funding", "-"))
                        wm4.metric("거래량비", f"{r.get('vol_ratio', '-')}x")
                        if r.get("buy"):
                            st.success("매수: " + " | ".join(r["buy"][:3]))
                        if r.get("sell"):
                            st.error("매도: " + " | ".join(r["sell"][:3]))
                        try:
                            fig = draw_coin_chart(r)
                            st.pyplot(fig); plt.close(fig)
                        except:
                            pass
                        if st.button(f"❌ {r['symbol']} 삭제", key=f"cwl_del_{r['symbol']}"):
                            cwl = load_coin_wl()
                            if r["symbol"] in cwl:
                                cwl.remove(r["symbol"]); save_coin_wl(cwl)
                                st.success(f"{r['symbol']} 삭제 완료!"); st.rerun()

    # ── 탭 4: 가상매매 ──
    with coin_tabs[3]:
        st.subheader("💰 가상매매 (페이퍼 트레이딩)")
        if AUTOREFRESH_OK:
            coin_auto = st.checkbox("⏱️ 자동 갱신 (30초)", value=False, key="coin_trade_auto")
            if coin_auto:
                st_autorefresh(interval=30000, key="coin_trade_refresh")

        trades = load_coin_trades()
        open_trades = [t for t in trades if isinstance(t, dict) and t.get("status") == "open"]
        closed_trades = [t for t in trades if isinstance(t, dict) and t.get("status") == "closed"]

        stats = get_paper_stats()
        if stats is None:
            stats = {"total": 0, "win_rate": 0, "total_pnl": 0, "avg_pnl": 0}
        stat_c1, stat_c2, stat_c3, stat_c4 = st.columns(4)
        stat_c1.metric("총 거래", stats.get("total", 0))
        stat_c2.metric("승률", f"{stats.get('win_rate', 0):.1f}%")
        stat_c3.metric("총 수익", f"${stats.get('total_pnl', 0):,.2f}")
        stat_c4.metric("평균 수익", f"${stats.get('avg_pnl', 0):,.2f}")

        st.markdown("### 📂 진행 중인 포지션")
        if not open_trades:
            st.info("진행 중인 가상매매가 없습니다. 개별 분석에서 진입하세요.")
        else:
            for t in open_trades:
                sym = t["symbol"]; side = t["side"]; entry = t["entry_price"]
                lev = t["leverage"]; qty = t.get("qty_usdt", 0)
                tp = t.get("tp_price"); sl = t.get("sl_price")
                try:
                    cur_price = float(requests.get(f"https://fapi.binance.com/fapi/v1/ticker/price?symbol={sym}", timeout=5).json()["price"])
                except:
                    cur_price = entry
                pnl_pct = round((cur_price - entry) / entry * 100 * lev, 2) if side == "LONG" else round((entry - cur_price) / entry * 100 * lev, 2)
                pnl_usdt = round(qty * pnl_pct / 100, 2)
                pnl_color = "#00ff88" if pnl_pct >= 0 else "#ff4444"
                side_icon = "🟢" if side == "LONG" else "🔴"
                liq_price = round(entry * (1 - 1/lev), 4) if side == "LONG" else round(entry * (1 + 1/lev), 4)

                st.markdown(f"""
                <div style="background:#1e1e2e;padding:15px;border-radius:10px;margin:10px 0;border-left:4px solid {pnl_color}">
                    <div style="display:flex;justify-content:space-between;align-items:center">
                        <div>
                            <span style="font-size:18px;font-weight:bold;color:white">{side_icon} {sym} {side} {lev}x</span><br>
                            <span style="color:#888">진입: ${entry:,.4f} | 현재: ${cur_price:,.4f} | 청산: ${liq_price:,.4f}</span><br>
                            <span style="color:#888">투자금: ${qty} | TP: {f'${tp:,.4f}' if tp else '없음'} | SL: {f'${sl:,.4f}' if sl else '없음'}</span>
                        </div>
                        <div style="text-align:right">
                            <span style="color:{pnl_color};font-size:24px;font-weight:bold">{pnl_pct:+.2f}%</span><br>
                            <span style="color:{pnl_color};font-size:16px">${pnl_usdt:+,.2f}</span>
                        </div>
                    </div>
                </div>""", unsafe_allow_html=True)

                trade_id = t.get("id", t.get("open_time", sym))
                if st.button(f"💰 {sym} 포지션 종료", key=f"close_{trade_id}"):
                    close_paper_trade(trade_id, cur_price)
                    st.success(f"{sym} 포지션 종료! 수익: {pnl_pct:+.2f}%")
                    time.sleep(1); st.rerun()

        if closed_trades:
            st.markdown("### 📋 거래 내역")
            with st.expander(f"종료된 거래 {len(closed_trades)}건", expanded=False):
                for t in reversed(closed_trades[-20:]):
                    pnl = t.get("pnl_pct", 0)
                    pnl_icon = "✅" if pnl >= 0 else "❌"
                    side_icon = "🟢" if t["side"] == "LONG" else "🔴"
                    st.markdown(f"{pnl_icon} {side_icon} **{t['symbol']}** {t['side']} {t['leverage']}x | ${t['entry_price']:,.4f} → ${t.get('exit_price', 0):,.4f} | **{pnl:+.2f}%** | {t.get('close_time', '')[:16]}")
            if st.button("🗑️ 거래 내역 초기화", key="clear_trades"):
                save_coin_trades([t for t in trades if t.get("status") == "open"])
                st.success("종료된 거래 내역 삭제 완료!"); st.rerun()

# ═══════════════════════════════════════════════════════
#  주식 스캔/검색
# ═══════════════════════════════════════════════════════
elif menu == "📡 주식 스캔/검색":
    st.header("📡 주식 스캔/검색")
    if not FDR_OK:
        st.error("FinanceDataReader가 설치되지 않았습니다.\n`pip install finance-datareader` 실행 후 앱을 재시작하세요.")
    else:
        stocks = get_stocks(market)
        st.subheader("🔍 종목 검색")
        query = st.text_input("종목명 또는 코드 입력")
        style_name = st.selectbox("분석 스타일", list(STYLES.keys()), key="search_style")
        cfg = STYLES[style_name]

        if query:
            query = query.strip()
            matched = stocks[
                stocks["Name"].str.contains(query, case=False, na=False) |
                stocks["Code"].str.contains(query, na=False)
            ]
            if matched.empty:
                st.warning("검색 결과가 없습니다.")
            else:
                for _, row in matched.head(10).iterrows():
                    code = str(row["Code"]).strip()
                    name = str(row["Name"]).strip()
                    with st.expander(f"📋 {name} ({code})", expanded=True):
                        df = fetch(code)
                        if df is not None:
                            r = analyze(df, code, name, cfg)
                            score_color = "#4caf50" if r["score"] >= 80 else "#ff9800" if r["score"] >= 60 else "#f44336"
                            chg_color = "#ff1744" if r["change"] >= 0 else "#2979ff"

                            st.markdown(f"""
                            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">
                                <div><span style="color:{chg_color};font-size:1.3em;font-weight:bold">{r['price']:,}원 ({r['change']:+.2f}%)</span></div>
                                <div><span style="font-size:2em;font-weight:bold;color:{score_color}">{r['score']}점</span> <span style="color:{score_color}">{r['grade']} {r['verdict']}</span></div>
                            </div>""", unsafe_allow_html=True)

                            mc1, mc2, mc3, mc4 = st.columns(4)
                            mc1.metric("RSI", f"{r['rsi']}")
                            mc2.metric("MFI", f"{r['mfi']}")
                            mc3.metric("거래량비", f"{r['vol_ratio']}x")
                            mc4.metric("거래대금", f"{r['trade_val']}억")

                            st.markdown(f"🟢 **지지선:** {r['support']:,}원 | 🟡 **저항선:** {r['resist']:,}원 | 🔴 **손절가:** {r['sl_price']:,}원 | 🎯 **목표가:** {r['tp_price']:,}원")

                            if r["buy_reasons"]:
                                st.success("매수 신호: " + " | ".join([EASY.get(b, b) for b in r["buy_reasons"]]))
                            if r["sell_reasons"]:
                                st.error("매도 신호: " + " | ".join([EASY.get(s, s) for s in r["sell_reasons"]]))

                            if st.button("📊 차트", key=f"chart_{code}"):
                                fig = draw_chart(r, cfg)
                                st.pyplot(fig); plt.close(fig)

                            wl = load_wl()
                            if any(w["code"] == code for w in wl):
                                if st.button("관심 삭제", key=f"rm_wl_{code}"):
                                    remove_from_wl(code); st.rerun()
                            else:
                                if st.button("⭐ 관심 추가", key=f"add_wl_{code}"):
                                    add_to_wl(code, name); st.rerun()
                        else:
                            st.error(f"{name} 데이터를 불러올 수 없습니다.")

        st.divider()
        MIN_SCORE = 80
        if st.button("🚀 전체 스캔 시작", type="primary", use_container_width=True):
            if stocks.empty:
                st.error("종목 리스트를 불러올 수 없습니다.")
            else:
                total = len(stocks)
                all_results = {}
                prog = st.progress(0)
                status = st.empty()
                for style_name_s, cfg_s in STYLES.items():
                    skey = cfg_s["key"]
                    results = []
                    for i in range(total):
                        row = stocks.iloc[i]
                        code = str(row["Code"]).strip()
                        name = str(row["Name"]).strip()
                        status.text(f"[{style_name_s}] {name} ({i+1}/{total})")
                        prog.progress((i+1)/total)
                        try:
                            df = fetch(code)
                            if df is None:
                                continue
                            r = analyze(df, code, name, cfg_s)
                            if r["trade_val"] < cfg_s["min_trade_val"]:
                                continue
                            if r["score"] >= MIN_SCORE:
                                results.append(r)
                        except:
                            continue
                    all_results[skey] = results
                prog.empty(); status.empty()
                st.session_state["stock_scan_results"] = all_results
                total_found = sum(len(v) for v in all_results.values())
                st.success(f"✅ 스캔 완료! {total_found}개 종목 발견")

        if "stock_scan_results" in st.session_state:
            all_results = st.session_state["stock_scan_results"]
            tabs = st.tabs(list(STYLES.keys()))
            for i, (sn, cf) in enumerate(STYLES.items()):
                skey = cf["key"]
                rlist = all_results.get(skey, [])
                with tabs[i]:
                    st.subheader(f"{sn} — {len(rlist)}개")
                    rlist_sorted = sorted(rlist, key=lambda x: x["score"], reverse=True)
                    for r in rlist_sorted:
                        sc = "#4caf50" if r["score"] >= 80 else "#ff9800"
                        with st.expander(f"{r['name']} ({r['code']}) — {r['score']}점 {r['grade']} | {r['verdict']}", expanded=False):
                            st.markdown(f"**{r['price']:,}원** ({r['change']:+.2f}%) | 거래대금 {r['trade_val']}억 | RSI {r['rsi']}")
                            st.markdown(f"🟢 지지 {r['support']:,} | 🎯 목표 {r['tp_price']:,} | 🔴 손절 {r['sl_price']:,}")
                            if r["buy_reasons"]:
                                st.success(" | ".join([EASY.get(b, b) for b in r["buy_reasons"]]))
                            if r["sell_reasons"]:
                                st.error(" | ".join([EASY.get(s, s) for s in r["sell_reasons"]]))

# ═══════════════════════════════════════════════════════
#  주식 관심종목
# ═══════════════════════════════════════════════════════
elif menu == "👀 주식 관심종목":
    st.header("👀 주식 관심종목")
    wl = load_wl()
    if not wl:
        st.info("관심종목이 없습니다. 주식 스캔/검색에서 ⭐ 버튼으로 추가하세요.")
    elif not FDR_OK:
        st.error("FinanceDataReader가 필요합니다. `pip install finance-datareader`")
    else:
        style_name = st.selectbox("분석 스타일", list(STYLES.keys()), key="wl_style")
        cfg = STYLES[style_name]

        if AUTOREFRESH_OK:
            auto_on = st.checkbox("⏱️ 자동 갱신 (60초)", value=False, key="wl_auto")
            if auto_on:
                st_autorefresh(interval=60000, key="wl_refresh")

        for item in wl:
            code = str(item["code"]).strip()
            name = item["name"]
            df = fetch(code)
            if df is None:
                st.error(f"{name} 데이터 실패"); continue

            r = analyze(df, code, name, cfg)
            sc = "#4caf50" if r["score"] >= 80 else "#ff9800" if r["score"] >= 60 else "#f44336"
            chg_c = "#ff1744" if r["change"] >= 0 else "#2979ff"

            st.markdown(f"""
            <div style="background:#1a1a2e;padding:12px;border-radius:10px;margin:6px 0;display:flex;justify-content:space-between;align-items:center">
                <div><b>{name}</b> ({code}) <span style="color:{chg_c};font-weight:bold">{r['price']:,}원 ({r['change']:+.2f}%)</span></div>
                <div><span style="font-size:1.4em;font-weight:bold;color:{sc}">{r['score']}점</span> {r['grade']} {r['verdict']}</div>
            </div>""", unsafe_allow_html=True)

            with st.expander("상세 보기", expanded=False):
                if r["buy_reasons"]:
                    st.success("매수: " + " | ".join([EASY.get(b, b) for b in r["buy_reasons"]]))
                if r["sell_reasons"]:
                    st.error("매도: " + " | ".join([EASY.get(s, s) for s in r["sell_reasons"]]))
                st.markdown(f"지지 {r['support']:,} | 저항 {r['resist']:,} | 목표 {r['tp_price']:,} | 손절 {r['sl_price']:,}")
                if st.button("📊 차트", key=f"wl_chart_{code}"):
                    fig = draw_chart(r, cfg)
                    st.pyplot(fig); plt.close(fig)
                if st.button("❌ 삭제", key=f"wl_del_{code}"):
                    remove_from_wl(code); st.rerun()

# ── 푸터 ──
st.divider()
st.caption(f"🔥 급등 예측 탐색기 v24.1 공유용 | {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')} | ⚠️ 투자 판단의 책임은 본인에게 있습니다.")
