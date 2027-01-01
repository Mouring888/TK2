# วิธีใช้ Backtest

โค้ดอยู่ในแพ็กเกจ `tk2/` และทำตามกฎใน [strategy-spec.md](strategy-spec.md)

| ไฟล์ | หน้าที่ |
|---|---|
| `tk2/config.py` | พารามิเตอร์ทั้งหมด (ค่าเริ่มต้นตามสเปกหัวข้อ 7) |
| `tk2/data.py` | โหลด CSV จาก MT5 / CSV ทั่วไป, resample, สร้างข้อมูลจำลอง |
| `tk2/smc.py` | โครงสร้าง BOS/CHoCH, OB, FVG, Liquidity + Sweep, PD, Kill Zone, Volume Spike |
| `tk2/patterns.py` | SOLO / DUO / TRIO พร้อมเกรด A/B/C |
| `tk2/strategy.py` | สร้างสัญญาณ 3 โหมด: `smc`, `pattern`, `combined` |
| `tk2/backtest.py` | จำลองการเทรด + สรุปผล + CLI |

## ติดตั้ง

```bash
pip install -r requirements.txt
python -m pytest -q        # รันเทสต์
```

## ส่งออกข้อมูลราคาจาก MT5

1. เปิด MT5 → กด `Ctrl+U` (Symbols) → เลือก `GOLD`/`XAUUSD` → แท็บ **Bars**
2. เลือก timeframe (M5 หรือ M15) และช่วงวันที่ (แนะนำ 2 ปีขึ้นไป) → **Request** → **Export Bars**
3. บันทึกไฟล์ไว้ในโฟลเดอร์ `data/` (โฟลเดอร์นี้ถูก gitignore ไว้ ไม่ขึ้น GitHub)

เวลาในไฟล์ MT5 เป็นเวลาเซิร์ฟเวอร์ของโบรกเกอร์ XM ส่วนใหญ่ใช้ GMT+2 (ฤดูหนาว) / GMT+3 (ฤดูร้อน)
ให้ระบุด้วย `--tz` เพื่อให้ Kill Zone (เวลาไทย) คำนวณถูก

## รัน

```bash
# ข้อมูลจริงจาก MT5 (M5 แล้วรวมเป็น M15), ทดสอบทั้ง 3 โหมด
python -m tk2.backtest --csv data/XAUUSD_M5.csv --tz Etc/GMT-2 --tf 15min --mode all --trades-out trades.csv

# เปลี่ยนพารามิเตอร์
python -m tk2.backtest --csv data/XAUUSD_M15.csv --tz Etc/GMT-2 --mode smc \
    --set swing_length=30 --set min_score=70 --set spread=0.30

# ทดสอบระบบด้วยข้อมูลจำลอง (ผลไม่มีความหมายทางการเทรด)
python -m tk2.backtest --synthetic 20000 --mode all
```

`--set` ใช้ได้กับพารามิเตอร์ที่เป็นตัวเลข/ข้อความ/true-false ใน `tk2/config.py`

## กติกาการจำลอง (ตั้งใจให้ระมัดระวัง)

- สัญญาณเกิดตอนแท่งปิด → เข้าออเดอร์ที่ราคาเปิดของแท่งถัดไป + ครึ่งหนึ่งของ spread
- ถือได้ทีละ 1 ออเดอร์ และไม่เกิน `max_trades_per_day` ต่อวัน (นับตามวันที่เวลาไทย)
- ถ้าแท่งเดียวโดนทั้ง SL และ TP → ถือว่าโดน SL ก่อน
- ราคา gap ทะลุ SL → ปิดที่ราคาเปิดของแท่งนั้น
- ถึง TP1 → ปิด `tp1_close_pct` (ค่าเริ่มต้น 50%) แล้วเลื่อน SL ไปจุดทุน
- ขนาด position = `equity × risk_pct% ÷ ระยะ SL`
- ตัวตรวจจับทุกตัวใช้ข้อมูลถึงแท่งปัจจุบันเท่านั้น (มีเทสต์ตรวจ look-ahead)

## ผลลัพธ์

| ค่า | ความหมาย |
|---|---|
| `trades`, `trades_per_month` | จำนวนเทรด |
| `win_rate_pct` | % เทรดที่กำไร (รวม BE หลัง TP1 ซึ่งได้ +0.5R) |
| `profit_factor` | กำไรรวม ÷ ขาดทุนรวม |
| `expectancy_r` | กำไรเฉลี่ยต่อเทรดในหน่วย R |
| `max_drawdown_pct` | equity ลดลงมากที่สุดจากจุดสูงสุด |
| `exit_reasons` | จำนวนเทรดที่ปิดด้วย TP2 / BE / SL / EOD |

## ข้อจำกัดที่รู้อยู่

- TP ใช้ 1R/2R ยังไม่ใช้เป้า liquidity / POC / VAH / VAL
- ยังไม่มี Market Profile (POC/VAH/VAL), IDM และตัวกรองข่าว
- ยังไม่มี walk-forward optimization (สเปกหัวข้อ 8 ข้อ 4)
- ค่า `[TBD]`/`[inferred]` ในสเปกเป็นค่าตั้งต้น ต้องทดสอบกับข้อมูลจริง
