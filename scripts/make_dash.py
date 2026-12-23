from datetime import datetime
import yfinance as yf
from PIL import Image, ImageDraw, ImageFont
from datetime import datetime, timezone, timedelta

sgt = timezone(timedelta(hours=8))
stamp = datetime.now(sgt).strftime("%d %b %Y  %H:%M SGT")

WIDTH, HEIGHT = 1072, 1448
MODE = "intraday_5m"  # "intraday_5m" (latest session 5m) or "daily_90d" (~3mo trend)

# (label, symbol, market, currency)
HOLDINGS = [
    ("CRM", "CRM", "US", "USD"),
    ("TSLA", "TSLA", "US", "USD"),
    ("NVDA", "NVDA", "US", "USD"),
    ("ASML", "ASML", "US", "USD"),
    ("NFLX", "NFLX", "US", "USD"),
    ("VWRA", "VWRA.L", "LSE", "GBP"),
    ("TSMC", "2330.TW", "TWSE", "TWD"),
    ("OCBC", "O39.SI", "SGX", "SGD"),
    ("UOB", "U11.SI", "SGX", "SGD"),
]

WATCHLIST = [
    ("DBS", "D05.SI", "SGX", "SGD"),
]

FALLBACK = {
    "CRM": [155.0, 154.8, 154.9, 154.5, 154.6],
    "TSLA": [386.6, 389.0, 388.5, 391.2, 392.4],
    "NVDA": [135.1, 135.0, 134.8, 135.0, 134.9],
    "ASML": [1336.6, 1340.0, 1338.5, 1347.0, 1350.0],
    "NFLX": [64.0, 63.7, 63.5, 63.4, 63.22],
    "VWRA.L": [181.4, 181.2, 181.0, 181.1, 180.9],
    "2330.TW": [2120.0, 2105.0, 2090.0, 2080.0, 2070.0],
    "O39.SI": [24.78, 24.72, 24.68, 24.65, 24.60],
    "U11.SI": [33.95, 33.92, 33.90, 33.88, 33.85],
    "D05.SI": [60.88, 60.75, 60.68, 60.60, 60.52],
}


def load_font(size, bold=False):
    candidates = (
        [
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/Library/Fonts/Arial Bold.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
        if bold
        else [
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/Library/Fonts/Helvetica.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    )
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def fetch_series(symbol: str, mode: str):
    try:
        if mode == "daily_90d":
            df = yf.download(symbol, period="3mo", interval="1d", progress=False, auto_adjust=True)
        else:
            df = yf.download(symbol, period="5d", interval="5m", progress=False, auto_adjust=True)

        if df is None or df.empty:
            s = FALLBACK[symbol]
            return s, s[0]

        close = df["Close"].dropna()
        if hasattr(close, "columns"):
            close = close.iloc[:, 0]

        if mode == "intraday_5m":
            last_day = close.index[-1].date()
            day_close = close[close.index.date == last_day]
            if len(day_close) >= 2:
                close = day_close

        series = [float(x) for x in close.tolist()]
        if len(series) < 2:
            s = FALLBACK[symbol]
            return s, s[0]

        ref = series[0] if mode == "intraday_5m" else series[-2]
        return series, ref
    except Exception:
        s = FALLBACK[symbol]
        return s, s[0]


def build_quote(label: str, symbol: str, market: str, currency: str):
    series, ref_val = fetch_series(symbol, MODE)
    last_val = series[-1]
    base_val = ref_val if ref_val else series[0]
    pct = ((last_val - base_val) / base_val * 100.0) if base_val else 0.0
    direction = "up" if pct > 0.05 else ("down" if pct < -0.05 else "flat")
    px_str = f"{last_val:.2f}" if last_val < 100 else f"{last_val:.1f}"
    chg_str = f"{pct:+.1f}%"
    return {
        "label": label,
        "symbol": symbol,
        "market": market,
        "currency": currency,
        "series": series,
        "ref_val": ref_val,
        "pct": pct,
        "abs_pct": abs(pct),
        "direction": direction,
        "px_str": px_str,
        "chg_str": chg_str,
    }


def draw_arrow(draw, cx, cy, direction="flat", size=7, fill=0):
    if direction == "up":
        pts = [(cx, cy - size), (cx - size, cy + size), (cx + size, cy + size)]
    elif direction == "down":
        pts = [(cx, cy + size), (cx - size, cy - size), (cx + size, cy - size)]
    else:
        pts = [(cx - size, cy - 2), (cx + size, cy - 2), (cx + size, cy + 2), (cx - size, cy + 2)]
    draw.polygon(pts, fill=fill)


def draw_spark_area(draw, box, series, ref_val=None):
    x0, y0, x1, y1 = box
    if len(series) < 2:
        return

    vals = list(series) + ([ref_val] if ref_val is not None else [])
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0

    pad_x, pad_y = 3, 6
    w = max(1, (x1 - x0) - pad_x * 2)
    h = max(1, (y1 - y0) - pad_y * 2)

    draw.line([(x0, y1), (x1, y1)], fill=165, width=2)

    if ref_val is not None:
        ref_y = y1 - pad_y - int(((ref_val - lo) / span) * h)
        for x in range(x0, x1, 9):
            draw.line([(x, ref_y), (min(x + 4, x1), ref_y)], fill=195, width=1)

    pts = []
    for i, v in enumerate(series):
        px = x0 + pad_x + int((i / (len(series) - 1)) * w)
        py = y1 - pad_y - int(((v - lo) / span) * h)
        pts.append((px, py))

    draw.polygon([(pts[0][0], y1)] + pts + [(pts[-1][0], y1)], fill=234)
    draw.line(pts, fill=0, width=3)
    ex, ey = pts[-1]
    draw.ellipse([ex - 3, ey - 3, ex + 3, ey + 3], fill=0)


def draw_section_bar(draw, y, title, font):
    draw.rectangle([48, y, WIDTH - 48, y + 32], fill=242)
    draw.text((60, y + 5), title, font=font, fill=35)
    return y + 40


def draw_row(draw, y, row_h, q, fonts):
    f_sym, f_ccy, f_mkt, f_px, f_chg = fonts

    # Left: ticker + currency inline, market below
    label_x = 60
    label_y = y + 12
    draw.text((label_x, label_y), q["label"], font=f_sym, fill=0)
    lbl_bbox = draw.textbbox((0, 0), q["label"], font=f_sym)
    lbl_w = lbl_bbox[2] - lbl_bbox[0]

    ccy_text = f"· {q['currency']}"
    draw.text((label_x + lbl_w + 10, label_y + 5), ccy_text, font=f_ccy, fill=80)
    draw.text((label_x, y + 45), q["market"], font=f_mkt, fill=95)

    # Center-left: right-aligned price, then arrow right next to % change
    right_edge = 545
    px_bbox = draw.textbbox((0, 0), q["px_str"], font=f_px)
    px_w = px_bbox[2] - px_bbox[0]
    draw.text((right_edge - px_w, y + 12), q["px_str"], font=f_px, fill=0)

    chg_bbox = draw.textbbox((0, 0), q["chg_str"], font=f_chg)
    chg_w = chg_bbox[2] - chg_bbox[0]
    chg_x = right_edge - chg_w
    chg_y = y + 45
    draw.text((chg_x, chg_y), q["chg_str"], font=f_chg, fill=65)

    arrow_cx = chg_x - 16
    arrow_cy = chg_y + (chg_bbox[3] - chg_bbox[1]) // 2 + 1
    draw_arrow(draw, arrow_cx, arrow_cy, direction=q["direction"], size=7, fill=0)

    # Right: frameless shaded area chart
    draw_spark_area(
        draw,
        (585, y + 10, WIDTH - 60, y + row_h - 16),
        q["series"],
        ref_val=q["ref_val"],
    )

    # Hairline divider
    draw.line([(48, y + row_h - 2), (WIDTH - 48, y + row_h - 2)], fill=205, width=1)


img = Image.new("L", (WIDTH, HEIGHT), 255)
draw = ImageDraw.Draw(img)

f_title = load_font(44, bold=True)
f_meta = load_font(22, bold=False)
f_sec = load_font(20, bold=True)
f_sym = load_font(26, bold=True)
f_ccy = load_font(19, bold=True)
f_mkt = load_font(18, bold=False)
f_px = load_font(26, bold=True)
f_chg = load_font(20, bold=True)
f_foot = load_font(20, bold=False)

# Masthead
draw.text((48, 34), "PORTFOLIO", font=f_title, fill=0)
stamp = datetime.now().strftime("%d %b %Y  %H:%M")
s_bbox = draw.textbbox((0, 0), stamp, font=f_meta)
draw.text((WIDTH - 48 - (s_bbox[2] - s_bbox[0]), 54), stamp, font=f_meta, fill=80)
draw.line([(48, 96), (WIDTH - 48, 96)], fill=0, width=4)

# Fetch & sort holdings by biggest mover (absolute % change)
holdings_quotes = [build_quote(lbl, sym, mkt, ccy) for lbl, sym, mkt, ccy in HOLDINGS]
holdings_quotes.sort(key=lambda item: item["abs_pct"], reverse=True)

y = draw_section_bar(draw, 110, "HOLDINGS  (9 · BY MOVER)", f_sec)
row_h = 104
for q in holdings_quotes:
    draw_row(draw, y, row_h, q, (f_sym, f_ccy, f_mkt, f_px, f_chg))
    y += row_h

# Watchlist
y += 10
y = draw_section_bar(draw, y, "WATCHLIST  (1)", f_sec)
for lbl, sym, mkt, ccy in WATCHLIST:
    q = build_quote(lbl, sym, mkt, ccy)
    draw_row(draw, y, row_h, q, (f_sym, f_ccy, f_mkt, f_px, f_chg))
    y += row_h

# Footer
mode_lbl = "5M SESSION" if MODE == "intraday_5m" else "90D DAILY"
foot_y = HEIGHT - 118
draw.line([(48, foot_y), (WIDTH - 48, foot_y)], fill=0, width=2)
draw.text((48, foot_y + 20), f"PW3 1072x1448  ·  {mode_lbl}  ·  linkss", font=f_foot, fill=85)

img.save("dashboard.png", optimize=True)
print("Saved dashboard.png")
