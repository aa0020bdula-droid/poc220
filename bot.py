import asyncio, os, time, smtplib, requests
import pandas as pd
import pandas_ta as ta
import mplfinance as mpf
from datetime import datetime, timezone, timedelta
from email.message import EmailMessage
from pocketoptionapi_async import AsyncPocketOptionClient

# ==========================================
# 1. إعداداتك الخاصة
# ==========================================
SESSION = '42["auth",{"session":"53dab5dcf84255bd06c425f7a38ecbc0","isDemo":0,"uid":124468137,"platform":2}]'
TELEGRAM_TOKEN = "9035337665:AAHujVBp2amENZ48Rmk0uTEoGu_wd3fM9zQ"
CHAT_ID = "620712460"

EMAIL_SENDER = "aa0032bdula@gmail.com"
EMAIL_PASSWORD = "Gtkp xwbk ptsy rwqg"
EMAIL_RECEIVER = "aa0032bdula@gmail.com"

TG_BASE = "https://" + "api." + "telegram.org" + "/bot" + TELEGRAM_TOKEN
SMTP_HOST = "smtp." + "gmail.com"

# ==========================================
# 2. قائمة أبرز أزواج العملات والشركات OTC
# ==========================================
OTC_ASSETS = [
    "EURUSD_otc", "GBPUSD_otc", "USDJPY_otc", "USDCHF_otc", "USDCAD_otc",
    "AUDUSD_otc", "NZDUSD_otc", "EURGBP_otc", "EURJPY_otc", "EURAUD_otc",
    "EURCAD_otc", "GBPJPY_otc", "GBPAUD_otc", "GBPCAD_otc", "AUDJPY_otc",
    "AUDCAD_otc", "CADJPY_otc", "CHFJPY_otc", "NZDJPY_otc", "USDBDT_otc",
    "USDDZD_otc", "USDMYR_otc", "USDPHP_otc", "USDINR_otc", "USDIDR_otc",
    "USDPKR_otc", "USDBRL_otc", "USDMXN_otc", "USDTRY_otc", "USDZAR_otc",
    "AAPL_otc", "TSLA_otc", "NVDA_otc", "AMZN_otc", "META_otc", "MSFT_otc",
    "GOOGL_otc", "NFLX_otc", "AMD_otc", "BABA_otc"
]

TIMEFRAMES = {"3 دقائق (M3)": 180, "5 دقائق (M5)": 300, "10 دقائق (M10)": 600}
ALLOWED_PAYOUTS = {91, 92}
ADX_LENGTH = 7
ADX_LEVEL = 40
ALERTED = set()
SAUDI_TZ = timezone(timedelta(hours=3))

def generate_chart_image(df, adx_df, symbol, payout_str, tf_name, side_label):
    plot_df = df.tail(45).copy()
    plot_adx = adx_df.tail(45).copy()

    if not isinstance(plot_df.index, pd.DatetimeIndex):
        plot_df.index = pd.to_datetime(plot_df.index, unit="s", errors="coerce")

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

def notify(subject, text, image_path=None):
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

async def get_active_payouts(bot):
    payouts = {}
    for attr in ["assets", "_assets", "payouts", "available_assets"]:
        data = getattr(bot, attr, None)
        if not data and hasattr(bot, "websocket"):
            data = getattr(bot.websocket, attr, None)
        if isinstance(data, dict):
            for sym, info in data.items():
                p = getattr(info, "payout", None) if not isinstance(info, dict) else info.get("payout")
                if p is not None:
                    payouts[sym] = int(p)
    return payouts

async def run():
    print("🔄 جاري الاتصال بمنصة Pocket Option...")
    bot = AsyncPocketOptionClient(SESSION, is_demo=False, enable_logging=False)
    await asyncio.wait_for(bot.connect(), timeout=20)
    print("✅ تم الاتصال بالمنصة بنجاح!")

    start_time = datetime.now(SAUDI_TZ).strftime("%I:%M %p")
    notify(
        "🟢 بدأت المراقبة الآن - Pocket Option",
        f"🟢 بدأت المراقبة الآن!\nالوقت: {start_time} (توقيت السعودية)\nجاري فحص السوق..."
    )

    end_time = time.time() + (55 * 60)
    first_scan_done = False

    while time.time() < end_time:
        success_count = 0
        last_error = ""
        highest_adx = (0, "", "")

        try:
            payout_map = await get_active_payouts(bot)
            for symbol in OTC_ASSETS:
                if payout_map and symbol in payout_map:
                    if payout_map[symbol] not in ALLOWED_PAYOUTS:
                        continue
                    payout_str = f"(+{payout_map[symbol]}%)"
                else:
                    payout_str = "(OTC)"

                for tf_name, tf_sec in TIMEFRAMES.items():
                    try:
                        df = await asyncio.wait_for(
                            bot.get_candles_dataframe(asset=symbol, timeframe=tf_sec),
                            timeout=6
                        )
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
                            saudi_time = datetime.now(SAUDI_TZ).strftime("%I:%M %p")

                            img_file = generate_chart_image(df, adx, symbol, payout_str, tf_name, side_en)
                            msg_text = (
                                f"🚨 انطلاقة ADX فوق {ADX_LEVEL}!\n"
                                f"الأصل: {symbol} {payout_str}\n"
                                f"الفريم: {tf_name}\n"
                                f"الاتجاه: {side_ar}\n"
                                f"قيمة ADX: {val:.2f}\n"
                                f"السعر الحالي: {df['close'].iloc[-1]}\n"
                                f"الوقت: {saudi_time} (توقيت السعودية)"
                            )
                            print(f"🚨 تم إرسال تنبيه: {symbol} - {tf_name} - ADX={val:.2f}")
                            notify(f"🚨 إشارة {symbol} {payout_str} - {tf_name}", msg_text, img_file)
                    except Exception as e:
                        last_error = str(e)
                    await asyncio.sleep(0.1)

            if not first_scan_done:
                first_scan_done = True
                diag_msg = (
                    f"📊 تقرير الفحص الأول:\n"
                    f"عدد الشارتات المقروءة بنجاح: {success_count}\n"
                    f"أعلى قيمة ADX حالياً: {highest_adx[0]:.2f} على {highest_adx[1]} ({highest_adx[2]})\n"
                )
                if success_count == 0:
                    diag_msg += f"⚠️ لم يتم جلب أي شموع! السبب: {last_error}"
                print(diag_msg)
                requests.post(TG_BASE + "/sendMessage", data={"chat_id": CHAT_ID, "text": diag_msg}, timeout=10)

            print(f"⏱️ جولة مكتملة | شارتات مقروءة: {success_count} | أعلى ADX: {highest_adx[0]:.2f} ({highest_adx[1]})")
            await asyncio.sleep(2)
        except Exception as e:
            print("Reconnecting:", e)
            await asyncio.sleep(5)
            await bot.connect()

if __name__ == "__main__":
    asyncio.run(run())
