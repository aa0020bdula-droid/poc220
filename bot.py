import os
import asyncio
import smtplib
from email.mime.text import MIMEText
import requests
import pandas as pd
from pocketoptionapi_async import AsyncPocketOptionClient

# قراءة الإعدادات السرية من GitHub Secrets
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")
EMAIL_SENDER = os.getenv("EMAIL_SENDER")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD")
EMAIL_RECEIVER = os.getenv("EMAIL_RECEIVER")
PO_SESSION = os.getenv("PO_SESSION")

# الفريمات المطلوبة بالثواني (3 دقائق، 5 دقائق، 10 دقائق)
TIMEFRAMES = {
    "3 دقائق": 180,
    "5 دقائق": 300,
    "10 دقائق": 600
}

def send_telegram(message):
    if not TELEGRAM_TOKEN or not CHAT_ID:
        print("تنبيه: بيانات تيليجرام غير مضافة في Secrets")
        return
    url = f"https://telegram.org{TELEGRAM_TOKEN.strip()}/sendMessage"
    try:
        res = requests.post(
            url,
            data={"chat_id": str(CHAT_ID).strip(), "text": message, "parse_mode": "Markdown"},
            timeout=10
        )
        if res.status_code == 200:
            print("✅ تم إرسال رسالة تيليجرام بنجاح!")
        else:
            print(f"❌ رد تيليجرام: {res.text}")
    except Exception as e:
        print(f"❌ خطأ تيليجرام: {e}")

def send_email(subject, body):
    if not EMAIL_SENDER or not EMAIL_PASSWORD or not EMAIL_RECEIVER:
        print("تنبيه: بيانات الإيميل غير مكتملة في Secrets")
        return
    msg = MIMEText(body, 'plain', 'utf-8')
    msg['Subject'] = subject
    msg['From'] = EMAIL_SENDER.strip()
    msg['To'] = EMAIL_RECEIVER.strip()
    try:
        # إزالة أي مسافات محتملة من كلمة مرور التطبيقات
        clean_pass = EMAIL_PASSWORD.replace(" ", "").strip()
        with smtplib.SMTP_SSL("https://gmail.com", 465, timeout=15) as server:
            server.login(EMAIL_SENDER.strip(), clean_pass)
            server.sendmail(EMAIL_SENDER.strip(), EMAIL_RECEIVER.strip(), msg.as_string())
            print("✅ تم إرسال الإيميل بنجاح!")
    except Exception as e:
        print(f"❌ خطأ إيميل: {e}")

def calculate_adx(candles, period=7):
    df = pd.DataFrame(candles)
    high = df['high'].astype(float)
    low = df['low'].astype(float)
    close = df['close'].astype(float)
    
    plus_dm = high.diff()
    minus_dm = low.diff()
    plus_dm[plus_dm < 0] = 0
    minus_dm[minus_dm > 0] = 0
    minus_dm = abs(minus_dm)
    
    tr1 = pd.DataFrame(high - low)
    tr2 = pd.DataFrame(abs(high - close.shift(1)))
    tr3 = pd.DataFrame(abs(low - close.shift(1)))
    tr = pd.concat([tr1, tr2, tr3], axis=1, join='inner').max(axis=1)
    
    atr = tr.ewm(alpha=1/period, adjust=False).mean()
    plus_di = 100 * (plus_dm.ewm(alpha=1/period, adjust=False).mean() / atr)
    minus_di = 100 * (minus_dm.ewm(alpha=1/period, adjust=False).mean() / atr)
    
    dx = (abs(plus_di - minus_di) / (plus_di + minus_di)) * 100
    adx = dx.ewm(alpha=1/period, adjust=False).mean()
    
    direction = "صعود (شراء) 🟢" if plus_di.iloc[-1] > minus_di.iloc[-1] else "هبوط (بيع) 🔴"
    return adx.iloc[-2], adx.iloc[-1], direction

async def run_scanner():
    # 1. إرسال إشعار بدء المراقبة فور التشغيل
    start_msg = (
        "✅ **بدأ البوت في مراقبة السوق الآن**\n"
        "📊 **المؤشر:** ADX 7 (اختراق مستوى 40)\n"
        "⏱ **الفريمات:** 3، 5، 10 دقائق\n"
        "🔍 **الأصول:** جميع أزواج وشركات OTC"
    )
    print("جاري إرسال إشعار بدء المراقبة...")
    send_telegram(start_msg)
    send_email("Pocket Option Bot - بدأ المراقبة", start_msg.replace("*", ""))

    if not PO_SESSION:
        print("❌ خطأ: كود الجلسة PO_SESSION غير موجود في Secrets")
        return

    try:
        client = AsyncPocketOptionClient(ssid=PO_SESSION.strip(), is_demo=True)
        await client.connect()
        await asyncio.sleep(3)

        # قائمة أزواج العملات والشركات OTC
        assets_otc = [
            "EURUSD_otc", "GBPUSD_otc", "USDJPY_otc", "AUDCAD_otc", "EURRUB_otc",
            "USDCHF_otc", "USDCAD_otc", "NZDUSD_otc", "EURJPY_otc", "GBPJPY_otc",
            "AUDUSD_otc", "EURGBP_otc", "AUDJPY_otc", "CADJPY_otc", "CHFJPY_otc",
            "AAPL_otc", "MSFT_otc", "TSLA_otc", "AMZN_otc", "META_otc", "NFLX_otc",
            "NVDA_otc", "GOOGL_otc", "INTC_otc", "AMD_otc", "BA_otc", "DIS_otc", "JNJ_otc"
        ]

        print(f"جاري فحص {len(assets_otc)} أصل OTC على الفريمات الثلاثة...")

        for asset in assets_otc:
            for tf_name, tf_sec in TIMEFRAMES.items():
                try:
                    candles = await client.get_candles(asset, timeframe=tf_sec, count=40)
                    if candles is not None and len(candles) >= 15:
                        prev_adx, curr_adx, direction = calculate_adx(candles, period=7)
                        
                        # شرط الاختراق الفوري لمستوى 40 صعوداً
                        if prev_adx <= 40 and curr_adx > 40:
                            alert_msg = (
                                f"🚨 **تنبيه اختراق ADX 7** 🚨\n\n"
                                f"💱 **الزوج / الشركة:** `{asset}`\n"
                                f"🧭 **الاتجاه:** {direction}\n"
                                f"📈 **الاختراق:** `{curr_adx:.2f}` (اخترق مستوى 40)\n"
                                f"⏱ **الفريم:** {tf_name}"
                            )
                            print(f"🚨 تم رصد اختراق: {asset} ({tf_name})")
                            send_telegram(alert_msg)
                            send_email(
                                f"اختراق ADX 40: {asset} ({tf_name})",
                                alert_msg.replace("*", "").replace("`", "")
                            )
                except Exception:
                    continue
                await asyncio.sleep(0.2)

        await client.disconnect()
        print("✅ اكتملت جولة الفحص بنجاح!")

    except Exception as e:
        err_msg = f"⚠️ تنبيه من البوت: {e}"
        print(err_msg)
        send_telegram(err_msg)

if __name__ == "__main__":
    asyncio.run(run_scanner())
