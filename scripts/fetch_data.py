#!/usr/bin/env python3
"""
WORLD MONEY FLOW - data fetcher
Yahoo Finance chart API (unofficial) -> data.json
- No fabricated data: failed tickers are null.
- Price performance is NOT ETF flow. They are kept strictly separate.
"""
import json, math, os, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta

JST = timezone(timedelta(hours=9))
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data.json")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"

PERIODS = {"1w": 5, "1m": 21, "3m": 63, "6m": 126, "1y": None}  # None = full available

ASSETS = [
    ("world_equity", "世界株式", "VT"),
    ("us_equity", "米国株式", "SPY"),
    ("jp_equity", "日本株式", "EWJ"),
    ("eu_equity", "欧州株式", "VGK"),
    ("em_equity", "新興国株式", "EEM"),
    ("gov_bond", "国債", "IEF"),
    ("corp_bond", "社債", "LQD"),
    ("cash", "現金・短期金融商品", "SHY"),
    ("gold", "ゴールド", "GLD"),
    ("reit", "REIT", "VNQ"),
    ("oil_commodity", "原油・コモディティ", "USO"),
    ("crypto", "暗号資産", "BTC-USD"),
]
REGIONS = [
    ("us", "米国", "^GSPC", ""),
    ("jp", "日本", "^N225", ""),
    ("cn", "中国", "000001.SS", "上海総合指数。取得失敗時はFXIで代替"),
    ("eu", "欧州", "^STOXX50E", ""),
    ("in", "インド", "^NSEI", ""),
    ("kr", "韓国", "^KS11", ""),
    ("tw", "台湾", "^TWII", ""),
    ("sea", "東南アジア", "ASEA", "Global X FTSE Southeast Asia ETFによる近似"),
    ("latam", "中南米", "ILF", ""),
    ("em_other", "その他新興国", "EEM", ""),
]
# currencies: ticker, display, invert (True if ticker is USDxxx, so currency strength = - USD pair move)
CURRENCIES = [
    ("EUR", "ユーロ", "EURUSD=X", False),
    ("GBP", "英ポンド", "GBPUSD=X", False),
    ("AUD", "豪ドル", "AUDUSD=X", False),
    ("CHF", "スイスフラン", "CHF=X", True),   # USDCHF
    ("JPY", "日本円", "JPY=X", True),          # USDJPY
    ("CNY", "中国人民元", "CNY=X", True),      # USDCNY
    ("USD", "米ドル指数(DXY)", "DX-Y.NYB", False),
]
EXTRA = [
    ("vix", "VIX恐怖指数", "^VIX"),
    ("us10y", "米10年金利", "^TNX"),
    ("hyg", "ハイイールド債(HYG)", "HYG"),
    ("dxy", "ドル指数", "DX-Y.NYB"),
]

RETRYABLE = {429, 503}
RETRY_DELAYS = [10, 30, 60]  # seconds between retries on rate limiting

def fetch_chart(symbol):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol, safe='')}?range=1y&interval=1d"
    last_exc = None
    for attempt in range(1 + len(RETRY_DELAYS)):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.loads(r.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as e:
            last_exc = e
            if e.code in RETRYABLE and attempt < len(RETRY_DELAYS):
                time.sleep(RETRY_DELAYS[attempt])
                continue
            raise
        except urllib.error.URLError as e:
            last_exc = e
            if attempt < len(RETRY_DELAYS):
                time.sleep(RETRY_DELAYS[attempt])
                continue
            raise
    else:
        raise last_exc
    result = data["chart"]["result"][0]
    ts = result.get("timestamp") or []
    closes = result["indicators"]["quote"][0].get("close") or []
    pairs = [(t, c) for t, c in zip(ts, closes) if c is not None]
    if len(pairs) < 10:
        raise ValueError(f"insufficient data: {len(pairs)} points")
    return pairs

def pct(a, b):
    if a is None or b is None or b == 0:
        return None
    return round((a / b - 1) * 100, 2)

def stdev(xs):
    if len(xs) < 2:
        return None
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))

def series_from_pairs(pairs):
    closes = [c for _, c in pairs]
    dates = [datetime.fromtimestamp(t, tz=JST).strftime("%Y-%m-%d") for t, _ in pairs]
    last = closes[-1]
    rets = {}
    for k, n in PERIODS.items():
        if n is None:
            rets[k] = pct(last, closes[0])
        elif len(closes) > n:
            rets[k] = pct(last, closes[-1 - n])
        else:
            rets[k] = None
    daily = [(closes[i] / closes[i-1] - 1) * 100 for i in range(1, len(closes)) if closes[i-1]]
    vol = {}
    for k, n in PERIODS.items():
        seg = daily if n is None else daily[-n:]
        s = stdev(seg)
        vol[k] = round(s, 3) if s is not None else None
    sd = stdev(daily)
    return {
        "latest_price": round(last, 4),
        "latest_date": dates[-1],
        "points": len(closes),
        "returns_pct": rets,
        "volatility_daily_pct": vol,
        "daily_return_std_pct": round(sd, 3) if sd else None,
    }

def get(symbol):
    try:
        return series_from_pairs(fetch_chart(symbol)), None
    except Exception as e:
        return None, str(e)

def clamp(v, lo=0, hi=100):
    return max(lo, min(hi, v))

def load_previous():
    """Previous data.json entries keyed by ticker, for fallback when a fetch fails.

    Returns (by_ticker, generated_at). Empty when no usable previous file exists.
    """
    try:
        with open(OUT, encoding="utf-8") as f:
            prev = json.load(f)
    except Exception:
        return {}, None
    by_ticker = {}
    fields = ("latest_price", "latest_date", "points", "returns_pct",
              "volatility_daily_pct", "daily_return_std_pct")
    for group in ("assets", "regions", "currencies"):
        for e in prev.get(group, []) or []:
            t = e.get("ticker")
            if t and e.get("latest_price") is not None:
                by_ticker[t] = {k: e.get(k) for k in fields}
    for e in (prev.get("risk_indicators") or {}).values():
        t = e.get("ticker")
        if t and e.get("latest_price") is not None:
            by_ticker[t] = {k: e.get(k) for k in fields}
    return by_ticker, prev.get("generated_at")

def main():
    errors = {}
    cache = {}
    prev_by_ticker, prev_generated_at = load_previous()
    fallback_tickers = []
    stats = {"fresh": 0}

    def cached(symbol):
        if symbol not in cache:
            s, err = get(symbol)
            if s is not None:
                stats["fresh"] += 1
                cache[symbol] = s
            elif symbol in prev_by_ticker:
                # Keep yesterday's values instead of blanking the site.
                cache[symbol] = prev_by_ticker[symbol]
                fallback_tickers.append(symbol)
                prev_day = (prev_generated_at or "")[:10]
                errors[symbol] = f"{err} → 前回データ({prev_day})で代替"
            else:
                cache[symbol] = None
                if err:
                    errors[symbol] = err
            time.sleep(1.0)
        return cache[symbol]

    assets = []
    for key, name, ticker in ASSETS:
        s = cached(ticker)
        e = dict(key=key, name=name, ticker=ticker, **(s or {"latest_price": None, "latest_date": None, "returns_pct": None}))
        assets.append(e)

    regions = []
    for key, name, ticker, note in REGIONS:
        use_ticker = ticker
        s = cached(ticker)
        if s is None and ticker == "000001.SS":
            s = cached("FXI"); use_ticker = "FXI"; note = (note + " / 000001.SS取得失敗のためFXIで代替").strip()
        if s is None and ticker == "ASEA":
            s = cached("EWM"); use_ticker = "EWM"; note = (note + " / ASEA取得失敗のためEWM(マレーシア)で代替").strip()
        e = dict(key=key, name=name, ticker=use_ticker, note=note, **(s or {"latest_price": None, "latest_date": None, "returns_pct": None}))
        regions.append(e)

    currencies = []
    usdjpy = cached("JPY=X")
    for code, name, ticker, invert in CURRENCIES:
        s = cached(ticker)
        entry = dict(code=code, name=name, ticker=ticker, **(s or {"latest_price": None, "latest_date": None, "returns_pct": None}))
        # strength vs USD: if USDxxx pair, currency strengthens when pair falls
        if s and s.get("returns_pct"):
            entry["vs_usd_pct"] = {k: (round(-v, 2) if (invert and v is not None) else v) for k, v in s["returns_pct"].items()}
            # vs JPY: currency/JPY change approx = (currency/USD change) - (JPY/USD change) in log approx using returns:
            # cross return = (1+cur_usd)/(1+jpy_usd)-1 where jpy_usd = 1/(USDJPY) return
            if usdjpy and usdjpy.get("returns_pct"):
                vs_jpy = {}
                for k in PERIODS:
                    cu = entry["vs_usd_pct"].get(k)
                    # JPY vs USD return: -(USDJPY return) approx converted:
                    uj = usdjpy["returns_pct"].get(k)
                    if cu is None or uj is None:
                        vs_jpy[k] = None
                    else:
                        jpy_usd_ret = (1 / (1 + uj / 100) - 1) * 100  # return of JPY in USD terms
                        vs_jpy[k] = round(((1 + cu / 100) / (1 + jpy_usd_ret / 100) - 1) * 100, 2)
                entry["vs_jpy_pct"] = vs_jpy
            else:
                entry["vs_jpy_pct"] = None
        else:
            entry["vs_usd_pct"] = None; entry["vs_jpy_pct"] = None
        currencies.append(entry)

    extras = {}
    for key, name, ticker in EXTRA:
        s = cached(ticker)
        extras[key] = dict(name=name, ticker=ticker, **(s or {"latest_price": None, "latest_date": None, "returns_pct": None}))

    # --- Risk On/Off score (reproducible, documented in README) ---
    spy = next((a for a in assets if a["key"] == "us_equity"), None)
    gld = next((a for a in assets if a["key"] == "gold"), None)
    lqd = next((a for a in assets if a["key"] == "corp_bond"), None)
    vix = extras.get("vix", {})
    hyg = extras.get("hyg", {})
    dxy = extras.get("dxy", {})
    def r1m(x):
        try: return x["returns_pct"]["1m"]
        except Exception: return None
    comps = []
    # VIX level inverted: 10->100, 40->0, weight 30
    if vix.get("latest_price") is not None:
        comps.append(("VIX水準（反転）", round(clamp(100 - (vix["latest_price"] - 10) / 30 * 100), 1), 0.30, f"VIX={vix['latest_price']}"))
    if r1m(spy) is not None:
        comps.append(("SPY 1ヶ月騰落", round(clamp(50 + r1m(spy) * 5), 1), 0.25, f"{r1m(spy)}%"))
    if r1m(hyg) is not None and r1m(lqd) is not None:
        diff = round(r1m(hyg) - r1m(lqd), 2)
        comps.append(("HYG−LQD 1ヶ月差", round(clamp(50 + diff * 10), 1), 0.20, f"{diff}%pt"))
    if r1m(spy) is not None and r1m(gld) is not None:
        diff = round(r1m(spy) - r1m(gld), 2)
        comps.append(("SPY−ゴールド 1ヶ月差", round(clamp(50 + diff * 5), 1), 0.15, f"{diff}%pt"))
    if r1m(dxy) is not None:
        comps.append(("ドル指数 1ヶ月変化（反転）", round(clamp(50 - r1m(dxy) * 10), 1), 0.10, f"{r1m(dxy)}%"))
    if comps:
        tw = sum(w for _, _, w, _ in comps)
        score = round(sum(v * w for _, v, w, _ in comps) / tw, 1)
    else:
        score = None
    risk = {
        "score": score,
        "label": ("リスクオン" if score is not None and score >= 60 else "ややリスクオン" if score is not None and score >= 55 else "中立" if score is not None and score >= 45 else "ややリスクオフ" if score is not None and score >= 40 else "リスクオフ" if score is not None else "算出不可"),
        "formula": "加重平均: VIX水準(反転)×30% + SPY1ヶ月騰落×25% + (HYG−LQD)1ヶ月差×20% + (SPY−ゴールド)1ヶ月差×15% + ドル指数1ヶ月変化(反転)×10%。各成分は0-100に正規化。欠損成分は残りの重みで再正規化。",
        "components": [{"name": n, "score": v, "weight": w, "detail": d} for n, v, w, d in comps],
    }

    # --- Alerts ---
    alerts = []
    for group, items in (("資産クラス", assets), ("地域", regions)):
        for it in items:
            if not it.get("returns_pct") or it.get("daily_return_std_pct") is None:
                continue
            r1w = it["returns_pct"].get("1w")
            if r1w is None: continue
            weekly_sigma = it["daily_return_std_pct"] * math.sqrt(5)
            if weekly_sigma and abs(r1w) > 2 * weekly_sigma:
                alerts.append({"type": "異常な価格変動", "target": f"{group}: {it['name']}", "detail": f"1週間 {r1w:+.2f}% は過去1年の週次換算変動(±{weekly_sigma:.2f}%)の2σ超", "period": "1w"})
    if vix.get("returns_pct") and vix["returns_pct"].get("1w") is not None and vix["returns_pct"]["1w"] > 30:
        alerts.append({"type": "VIX急騰", "target": "VIX恐怖指数", "detail": f"1週間で {vix['returns_pct']['1w']:+.1f}% 上昇", "period": "1w"})
    if gld and gld.get("returns_pct") and r1m(gld) is not None and r1m(spy) is not None and r1m(gld) - r1m(spy) > 5:
        alerts.append({"type": "ゴールドへの逃避示唆", "target": "ゴールド", "detail": f"1ヶ月でゴールドが米国株式を {r1m(gld)-r1m(spy):.1f}%pt 上回る（価格面の観測）", "period": "1m"})

    # --- Rule-based summary (never call price performance 'confirmed inflow') ---
    def ranked(items, period="1m"):
        ok = [i for i in items if i.get("returns_pct") and i["returns_pct"].get(period) is not None]
        return sorted(ok, key=lambda x: x["returns_pct"][period], reverse=True)
    ra = ranked(assets, "1m"); rr = ranked(regions, "1m")
    top_a = ", ".join(f"{a['name']}({a['returns_pct']['1m']:+.1f}%)" for a in ra[:3]) if ra else "データ不足"
    bot_a = ", ".join(f"{a['name']}({a['returns_pct']['1m']:+.1f}%)" for a in ra[-3:]) if ra else "データ不足"
    top_r = ", ".join(f"{a['name']}({a['returns_pct']['1m']:+.1f}%)" for a in rr[:3]) if rr else "データ不足"
    summary = {
        "note": "以下は価格データに基づくルールベースの自動総括です。価格上昇を実測の資金流入とは断定せず、「価格面で資金の向かう先として観測される（推定）」と表現しています。実測ETFフローは未接続です。",
        "sections": [
            {"title": "① 今、世界で何が起きているか", "text": f"リスクスコアは {score}（{risk['label']}）。直近1ヶ月で資産クラス上位は {top_a}、地域上位は {top_r} です（価格パフォーマンス）。" if score is not None else "主要データが不足し、全体像の断定はできません。"},
            {"title": "② 資金が集まっている先（価格面・推定）", "text": f"価格面で資金の向かう先として観測されるのは {top_a} です（推定）。これはETF実測フローではなく価格パフォーマンスに基づきます。"},
            {"title": "③ 資金が離れている先（価格面・推定）", "text": f"相対的に弱いのは {bot_a} です（推定）。価格下落と実際の資金流出は同一ではありません。"},
            {"title": "④ 注目すべき変化・異変", "text": ("; ".join(a["detail"] for a in alerts[:3]) if alerts else "現時点で2σ超の異常変動やVIX急騰は検知されていません。")},
            {"title": "⑤ 今後注目すべき市場・資産クラス", "text": f"地域では {top_r} の継続性、資産では上位と下位の乖離が縮小するかを確認してください。実測フロー接続後に検証精度が上がります。"},
        ],
    }

    # If nothing fetched fresh, keep the previous data.json untouched so the
    # site keeps showing yesterday's real data instead of going blank.
    # The workflow then has no diff to commit, so no empty update is pushed.
    if stats["fresh"] == 0 and prev_by_ticker:
        print(f"All fetches failed ({len(errors)} errors); keeping previous data.json ({prev_generated_at}), not overwriting.")
        return 0

    out = {
        "service": "WORLD MONEY FLOW",
        "generated_at": datetime.now(JST).isoformat(),
        "source": "Yahoo Finance chart API (unofficial, query1.finance.yahoo.com/v8/finance/chart)",
        "source_note": "価格データのみ。実測ETF資金フローは含まれません。",
        "fallback_tickers": fallback_tickers,
        "previous_generated_at": prev_generated_at if fallback_tickers else None,
        "periods": list(PERIODS.keys()),
        "period_labels": {"1w": "1週間", "1m": "1ヶ月", "3m": "3ヶ月", "6m": "6ヶ月", "1y": "1年"},
        "assets": assets, "regions": regions, "currencies": currencies,
        "risk_indicators": extras, "risk_score": risk, "alerts": alerts, "summary": summary,
        "etf_flow": {"status": "not_connected", "message": "実測ETFフローはデータソース未接続のため未表示。価格パフォーマンスとは別物として区別しています。"},
        "errors": errors,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    ok = sum(1 for s in cache.values() if s is not None)
    print(f"Wrote {OUT}: {ok}/{len(cache)} tickers OK, fresh={stats['fresh']}, fallback={len(fallback_tickers)}, errors={list(errors.keys())}")
    print(f"risk_score={score} generated_at={out['generated_at']}")
    return 0

if __name__ == "__main__":
    import urllib.parse
    sys.exit(main())
