import os
import json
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

TIMEFRAMES = {
    "3 دقائق": 180,
    "5 دقائق": 300,
    "10 دقائق": 600
}

TARGET_PAYOUTS = [91, 92]

def format_ssid(raw_session):
    """تحويل صيغة المتصفح تلقائياً إلى الصيغة التي تطلبها مكتبة pocketoptionapi_async"""
    if not raw_session:
        return None
    raw_session = raw_session.strip()
    try:
        if raw_session.startswith('42["auth",'):
            json_str = raw_session[len('42["auth",'):-1]
            data = json.loads(json_str)
            token = data.get("session") or data.get("sessionToken")
            uid = data.get("uid", 0)
            if token:
                formatted = {"session": token, "isDemo": 1, "uid": uid, "platform": 1}
                return f'42["auth",{json.dumps(formatted, separators=(",", ":"))}]'
    except Exception:
        pass
    return raw_session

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
async def get_filtered_otc_assets(client):
    filtered = {}
    raw_assets = getattr(client, "assets", None) or getattr(client, "available_assets", None)
    if callable(raw_assets):
        try:
            raw_assets = await raw_assets()
        except Exception:
            raw_assets = None

    if isinstance(raw_assets, dict):
        for symbol, info in raw_assets.items():
            if "_otc" in str(symbol).lower():
                payout = info.get("payout", 0) if isinstance(info, dict) else 0
                is_open = info.get("is_open", True) if isinstance(info, dict) else True
                if is_open and int(payout) in TARGET_PAYOUTS:
                    filtered[symbol] = int(payout)
    elif isinstance(raw_assets, list):
        for item in raw_assets:
            if isinstance(item, (list, tuple)) and len(item) > 14:
                symbol = str(item[1])
                payout = int(item[5]) if str(item[5]).isdigit() else 0
                is_open = (item[14] == 1)
                if "_otc" in symbol.lower() and is_open and payout in TARGET_PAYOUTS:
                    filtered[symbol] = payout
            elif isinstance(item, dict):
                symbol = str(item.get("symbol", item.get("name", "")))
                payout = int(item.get("payout", 0))
                is_open = item.get("is_open", True)
                if "_otc" in symbol.lower() and is_open and payout in TARGET_PAYOUTS:
                    filtered[symbol] = payout

    if not filtered:
        all_otc_fallback = [
            "EURUSD_otc", "GBPUSD_otc", "USDJPY_otc", "AUDCAD_otc", "EURRUB_otc",
            "USDCHF_otc", "USDCAD_otc", "NZDUSD_otc", "EURJPY_otc", "GBPJPY_otc",
            "AUDUSD_otc", "EURGBP_otc", "AUDJPY_otc", "CADJPY_otc", "CHFJPY_otc",
            "EURAUD_otc", "EURCAD_otc", "EURCHF_otc", "EURNZD_otc", "GBPAUD_otc",
            "GBPCAD_otc", "GBPCHF_otc", "GBPNZD_otc", "AUDCHF_otc", "AUDNZD_otc",
            "CADCHF_otc", "NZDCAD_otc", "NZDCHF_otc", "NZDJPY_otc", "USDRUB_otc",
            "USDCNH_otc", "USDINR_otc", "USDBRL_otc", "USDMXN_otc", "USDZAR_otc",
            "USDTRY_otc", "USDSGD_otc", "USDTHB_otc", "USDVND_otc", "USDIDR_otc",
            "USDMYR_otc", "USDPHP_otc", "USDPKR_otc", "USDBDT_otc", "USDEGP_otc",
            "USDARS_otc", "USDCLP_otc", "USDCOP_otc", "USDDZD_otc", "USDTND_otc",
            "MADUSD_otc", "QARCNY_otc", "OMRCNY_otc", "JODCNY_otc", "BHD_CNY_otc",
            "SARCNY_otc", "AEDCNY_otc", "KWD_CNY_otc", "LBPUSD_otc", "YERUSD_otc",
            "SYPUSD_otc", "IQDUSD_otc", "IRRUSD_otc",
            "AAPL_otc", "MSFT_otc", "TSLA_otc", "AMZN_otc", "META_otc", "NFLX_otc",
            "NVDA_otc", "GOOGL_otc", "INTC_otc", "AMD_otc", "BA_otc", "DIS_otc",
            "JNJ_otc", "PFE_otc", "MRNA_otc", "V_otc", "MA_otc", "JPM_otc",
            "BAC_otc", "C_otc", "GS_otc", "WMT_otc", "KO_otc", "PEP_otc",
            "MCD_otc", "SBUX_otc", "NKE_otc", "XOM_otc", "CVX_otc", "T_otc",
            "VZ_otc", "CSCO_otc", "ORCL_otc", "IBM_otc", "CRM_otc", "ADBE_otc",
            "PYPL_otc", "SQ_otc", "UBER_otc", "LYFT_otc", "SNAP_otc", "TWTR_otc",
            "BABA_otc", "JD_otc", "BIDU_otc", "NIO_otc", "F_otc", "GM_otc",
            "GE_otc", "MMM_otc", "CAT_otc", "HON_otc", "UNH_otc", "HD_otc",
            "LOW_otc", "COST_otc", "TGT_otc", "PG_otc", "UL_otc", "SONY_otc"
        ]
        if hasattr(client, "get_payout"):
            for sym in all_otc_fallback:
                try:
                    p = await client.get_payout(sym)
                    if p and int(p) in TARGET_PAYOUTS:
                        filtered[sym] = int(p)
                except Exception:
                    continue
        else:
            for sym in all_otc_fallback:
                filtered[sym] = "91-92%"

    return filtered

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

    ssid_formatted = format_ssid(PO_SESSION)
    if not ssid_formatted:
        print("❌ خطأ: كود الجلسة PO_SESSION غير موجود في Secrets")
        return

    try:
        client = AsyncPocketOptionClient(ssid=ssid_formatted, is_demo=True)
        await client.connect()
        await asyncio.sleep(3)

        filtered_assets = await get_filtered_otc_assets(client)
        print(f"🎯 تم فلترة {len(filtered_assets)} أصل OTC بنسبة ربح 91% أو 92%. جاري الفحص...")

        for asset, payout in filtered_assets.items():
            for tf_name, tf_sec in TIMEFRAMES.items():
                try:
                    candles = await client.get_candles(asset, timeframe=tf_sec, count=40)
                    if candles is not None and len(candles) >= 15:
                        prev_adx, curr_adx, direction = calculate_adx(candles, period=7)
                        
                        if prev_adx <= 40 and curr_adx > 40:
                            payout_str = f"{payout}%" if isinstance(payout, int) else payout
                            alert_msg = (
                                f"🚨 **تنبيه اختراق ADX 7** 🚨\n\n"
                                f"💱 **الزوج / الشركة:** `{asset}`\n"
                                f"💰 **نسبة الربح:** `{payout_str}`\n"
                                f"🧭 **الاتجاه:** {direction}\n"
                                f"📈 **الاختراق:** `{curr_adx:.2f}` (اخترق مستوى 40)\n"
                                f"⏱ **الفريم:** {tf_name}"
                            )
                            print(f"🚨 تم رصد اختراق: {asset} ({tf_name}) - ربح {payout_str}")
                            send_telegram(alert_msg)
                            send_email(
                                f"اختراق ADX 40: {asset} ({tf_name}) - {payout_str}",
                                alert_msg.replace("*", "").replace("`", "")
                            )
                except Exception:
                    continue
                await asyncio.sleep(0.15)

        await client.disconnect()
        print("✅ اكتملت جولة الفحص بنجاح!")

    except Exception as e:
        err_msg = f"⚠️ تنبيه من البوت: {e}"
        print(err_msg)
        send_telegram(err_msg)

if __name__ == "__main__":
    asyncio.run(run_scanner())
