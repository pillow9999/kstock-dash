import math
from datetime import datetime, timezone, timedelta
import yfinance as yf
from PIL import Image, ImageDraw, ImageFont

sgt = timezone(timedelta(hours=8))
WIDTH, HEIGHT = 1072, 1448
MODE = "intraday_5m"  # "intraday_5m" (latest session 5m) or "daily_90d" (~3mo trend)

# (label, symbol, market, currency)
HOLDINGS = [
    ("CRM", "CRM", "US", "USD"),
    ("TSLA", "TSLA", "US", "USD"),
    ("NVDA", "NVDA", "US", "USD"),
    ("ASML", "ASML", "US", "USD"),
    ("NFLX", "NFLX", "US", "USD"),
    ("VWRA", "VWRA.L", "LSE", "USD"),
    ("TSMC", "2330.TW", "TWSE", "TWD"),
    ("OCBC", "O39.SI", "SGX", "SGD"),
    ("UOB", "U11.SI", "SGX", "SGD"),
]

WATCHLIST = [
    ("DBS", "D05.SI", "SGX", "SGD"),
]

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


def fetch_series(symbol, mode):
    intraday = mode == "intraday_5m"
    df = yf.download(symbol, period="5d" if intraday else "3mo",
                     interval="5m" if intraday else "1d", progress=False,
                     auto_adjust=True, timeout=10)
    if df is None or df.empty:
        raise ValueError("empty response")
    close = df["Close"]
    if hasattr(close, "columns"):
        close = close.iloc[:, 0]
    close = close.sort_index()
    if intraday and close.index.tz is None:
        raise ValueError("missing timezone")
    if len(close) and not math.isfinite(float(close.iloc[-1])):
        raise ValueError("invalid latest close")
    close = close.dropna()
    if close.empty:
        raise ValueError("no closing prices")
    last = close.index[-1]
    if intraday:
        close = close[close.index.date == last.date()]
    series = [float(v) for v in close.tolist()]
    if not series or not all(math.isfinite(v) and v > 0 for v in series):
        raise ValueError("invalid prices")
    if intraday and last.tzinfo is not None:
        stamp = last.astimezone(sgt).strftime("%d %b %H:%M SGT")
    else:
        stamp = last.strftime("%d %b %H:%M" if intraday else "%d %b %Y")
    return series, stamp


def build_quote(label, symbol, market, currency):
    row = dict(label=label, symbol=symbol, market=market, currency=currency,
               abs_pct=-1, series=[], stamp="", px_str="N/A")
    try:
        series, stamp = fetch_series(symbol, MODE)
    except Exception as exc:
        print(f"::warning::No data for {symbol} ({type(exc).__name__})")
        return row
    print(f"{symbol} bar={stamp} retrieved={datetime.now(sgt).isoformat(timespec='seconds')}")
    last = series[-1]
    row.update(series=series, stamp=stamp,
               px_str=f"{last:.2f}" if last < 100 else f"{last:.1f}")
    if len(series) < 2:
        return row
    ref = series[0] if MODE == "intraday_5m" else series[-2]
    pct = (last - ref) / ref * 100
    row.update(ref_val=ref, pct=pct, abs_pct=abs(pct), chg_str=f"{pct:+.1f}%",
               direction="up" if pct > 0.05 else ("down" if pct < -0.05 else "flat"))
    return row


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
    draw.text((label_x, y + 45), q["market"] + ("   " + q["stamp"] if q["stamp"] else ""), font=f_mkt, fill=95)

    # Center-left: right-aligned price, then arrow right next to % change
    right_edge = 545
    px_bbox = draw.textbbox((0, 0), q["px_str"], font=f_px)
    px_w = px_bbox[2] - px_bbox[0]
    draw.text((right_edge - px_w, y + 12), q["px_str"], font=f_px, fill=0)

    if len(q["series"]) < 2:
        message = "Only one data point" if q["series"] else "Quote unavailable"
        draw.text((585, y + 27), message, font=f_chg, fill=65)
        draw.line([(48, y + row_h - 2), (WIDTH - 48, y + row_h - 2)], fill=205, width=1)
        return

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


def main():
    # Fetch & sort holdings by biggest mover (absolute % change)
    holdings_quotes = [build_quote(lbl, sym, mkt, ccy) for lbl, sym, mkt, ccy in HOLDINGS]
    holdings_quotes.sort(key=lambda item: item["abs_pct"], reverse=True)

    watch_quotes = [build_quote(*item) for item in WATCHLIST]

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
    stamp = datetime.now(sgt).strftime("Generated %d %b %Y  %H:%M SGT")
    s_bbox = draw.textbbox((0, 0), stamp, font=f_meta)
    draw.text((WIDTH - 48 - (s_bbox[2] - s_bbox[0]), 54), stamp, font=f_meta, fill=80)
    draw.line([(48, 96), (WIDTH - 48, 96)], fill=0, width=4)

    y = draw_section_bar(draw, 110, "HOLDINGS  (9 · BY MOVER)", f_sec)
    row_h = 104
    for q in holdings_quotes:
        draw_row(draw, y, row_h, q, (f_sym, f_ccy, f_mkt, f_px, f_chg))
        y += row_h

    # Watchlist
    y += 10
    y = draw_section_bar(draw, y, "WATCHLIST  (1)", f_sec)
    quotes = holdings_quotes.copy()
    for q in watch_quotes:
        quotes.append(q)
        draw_row(draw, y, row_h, q, (f_sym, f_ccy, f_mkt, f_px, f_chg))
        y += row_h

    # Footer
    mode_lbl = "5M SESSION" if MODE == "intraday_5m" else "90D DAILY"
    foot_y = HEIGHT - 118
    draw.line([(48, foot_y), (WIDTH - 48, foot_y)], fill=0, width=2)
    missing = sum(not q["series"] for q in quotes)
    status = "NO QUOTES AVAILABLE" if missing == len(quotes) else f"{missing} unavailable"
    draw.text((48, foot_y + 18), f"{mode_lbl}   ·   {status}", font=f_sec, fill=0)
    caption = "5m bar times in SGT. Data may be delayed. Change from first 5m close." if MODE == "intraday_5m" else "Daily data. Change from prior close."
    draw.text((48, foot_y + 51), caption, font=f_foot, fill=65)

    img.save("dashboard.png", optimize=True)
    print("Saved dashboard.png")


if __name__ == "__main__":
    main()
