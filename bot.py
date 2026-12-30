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

# الإعدادات
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN") or "8835837920:AAG6ZdjZsu5PQK5TXlogXr-mZEW5n6wFySE"
CHAT_ID = os.getenv("CHAT_ID") or "620712460"
EMAIL_SENDER = os.getenv("EMAIL_SENDER")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD")
EMAIL_RECEIVER = os.getenv("EMAIL_RECEIVER")

PO_SESSION = os.getenv("PO_SESSION") or '42["auth",{"sessionToken":"6688ca4b89efbaa8ea7ceaff184e742b","uid":147490366,"lang":"en","currentUrl":"cabinet","isChart":1}]'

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
    # الرابط الصحيح لتيليجرام
    url = "https://telegram.org" + str(TELEGRAM_TOKEN).strip() + "/sendMessage"
    try:
        res = requests.post(url, data={"chat_id": str(CHAT_ID).strip(), "text": message, "parse_mode": "Markdown"}, timeout=10)
        if res.status_code != 200:
            print(f"رد تيليجرام: {res.text}")
        else:
            print("تم إرسال رسالة تيليجرام بنجاح!")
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
        with smtplib.SMTP_SSL("https://gmail.com", 465, timeout=15) as server:
            server.login(EMAIL_SENDER, EMAIL_PASSWORD)
            server.sendmail(EMAIL_SENDER, EMAIL_RECEIVER, msg.as_string())
            print("تم إرسال الإيميل بنجاح!")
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
        "⏱ **الفريمات:** 3، 5، 10 دقائق\n"
        "🔍 **الأصول:** جميع أزواج وشركات OTC"
    )
    print("جاري إرسال إشعار بدء المراقبة...")
    send_telegram(start_msg)
    send_email("Pocket Option Bot - بدأ المراقبة", start_msg.replace("*", ""))

    # قائمة الخوادم البديلة في حال إغلاق أحدها للاتصال
    servers = [
        "wss://api-eu.po.market/socket.io/?EIO=4&transport=websocket",
        "wss://api-us-north.po.market/socket.io/?EIO=4&transport=websocket",
        "wss://api-asia.po.market/socket.io/?EIO=4&transport=websocket"
    ]

    connected = False
    for ws_url in servers:
        try:
            print(f"محاولة الاتصال بالخادم: {ws_url}")
            async with websockets.connect(ws_url, additional_headers=HEADERS, ping_interval=None) as ws:
                ping_task = asyncio.create_task(keep_alive(ws))
                
                await ws.recv()
                await ws.send("40")
                await ws.recv()
                
                auth_payload = PO_SESSION if PO_SESSION.startswith('42["auth"') else f'42["auth",{{"sessionToken":"{PO_SESSION}","uid":147490366,"lang":"en","currentUrl":"cabinet","isChart":1}}]'
                await ws.send(auth_payload)
                
                assets_otc = []
                start_wait = time.time()
                while time.time() - start_wait < 8:
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=2)
                        if msg == "2":
                            await ws.send("3")
                        if "auth/success" in msg:
                            print("تم تسجيل الدخول في Pocket Option بنجاح!")
                            connected = True
                        if "updateAssets" in msg:
                            data = json.loads(msg[2:])[1]
                            assets_otc = [item[1] for item in data if "_otc" in str(item[1]).lower() and item[14] == 1]
                            break
                    except asyncio.TimeoutError:
                        continue

                if not connected and not assets_otc:
                    ping_task.cancel()
                    continue

                if not assets_otc:
                    assets_otc = [
                        "EURUSD_otc", "GBPUSD_otc", "USDJPY_otc", "AUDCAD_otc", "EURRUB_otc",
                        "USDCHF_otc", "USDCAD_otc", "NZDUSD_otc", "EURJPY_otc", "GBPJPY_otc",
                        "AAPL_otc", "MSFT_otc", "TSLA_otc", "AMZN_otc", "META_otc", "NFLX_otc", "NVDA_otc"
                    ]

                print(f"تم العثور على {len(assets_otc)} أصل OTC نشط. جاري فحص الشموع...")

                for asset in assets_otc:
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
                                                f"🧭 **الاتجاه:** {direction}\n"
                                                f"📈 **الاختراق:** `{curr_adx:.2f}` (اخترق مستوى 40)\n"
                                                f"⏱ **الفريم:** {tf_name}"
                                            )
                                            print(f"تم رصد اختراق: {asset} على فريم {tf_name}")
                                            send_telegram(alert_msg)
                                            send_email(
                                                f"اختراق ADX 40: {asset} ({tf_name})",
                                                alert_msg.replace("*", "").replace("`", "")
                                            )
                                    break
                            except asyncio.TimeoutError:
                                break
                        await asyncio.sleep(0.15)
                
                ping_task.cancel()
                print("اكتملت جولة الفحص بنجاح!")
                break

        except Exception as e:
            print(f"محاولة الخادم التالي بسبب: {e}")
            continue

    if not connected:
        err_msg = "⚠️ تعذر المصادقة مع Pocket Option (يرجى تحديث كود الجلسة PO_SESSION من المتصفح)."
        print(err_msg)
        send_telegram(err_msg)

if __name__ == "__main__":
    asyncio.run(run_scanner())
