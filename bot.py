import os
import json
import time
import asyncio
import smtplib
from email.mime.text import MIMEText
import requests
import pandas as pd
import numpy as np
import websockets

# الإعدادات (تُجلب من Secrets أو تستخدم القيم الافتراضية المدمجة)
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN") or "8835837920:AAG6ZdjZsu5PQK5TXlogXr-mZEW5n6wFySE"
CHAT_ID = os.getenv("CHAT_ID") or "620712460"
EMAIL_SENDER = os.getenv("EMAIL_SENDER")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD")
EMAIL_RECEIVER = os.getenv("EMAIL_RECEIVER")

# كود الجلسة المحدث من صورتك (ويُفضل تحديثه من Secrets مستقبلاً)
PO_SESSION = os.getenv("PO_SESSION") or '42["auth",{"sessionToken":"6688ca4b89efbaa8ea7ceaff184e742b","uid":147490366,"lang":"en","currentUrl":"cabinet","isChart":1}]'

# الفريمات المطلوبة بالثواني (3 دقائق، 5 دقائق، 10 دقائق)
TIMEFRAMES = {
    "3 دقائق": 180,
    "5 دقائق": 300,
    "10 دقائق": 600
}

HEADERS = {
    "Origin": "https://pocketoption.com",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

WS_URL = "wss://api-eu.po.market/socket.io/?EIO=4&transport=websocket"

def send_telegram(message):
    if not TELEGRAM_TOKEN or not CHAT_ID:
        return
    url = f"https://telegram.org{TELEGRAM_TOKEN}/sendMessage"
    try:
        requests.post(url, data={"chat_id": CHAT_ID, "text": message, "parse_mode": "Markdown"}, timeout=10)
    except Exception as e:
        print(f"خطأ تيليجرام: {e}")

def send_email(subject, body):
    if not EMAIL_SENDER or not EMAIL_PASSWORD or not EMAIL_RECEIVER:
        return
    msg = MIMEText(body, 'plain', 'utf-8')
    msg['Subject'] = subject
    msg['From'] = EMAIL_SENDER
    msg['To'] = EMAIL_RECEIVER
    try:
        with smtplib.SMTP_SSL('https://gmail.com', 465, timeout=15) as server:
            server.login(EMAIL_SENDER, EMAIL_PASSWORD)
            server.sendmail(EMAIL_SENDER, EMAIL_RECEIVER, msg.as_string())
    except Exception as e:
        print(f"خطأ إيميل: {e}")

def calculate_adx(candles, period=7):
    df = pd.DataFrame(candles)
    if len(df.columns) >= 5:
        df = df.iloc[:, :5]
        df.columns = ['time', 'open', 'close', 'high', 'low']
    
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
    # 1. إرسال رسالة تأكيد بدء المراقبة فور التشغيل
    start_msg = (
        "✅ **بدأ البوت في مراقبة السوق الآن**\n"
        "📊 **المؤشر:** ADX 7 (اختراق مستوى 40)\n"
        "⏱ **الفريمات:** 3، 5، 10 دقائق\n"
        "🔍 **الأصول:** جميع أزواج وشركات OTC"
    )
    print("جاري إرسال إشعار بدء المراقبة...")
    send_telegram(start_msg)
    send_email("Pocket Option Bot - بدأ المراقبة", start_msg.replace("*", ""))

    try:
        async with websockets.connect(WS_URL, extra_headers=HEADERS) as ws:
            # مصافحة الاتصال
            await ws.recv()
            await ws.send("40")
            await ws.recv()
            
            # إرسال كود الجلسة الكامل
            auth_payload = PO_SESSION if PO_SESSION.startswith('42["auth"') else f'42["auth",{{"sessionToken":"{PO_SESSION}","uid":147490366,"lang":"en","currentUrl":"cabinet","isChart":1}}]'
            await ws.send(auth_payload)
            
            # انتظار تأكيد الدخول وجلب قائمة أزواج وشركات OTC المفتوحة
            assets_otc = []
            start_wait = time.time()
            while time.time() - start_wait < 8:
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=2)
                    if "auth/success" in msg:
                        print("تم تسجيل الدخول في Pocket Option بنجاح!")
                    if "updateAssets" in msg:
                        data = json.loads(msg[2:])[1]
                        assets_otc = [item[1] for item in data if "_otc" in str(item[1]).lower() and item[14] == 1]
                        break
                except asyncio.TimeoutError:
                    continue

            if not assets_otc:
                # قائمة احتياطية لأهم أزواج وشركات OTC
                assets_otc = [
                    "EURUSD_otc", "GBPUSD_otc", "USDJPY_otc", "AUDCAD_otc", "EURRUB_otc",
                    "USDCHF_otc", "USDCAD_otc", "NZDUSD_otc", "EURJPY_otc", "GBPJPY_otc",
                    "AAPL_otc", "MSFT_otc", "TSLA_otc", "AMZN_otc", "META_otc", "NFLX_otc", "NVDA_otc"
                ]

            print(f"تم العثور على {len(assets_otc)} أصل OTC نشط. جاري فحص الشموع...")

            # فحص كل أصل على الفريمات الثلاثة
            for asset in assets_otc:
                for tf_name, tf_sec in TIMEFRAMES.items():
                    req_id = int(time.time() * 1000)
                    history_req = f'42["loadHistoryPeriod",{{"asset":"{asset}","index":{req_id},"time":{int(time.time())},"offset":{tf_sec * 40},"period":{tf_sec}}}]'
                    await ws.send(history_req)
                    
                    wait_candle = time.time()
                    while time.time() - wait_candle < 3:
                        try:
                            resp = await asyncio.wait_for(ws.recv(), timeout=1)
                            if "loadHistoryPeriod" in resp or '"candles"' in resp:
                                parsed = json.loads(resp[2:])[1]
                                candles = parsed.get("candles", [])
                                if len(candles) >= 15:
                                    prev_adx, curr_adx, direction = calculate_adx(candles, period=7)
                                    
                                    # التحقق من اختراق مستوى 40 صعوداً
                                    if prev_adx <= 40 and curr_adx > 40:
                                        alert_msg = (
                                            f"🚨 **تنبيه اختراق ADX 7** 🚨\n\n"
                                            f"💱 **الزوج / الشركة:** `{asset}`\n"
                                            f"🧭 **الاتجاه:** {direction}\n"
                                            f"📈 **الاختراق:** `{curr_adx:.2f}` (اخترق مستوى 40)\n"
                                            f"⏱ **الفريم:** {tf_name}"
                                        )
                                        send_telegram(alert_msg)
                                        send_email(
                                            f"اختراق ADX 40: {asset} ({tf_name})",
                                            alert_msg.replace("*", "").replace("`", "")
                                        )
                                break
                        except asyncio.TimeoutError:
                            break
                    await asyncio.sleep(0.15)

    except Exception as e:
        err_msg = f"⚠️ خطأ في الاتصال بمنصة Pocket Option: {e}"
        print(err_msg)
        send_telegram(err_msg)

if __name__ == "__main__":
    asyncio.run(run_scanner())
