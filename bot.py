import asyncio, os, time, smtplib, requests
import pandas as pd
import pandas_ta as ta
import mplfinance as mpf
from datetime import datetime, timezone, timedelta
from email.message import EmailMessage
from pocketoptionapi_async import AsyncPocketOptionClient

SESSION = '42["auth",{"session":"53dab5dcf84255bd06c425f7a38ecbc0","isDemo":0,"uid":124468137,"platform":2}]'
TELEGRAM_TOKEN = "9260031526:AAEVuG8cM595Xcm56-nRP_5oi9ahddpMVts"
CHAT_ID = "620712460"

EMAIL_SENDER = "aa0032bdula@gmail.com"
EMAIL_PASSWORD = "Gtkp xwbk ptsy rwqg"
EMAIL_RECEIVER = "aa0032bdula@gmail.com"

TG_BASE = "".join(["https://", "api.", "telegram.", "org/bot", TELEGRAM_TOKEN])
SMTP_HOST = "".join(["smtp.", "gmail.", "com"])

TIMEFRAMES = {
    "نصف دقيقة (S30)": 30,
    "دقيقة واحدة (M1)": 60
}

OTC_ASSETS = [
    "EURUSD_otc", "GBPUSD_otc", "USDJPY_otc", "USDCHF_otc", "USDCAD_otc",
    "AUDUSD_otc", "NZDUSD_otc", "EURGBP_otc", "EURJPY_otc", "EURCHF_otc",
    "EURAUD_otc", "EURCAD_otc", "EURNZD_otc", "GBPJPY_otc", "GBPCHF_otc",
    "GBPAUD_otc", "GBPCAD_otc", "GBPNZD_otc", "AUDJPY_otc", "AUDCAD_otc",
    "AUDCHF_otc", "AUDNZD_otc", "CADJPY_otc", "CADCHF_otc", "CHFJPY_otc",
    "NZDJPY_otc", "NZDCAD_otc", "NZDCHF_otc", "USDBDT_otc", "USDDZD_otc",
    "USDMYR_otc", "USDPHP_otc", "YERUSD_otc", "USDINR_otc", "USDIDR_otc",
    "USDPKR_otc", "USDBRL_otc", "USDMXN_otc", "USDTRY_otc", "USDZAR_otc",
    "USDSGD_otc", "USDHKD_otc", "USDCNH_otc", "USDARS_otc", "USDCOP_otc",
    "AAPL_otc", "MSFT_otc", "AMZN_otc", "GOOGL_otc", "META_otc", "TSLA_otc",
    "NVDA_otc", "NFLX_otc", "AMD_otc", "INTC_otc", "BA_otc", "DIS_otc",
    "NKE_otc", "MCD_otc", "KO_otc", "PEP_otc", "V_otc", "MA_otc", "JPM_otc",
    "XOM_otc", "CVX_otc", "WMT_otc", "PG_otc", "JNJ_otc", "PFE_otc",
    "BABA_otc", "PYPL_otc", "COIN_otc", "UBER_otc", "CRM_otc", "ORCL_otc"
]

ADX_LENGTH = 7
ADX_LEVEL = 40
ALERTED = set()
SAUDI_TZ = timezone(timedelta(hours=3))

async def fetch_candles_df(bot, symbol, timeframe_sec):
    try:
        candles = await asyncio.wait_for(
            bot.get_candles(symbol, timeframe_sec, 60),
            timeout=6
        )
    except TypeError:
        candles = await asyncio.wait_for(
            bot.get_candles(symbol, timeframe_sec),
            timeout=6
        )
    if not candles or len(candles) < 20:
        return None
    rows = []
    for c in candles:
        if isinstance(c, dict):
            rows.append({
                "timestamp": c.get("timestamp") or c.get("time"),
                "open": float(c["open"]),
                "high": float(c["high"]),
                "low": float(c["low"]),
                "close": float(c["close"]),
            })
        else:
            rows.append({
                "timestamp": getattr(c, "timestamp", None) or getattr(c, "time", None),
                "open": float(c.open),
                "high": float(c.high),
                "low": float(c.low),
                "close": float(c.close),
            })
    df = pd.DataFrame(rows)
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="s", errors="coerce")
    df.set_index("timestamp", inplace=True)
    df.sort_index(inplace=True)
    return df

def generate_chart_image(df, adx_df, symbol, payout_str, tf_name, side_label):
    plot_df = df.tail(45).copy()
    plot_adx = adx_df.tail(45).copy()

    mc = mpf.make_marketcolors(up='#00c853', down='#ff1744', edge='inherit', wick='inherit')
    style = mpf.make_mpf_style(
        base_mpf_style='nightclouds',
        marketcolors=mc,
        gridstyle=':',
        facecolor='#131722',
        figcolor='#131722'
    )

    adx_plots = [
        mpf.make_addplot(plot_adx[f"ADX_{ADX_LENGTH}"], panel=1, color='#ffffff', width=1.8, ylabel='ADX (7)'),
        mpf.make_addplot([ADX_LEVEL] * len(plot_df), panel=1, color='#ff5252', linestyle='--', width=1.2)
    ]

    img_path = f"/tmp/{symbol}_{int(time.time())}.png"
    mpf.plot(
        plot_df,
        type='candle',
        style=style,
        addplot=adx_plots,
        panel_ratios=(3, 1),
        title=f"\n{symbol} {payout_str} | {tf_name} | {side_label}",
        figsize=(10, 6),
        savefig=dict(fname=img_path, dpi=130, bbox_inches='tight')
    )
    return img_path
def notify(subject, text, image_path=None, send_email=True):
    try:
        if image_path and os.path.exists(image_path):
            with open(image_path, "rb") as photo:
                requests.post(
                    TG_BASE + "/sendPhoto",
                    data={"chat_id": CHAT_ID, "caption": text},
                    files={"photo": photo},
                    timeout=15
                )
        else:
            requests.post(
                TG_BASE + "/sendMessage",
                data={"chat_id": CHAT_ID, "text": text},
                timeout=10
            )
    except Exception as e:
        print("Telegram error:", e)

    if send_email:
        try:
            msg = EmailMessage()
            msg.set_content(text)
            msg["Subject"] = subject
            msg["From"] = EMAIL_SENDER
            msg["To"] = EMAIL_RECEIVER

            if image_path and os.path.exists(image_path):
                with open(image_path, "rb") as img:
                    msg.add_attachment(img.read(), maintype="image", subtype="png", filename="chart.png")

            with smtplib.SMTP_SSL(SMTP_HOST, 465, timeout=15) as s:
                s.login(EMAIL_SENDER, EMAIL_PASSWORD)
                s.send_message(msg)
        except Exception as e:
            print("Email error:", e)

    if image_path and os.path.exists(image_path):
        os.remove(image_path)

async def check_telegram_commands(bot, last_update_id):
    try:
        r = requests.get(TG_BASE + "/getUpdates", params={"offset": last_update_id + 1, "timeout": 1}, timeout=5).json()
        for item in r.get("result", []):
            last_update_id = item["update_id"]
            msg = item.get("message", {})
            if str(msg.get("chat", {}).get("id")) != str(CHAT_ID):
                continue
            text = msg.get("text", "").strip()
            if not text or text.startswith("/start"):
                continue

            symbol = text.replace("/", "").strip()
            if not symbol.lower().endswith("_otc"):
                symbol = symbol.upper() + "_otc"

            requests.post(TG_BASE + "/sendMessage", data={"chat_id": CHAT_ID, "text": f"⏳ جاري سحب الشارت المباشر لـ {symbol} على فريم الساعة..."}, timeout=5)
            df = await fetch_candles_df(bot, symbol, 3600)
            if df is not None and len(df) >= 20:
                adx = ta.adx(df["high"], df["low"], df["close"], length=ADX_LENGTH)
                val = float(adx[f"ADX_{ADX_LENGTH}"].iloc[-1])
                saudi_time = datetime.now(SAUDI_TZ).strftime("%I:%M:%S %p")
                img_file = generate_chart_image(df, adx, symbol, "(LIVE)", "1 ساعة (H1)", f"ADX: {val:.2f}")
                caption = (
                    f"📸 لقطة مباشرة من المنصة!\n"
                    f"الأصل: {symbol}\n"
                    f"الفريم: 1 ساعة (H1)\n"
                    f"قيمة ADX(7) الحالية: {val:.2f}\n"
                    f"السعر الحالي: {df['close'].iloc[-1]}\n"
                    f"الوقت: {saudi_time} (توقيت السعودية)"
                )
                notify("", caption, img_file, send_email=False)
            else:
                requests.post(TG_BASE + "/sendMessage", data={"chat_id": CHAT_ID, "text": f"⚠️ لم يرجع الخادم شموعاً لـ {symbol}"}, timeout=5)
    except Exception:
        pass
    return last_update_id

async def run():
    print("🔄 جاري الاتصال بمنصة Pocket Option...")
    bot = AsyncPocketOptionClient(SESSION, is_demo=False, enable_logging=False)
    await asyncio.wait_for(bot.connect(), timeout=20)
    await asyncio.sleep(3)
    print("✅ تم الاتصال بالمنصة بنجاح!")

    start_time = datetime.now(SAUDI_TZ).strftime("%I:%M %p")
    notify(
        "🟢 بدأت المراقبة الشاملة - Pocket Option",
        f"🟢 بدأت المراقبة على جميع أزواج وشركات OTC ({len(OTC_ASSETS)} أصل)!\nالفريمات: S30 و M1\n💡 أرسل رمز أي سهم (مثل V_otc) للحصول على شارت الساعة المباشر.\nالوقت: {start_time} (توقيت السعودية)"
    )

    end_time = time.time() + (55 * 60)
    first_scan_done = False
    last_update_id = 0

    while time.time() < end_time:
        success_count = 0
        last_error = "الخادم أعاد قائمة شموع فارغة"
        highest_adx = (0, "", "")

        try:
            last_update_id = await check_telegram_commands(bot, last_update_id)

            for symbol in OTC_ASSETS:
                for tf_name, tf_sec in TIMEFRAMES.items():
                    try:
                        df = await fetch_candles_df(bot, symbol, tf_sec)
                        if df is None or len(df) < 20:
                            continue

                        success_count += 1
                        adx = ta.adx(df["high"], df["low"], df["close"], length=ADX_LENGTH)
                        val = float(adx[f"ADX_{ADX_LENGTH}"].iloc[-1])
                        prev1 = float(adx[f"ADX_{ADX_LENGTH}"].iloc[-2])
                        prev2 = float(adx[f"ADX_{ADX_LENGTH}"].iloc[-3])
                        plus_di = float(adx[f"DMP_{ADX_LENGTH}"].iloc[-1])
                        minus_di = float(adx[f"DMN_{ADX_LENGTH}"].iloc[-1])

                        if val > highest_adx[0]:
                            highest_adx = (val, symbol, tf_name)

                        key = (symbol, tf_sec, str(df.index[-1]))
                        if val >= ADX_LEVEL and (prev1 < ADX_LEVEL or prev2 < ADX_LEVEL) and key not in ALERTED:
                            ALERTED.add(key)
                            is_buy = plus_di > minus_di
                            side_ar = "صعود قوي (BUY) 🟢" if is_buy else "هبوط قوي (SELL) 🔴"
                            side_en = "STRONG BUY" if is_buy else "STRONG SELL"
                            saudi_time = datetime.now(SAUDI_TZ).strftime("%I:%M:%S %p")

                            img_file = generate_chart_image(df, adx, symbol, "(OTC)", tf_name, side_en)
                            msg_text = (
                                f"🚨 انطلاقة سريعة ADX فوق {ADX_LEVEL}!\n"
                                f"الأصل: {symbol}\n"
                                f"الفريم: {tf_name}\n"
                                f"الاتجاه: {side_ar}\n"
                                f"قيمة ADX: {val:.2f}\n"
                                f"السعر الحالي: {df['close'].iloc[-1]}\n"
                                f"الوقت: {saudi_time} (توقيت السعودية)"
                            )
                            notify(f"🚨 إشارة سريعة {symbol} - {tf_name}", msg_text, img_file)
                    except Exception as e:
                        last_error = str(e)
                    await asyncio.sleep(0.05)

            if not first_scan_done:
                first_scan_done = True
                diag_msg = (
                    f"📊 تقرير الفحص الأول (30ث و 1د):\n"
                    f"عدد الشارتات المقروءة: {success_count}\n"
                    f"أعلى ADX حالياً: {highest_adx[0]:.2f} على {highest_adx[1]} ({highest_adx[2]})\n"
                )
                if success_count == 0:
                    diag_msg += f"⚠️ السبب: {last_error}"
                print(diag_msg)
                notify("📊 تقرير الفحص الأول - Pocket Option", diag_msg)

            await asyncio.sleep(0.5)
        except Exception as e:
            print("Reconnecting:", e)
            await asyncio.sleep(3)
            await bot.connect()

if __name__ == "__main__":
    asyncio.run(run())
