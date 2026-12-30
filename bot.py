import os
import json
import time
import asyncio
import smtplib
from email.mime.text import MIMEText
import requests
import pandas as pd
import websockets

# قراءة الإعدادات السرية من GitHub Secrets
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")
EMAIL_SENDER = os.getenv("EMAIL_SENDER")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD")
EMAIL_RECEIVER = os.getenv("EMAIL_RECEIVER")
PO_SESSION = os.getenv("PO_SESSION")

TIMEFRAMES = {
    "3 دقائق": 180,
    "5 دقائق": 300,
    "10 دقائق": 600
}

TARGET_PAYOUTS = [91, 92]

HEADERS = {
    "Origin": "https://pocketoption.com",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

WS_URL = "wss://api-eu.po.market/socket.io/?EIO=4&transport=websocket"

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
        clean_pass = EMAIL_PASSWORD.replace(" ", "").strip()
        with smtplib.SMTP_SSL("https://gmail.com", 465, timeout=15) as server:
            server.login(EMAIL_SENDER.strip(), clean_pass)
            server.sendmail(EMAIL_SENDER.strip(), EMAIL_RECEIVER.strip(), msg.as_string())
            print("✅ تم إرسال الإيميل بنجاح!")
    except Exception as e:
        print(f"❌ خطأ إيميل: {e}")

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

async def keep_alive(ws):
    while True:
        try:
            await asyncio.sleep(15)
            await ws.send("2")
        except Exception:
            break

async def run_scanner():
    start_msg = (
        "✅ **بدأ البوت في مراقبة السوق الآن**\n"
        "📊 **المؤشر:** ADX 7 (اختراق مستوى 40)\n"
        "💰 **الفلتر:** أزواج وشركات OTC (ربح 91% و 92% فقط)\n"
        "⏱ **الفريمات:** 3، 5، 10 دقائق"
    )
    print("جاري إرسال إشعار بدء المراقبة...")
    send_telegram(start_msg)
    send_email("Pocket Option Bot - بدأ المراقبة (91%-92%)", start_msg.replace("*", ""))

    if not PO_SESSION:
        print("❌ خطأ: كود الجلسة PO_SESSION غير موجود في Secrets")
        return

    try:
        async with websockets.connect(WS_URL, extra_headers=HEADERS, ping_interval=None) as ws:
            ping_task = asyncio.create_task(keep_alive(ws))
            
            await ws.recv()
            await ws.send("40")
            await ws.recv()
            
            # إرسال صيغة المتصفح الأصلية (sessionToken) كما هي
            auth_payload = PO_SESSION.strip()
            await ws.send(auth_payload)
            
            filtered_assets = {}
            authenticated = False
            start_wait = time.time()
            
            while time.time() - start_wait < 10:
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=2)
                    if msg == "2":
                        await ws.send("3")
                    elif "auth/success" in msg:
                        authenticated = True
                        print("✅ تم تسجيل الدخول والمصادقة في Pocket Option بنجاح!")
                    elif "updateAssets" in msg:
                        data = json.loads(msg[2:])[1]
                        for item in data:
                            if isinstance(item, list) and len(item) > 14:
                                symbol = str(item[1])
                                payout = int(item[5]) if str(item[5]).isdigit() else 0
                                is_open = (item[14] == 1)
                                if "_otc" in symbol.lower() and is_open and payout in TARGET_PAYOUTS:
                                    filtered_assets[symbol] = payout
                        if filtered_assets:
                            break
                except asyncio.TimeoutError:
                    continue

            if not authenticated:
                err = "⚠️ كود الجلسة PO_SESSION منتهي الصلاحية! يرجى نسخ سطر 42[\"auth\",...] جديد من المتصفح وتحديثه في Secrets."
                print(err)
                send_telegram(err)
                ping_task.cancel()
                return

            print(f"🎯 تم فلترة {len(filtered_assets)} أصل OTC بنسبة ربح 91% أو 92% حالياً. جاري الفحص...")

            for asset, payout in filtered_assets.items():
                for tf_name, tf_sec in TIMEFRAMES.items():
                    req_id = int(time.time() * 1000)
                    history_req = f'42["loadHistoryPeriod",{{"asset":"{asset}","index":{req_id},"time":{int(time.time())},"offset":{tf_sec * 40},"period":{tf_sec}}}]'
                    await ws.send(history_req)
                    
                    wait_candle = time.time()
                    while time.time() - wait_candle < 3:
                        try:
                            resp = await asyncio.wait_for(ws.recv(), timeout=1)
                            if resp == "2":
                                await ws.send("3")
                            elif "loadHistoryPeriod" in resp or '"candles"' in resp:
                                parsed = json.loads(resp[2:])[1]
                                candles = parsed.get("candles", [])
                                if len(candles) >= 15:
                                    prev_adx, curr_adx, direction = calculate_adx(candles, period=7)
                                    
                                    if prev_adx <= 40 and curr_adx > 40:
                                        alert_msg = (
                                            f"🚨 **تنبيه اختراق ADX 7** 🚨\n\n"
                                            f"💱 **الزوج / الشركة:** `{asset}`\n"
                                            f"💰 **نسبة الربح:** `{payout}%`\n"
                                            f"🧭 **الاتجاه:** {direction}\n"
                                            f"📈 **الاختراق:** `{curr_adx:.2f}` (اخترق مستوى 40)\n"
                                            f"⏱ **الفريم:** {tf_name}"
                                        )
                                        print(f"🚨 تم رصد اختراق: {asset} ({tf_name}) - ربح {payout}%")
                                        send_telegram(alert_msg)
                                        send_email(
                                            f"اختراق ADX 40: {asset} ({tf_name}) - {payout}%",
                                            alert_msg.replace("*", "").replace("`", "")
                                        )
                                break
                        except asyncio.TimeoutError:
                            break
                    await asyncio.sleep(0.15)

            ping_task.cancel()
            print("✅ اكتملت جولة الفحص بنجاح!")

    except Exception as e:
        err_msg = f"⚠️ خطأ في الاتصال: {e}"
        print(err_msg)
        send_telegram(err_msg)

if __name__ == "__main__":
    asyncio.run(run_scanner())
