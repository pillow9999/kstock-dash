import math
import exchange_calendars as exchanges
import holidays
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
                     auto_adjust=True, prepost=False, timeout=10)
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
    prior = []
    if intraday:
        # One bar from the latest local session displaces one older bar.
        # Keep chart history separate from the price, range and return.
        dates = close.index.date
        earlier = close[dates < last.date()]
        close = close[dates == last.date()]
        if not earlier.empty:
            previous = earlier[earlier.index.date == earlier.index[-1].date()]
            tail = previous.iloc[len(close):].tolist()
            if all(math.isfinite(v) and v > 0 for v in tail):
                prior = tail
    series = [float(v) for v in close.tolist()]
    if not series or not all(math.isfinite(v) and v > 0 for v in series):
        raise ValueError("invalid prices")
    if intraday and last.tzinfo is not None:
        stamp = last.astimezone(sgt).strftime("%d %b %H:%M SGT")
    else:
        stamp = last.strftime("%d %b %H:%M" if intraday else "%d %b %Y")
    bounds = None
    if intraday and "Low" in df and "High" in df:
        session = df.loc[df.index.date == last.date()]
        lo = float(session["Low"].min().min())
        hi = float(session["High"].max().max())
        if 0 < lo <= min(series) <= max(series) <= hi and math.isfinite(hi):
            bounds = (lo, hi)
    return series, stamp, bounds, last, prior


def build_quote(label, symbol, market, currency):
    row = dict(label=label, symbol=symbol, market=market, currency=currency,
               abs_pct=-1, series=[], stamp="", px_str="N/A")
    try:
        series, stamp, bounds, bar_time, prior = fetch_series(symbol, MODE)
    except Exception as exc:
        print(f"::warning::No data for {symbol} ({type(exc).__name__})")
        return row
    print(f"{symbol} bar={stamp} retrieved={datetime.now(sgt).isoformat(timespec='seconds')}")
    row.update(bounds=bounds, bar_time=bar_time, prior=prior)
    last = series[-1]
    row.update(series=series, stamp=stamp,
               px_str=f"{last:.2f}" if last < 100 else f"{last:.1f}")
    if len(series) < 2:
        return row
    ref = series[0] if MODE == "intraday_5m" else series[-2]
    pct = (last - ref) / ref * 100
    shown = round(pct, 1)
    row.update(ref_val=ref, pct=pct, abs_pct=abs(pct),
               direction="up" if shown > 0 else ("down" if shown < 0 else "flat"))
    return row


def market_open(market, now):
    if market == "SGX":
        local = now.astimezone(sgt)
        day = local.date()
        calendar = holidays.SG(years=day.year)
        if day.weekday() >= 5 or day in calendar:
            return False
        # SGX securities continuous trading, excluding lunch and closing auctions.
        eve = (day.month, day.day) in ((12, 24), (12, 31))
        eve |= calendar.get(day + timedelta(days=1)) == "Chinese New Year"
        return 9 <= local.hour < 12 or (not eve and 13 <= local.hour < 17)
    name = {"US": "XNYS", "LSE": "XLON", "TWSE": "XTAI"}[market]
    calendar = exchanges.get_calendar(name, side="left")
    minute = now.astimezone(timezone.utc).replace(second=0, microsecond=0)
    return calendar.is_open_on_minute(minute)


def draw_range(draw, q, y, font):
    left, right = 248, 418
    if not q["bounds"]:
        draw.text((333, y+42), "Range unavailable", anchor="mm", font=font, fill=80)
        return
    lo, hi = q["bounds"]

    def pos(value):
        return round(left + (right-left) * ((value-lo)/(hi-lo) if hi > lo else .5))

    first, last = pos(q["series"][0]), pos(q["series"][-1])
    draw.rounded_rectangle((left, y+37, right, y+45), 4, fill=190)
    draw.rounded_rectangle((min(first,last), y+37, max(first,last), y+45),
                           min(4, abs(first-last)//2), fill=35)
    draw.polygon([(last-8,y+22), (last+8,y+22), (last,y+34)], fill=0)
    for x, value, anchor in [(left,lo,"la"), (right,hi,"ra")]:
        draw.text((x,y+50), f"{value:.2f}", anchor=anchor, font=font, fill=45)


def draw_chart(draw, q, y):
    prior = q.get("prior", [])
    series = prior + q["series"]
    lo, hi = q["bounds"] or (min(series), max(series))
    lo, hi = min(lo, min(series)), max(hi, max(series))

    def height(value):
        return y+81-round(64*((value-lo)/(hi-lo) if hi > lo else .5))

    points = [(588+round(421*i/(len(series)-1)), height(v)) for i,v in enumerate(series)]
    previous, current = points[:len(prior)], points[len(prior):]
    # Separate paths avoid implying that the overnight gap was traded.
    for path, shade in [(previous, 248), (current, 242)]:
        if len(path) > 1:
            draw.polygon([(path[0][0], y+87), *path, (path[-1][0], y+87)], fill=shade)
    ref = height(q["series"][0] if prior else q["ref_val"])
    for x in range(588, 1009, 12):
        draw.line((x,ref,x+5,ref), fill=165, width=2)
    if previous:
        cut = (previous[-1][0] + current[0][0]) // 2
        for z in range(y+10, y+85, 7):
            draw.line((cut,z,cut,z+3), fill=95, width=1)
    for path, colour, width in [(previous, 109, 2), (current, 0, 3)]:
        if len(path) > 1:
            draw.line(path, fill=colour, width=width, joint="curve")
        elif path:
            draw.point(path[0], fill=colour)
    x, z = current[-1]
    draw.ellipse((x-5,z-5,x+5,z+5), fill=0)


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

    if len(q["series"]) == 1 and q.get("prior"):
        draw_range(draw, q, y, f_mkt)
        draw_chart(draw, q, y)
        draw.line([(48, y+row_h-2), (WIDTH-48, y+row_h-2)], fill=205, width=1)
        return
    if len(q["series"]) < 2:
        message = "Only one data point" if q["series"] else "Quote unavailable"
        draw.text((585, y + 27), message, font=f_chg, fill=65)
        draw.line([(48, y + row_h - 2), (WIDTH - 48, y + row_h - 2)], fill=205, width=1)
        return

    draw_range(draw, q, y, f_mkt)
    pct = round(q["pct"], 1)
    change = f"{abs(pct):.1f}%"
    draw.text((right_edge,y+45), change, fill=95, font=f_mkt, anchor="ra")
    if pct:
        left, top, _, bottom = draw.textbbox((right_edge,y+45), change, font=f_mkt, anchor="ra")
        x = left-11
        cy = (top+bottom-1)//2 + (-1 if pct > 0 else 1)
        h = 4 if pct > 0 else -4
        draw.polygon([(x-5,cy+h), (x,cy-h), (x+5,cy+h)], fill=95)
    draw_chart(draw, q, y)

    # Hairline divider
    draw.line([(48, y + row_h - 2), (WIDTH - 48, y + row_h - 2)], fill=205, width=1)


def main():
    quotes = [build_quote(*item) for item in HOLDINGS + WATCHLIST]
    now = datetime.now(sgt)
    states = {}
    for market in {q["market"] for q in quotes}:
        try:
            states[market] = market_open(market, now)
        except Exception as exc:
            print(f"::warning::Calendar unavailable for {market} ({type(exc).__name__})")
            states[market] = None

    # Completed sessions should never retain a fragment of a longer prior day.
    for q in quotes:
        if q.get("prior") and states[q["market"]] is False:
            local = now.astimezone(sgt)
            lunch = q["market"] == "SGX" and local.hour == 12 and market_open(
                "SGX", local.replace(hour=13, minute=0))
            if not lunch:
                q["prior"] = []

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
    stamp = now.strftime("Generated %d %b %Y  %H:%M SGT")
    s_bbox = draw.textbbox((0, 0), stamp, font=f_meta)
    draw.text((WIDTH - 48 - (s_bbox[2] - s_bbox[0]), 54), stamp, font=f_meta, fill=80)
    draw.line([(48, 96), (WIDTH - 48, 96)], fill=0, width=4)

    y = 110
    f_range = load_font(17, bold=True)
    for state, title in [(True, "MARKET OPEN"), (False, "MARKET CLOSED"), (None, "UNKNOWN")]:
        group = [q for q in quotes if states[q["market"]] == state]
        if not group:
            continue
        group.sort(key=lambda q: q.get("pct", -math.inf), reverse=True)
        heading = f"{title}  ({len(group)})"
        heading_font = f_sec
        while heading_font.size > 14 and draw.textlength(heading, font=heading_font) > 190:
            heading_font = load_font(heading_font.size - 1, bold=True)
        y = draw_section_bar(draw, y, heading, heading_font)
        draw.text((333,y-23), "LOW – HIGH", anchor="mm", font=f_range, fill=35)
        counts = [sum(q.get("direction") == d for q in group) for d in ("up","down","flat")]
        summary = "     ".join(f"{n} {name}" for n,name in zip(counts, ("UP","DOWN","FLAT")) if n)
        draw.text((1010,y-23), summary, font=f_chg, anchor="rm", fill=35)
        for q in group:
            draw_row(draw, y, 104, q, (f_sym,f_ccy,f_mkt,f_px,f_chg))
            y += 104
        y += 10

    # Footer
    mode_lbl = "5M SESSION" if MODE == "intraday_5m" else "90D DAILY"
    foot_y = HEIGHT - 118
    draw.line([(48, foot_y), (WIDTH - 48, foot_y)], fill=0, width=2)
    missing = sum(not q["series"] for q in quotes)
    status = "NO QUOTES AVAILABLE" if missing == len(quotes) else f"{missing} unavailable"
    draw.text((48, foot_y + 18), f"{mode_lbl}   ·   {status}", font=f_sec, fill=0)
    available = [q for q in quotes if q["stamp"]]
    if available and MODE == "intraday_5m":
        latest = max(available, key=lambda q: q["bar_time"])
        draw.text((1024,1348), f"Latest {latest['market']} bar   {latest['stamp']}",
                  font=f_chg, fill=40, anchor="ra")
    caption = "Changes from the first 5 min close in each session. Data may be delayed." if MODE == "intraday_5m" else "Daily data. Change from prior close."
    draw.text((48, foot_y + 51), caption, font=f_foot, fill=65)

    img.save("dashboard.png", optimize=True)
    print("Saved dashboard.png")


if __name__ == "__main__":
    main()
