# ============================================================
#  Crypto Signal Proxy — Free Binance relay for Google Sheets
#  Deploy this on Render.com (free tier)
#  No API key needed — relays public Binance futures endpoints
# ============================================================

from flask import Flask, jsonify, request
import requests

app = Flask(__name__)

BINANCE = "https://fapi.binance.com"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}

def binance_get(path, params=None):
    try:
        r = requests.get(f"{BINANCE}{path}", params=params, headers=HEADERS, timeout=10)
        r.raise_for_status()
        return r.json(), None
    except requests.exceptions.HTTPError as e:
        return None, f"HTTP {r.status_code}"
    except Exception as e:
        return None, str(e)

# ── Health check ─────────────────────────────────────────────
@app.route("/")
def health():
    return jsonify({"status": "ok", "service": "crypto-signal-proxy"})

# ── BATCH endpoint — main one used by Google Sheets ──────────
# Call: GET /batch?coins=BTC,ETH,SOL
# Returns all data for each coin in one response
@app.route("/batch")
def batch():
    coins_param = request.args.get("coins", "")
    if not coins_param:
        return jsonify({"error": "No coins specified. Use ?coins=BTC,ETH,SOL"}), 400

    coins   = [c.strip().upper() for c in coins_param.split(",") if c.strip()]
    symbols = [c if c.endswith("USDT") else c + "USDT" for c in coins]

    # ── 2 bulk calls for all coins at once ──
    prices_data,  _ = binance_get("/fapi/v1/premiumIndex")
    tickers_data, _ = binance_get("/fapi/v1/ticker/24hr")

    prices_map  = {}
    tickers_map = {}

    if prices_data:
        for item in prices_data:
            s = item.get("symbol","")
            if s in symbols:
                prices_map[s] = {
                    "price":   float(item.get("markPrice", 0)),
                    "funding": float(item.get("lastFundingRate", 0)),
                }

    if tickers_data:
        for item in tickers_data:
            s = item.get("symbol","")
            if s in symbols:
                tickers_map[s] = {
                    "pct24h": float(item.get("priceChangePercent", 0)) / 100,
                    "volume": float(item.get("quoteVolume", 0)),
                }

    # ── Per-coin calls for klines (1h, 4h) and L/S ──
    result = {}
    for sym in symbols:
        coin = sym.replace("USDT", "")

        # 1h % change
        kd1, _ = binance_get("/fapi/v1/klines", {"symbol": sym, "interval": "1h", "limit": 2})
        pct1h = 0.0
        if kd1 and len(kd1) >= 2:
            prev  = float(kd1[0][1])
            close = float(kd1[1][4])
            pct1h = (close - prev) / prev if prev > 0 else 0.0

        # 4h % change
        kd4, _ = binance_get("/fapi/v1/klines", {"symbol": sym, "interval": "4h", "limit": 2})
        pct4h = 0.0
        if kd4 and len(kd4) >= 2:
            prev  = float(kd4[0][1])
            close = float(kd4[1][4])
            pct4h = (close - prev) / prev if prev > 0 else 0.0

        # L/S ratio
        ls_data, _ = binance_get("/futures/data/globalLongShortAccountRatio", {
            "symbol": sym, "period": "1h", "limit": 1
        })
        ls = 1.0
        if ls_data and len(ls_data) > 0:
            ls = float(ls_data[0].get("longShortRatio", 1.0))

        pm = prices_map.get(sym, {})
        tm = tickers_map.get(sym, {})

        result[coin] = {
            "price":   pm.get("price",   0.0),
            "funding": pm.get("funding", 0.0),
            "pct1h":   pct1h,
            "pct4h":   pct4h,
            "pct24h":  tm.get("pct24h",  0.0),
            "volume":  tm.get("volume",  0.0),
            "ls":      ls,
        }

    return jsonify(result)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=10000)
