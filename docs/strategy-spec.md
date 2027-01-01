# สเปกกลยุทธ์: TKT SMC Gold + SOLO-DUO-TRIO

สเปกนี้สรุปกฎจากหนังสือ "TKT SMC Gold TradingView" (เฒ่าแก่เทรด, อินดิเคเตอร์ TKT SMC Gold Pro v7.0 และระบบ SOLO-DUO-TRIO V.8) และเรียบเรียงใหม่เป็นกฎที่เขียนเป็นโค้ดได้ เพื่อใช้สร้างบอทและ backtest

- **สินทรัพย์:** ทองคำ (XAUUSD / GC1!)
- **Timeframe:** 5m – 4H (ฝึก/ทดสอบเริ่มที่ 15m และ 5m; ถือยาวใช้ 1H/4H)
- **เวลา:** ทุกช่วงเวลาในเอกสารนี้เป็นเวลาไทย (Asia/Bangkok, UTC+7)

สถานะของแต่ละค่า:
- `[book]` ค่าที่หนังสือระบุตรง ๆ
- `[inferred]` อนุมานจากภาพหน้าจอ ต้องยืนยันด้วย backtest
- `[TBD]` หนังสือไม่ได้ระบุ ต้องกำหนดเองและ optimize

---

## 1. ลำดับการตัดสินใจ (5 ขั้น)

ทุกสัญญาณต้องผ่านครบ 5 ขั้นตามลำดับ ขั้นใดไม่ผ่านถือว่าไม่มี setup

```
Bias -> Premium/Discount -> Zone (OB/FVG) -> Kill Zone -> Trigger -> Entry
```

| ขั้น | เงื่อนไข Buy | เงื่อนไข Sell |
|---|---|---|
| 1. Bias | Swing trend = Bullish | Swing trend = Bearish |
| 2. PD | ราคาอยู่ใน Discount (≤ 25% ของช่วง) | ราคาอยู่ใน Premium (≥ 75% ของช่วง) |
| 3. Zone | ราคาแตะ Bullish OB หรือ Bullish FVG | ราคาแตะ Bearish OB หรือ Bearish FVG |
| 4. Time | อยู่ใน London หรือ NY AM Kill Zone | เหมือนกัน |
| 5. Trigger | อย่างน้อย 1 ข้อ: SSL sweep, internal CHoCH/BOS ขึ้น, volume spike ขาขึ้น | อย่างน้อย 1 ข้อ: BSL sweep, internal CHoCH/BOS ลง, volume spike ขาลง |

ข้อห้าม:
- เพิ่งเกิด CHoCH สวนเทรนด์หลัก → ห้ามเข้าจนกว่าจะมีโครงสร้างยืนยัน
- ราคาอยู่แถว Equilibrium (25% < PD < 75%) → ห้ามเข้า `[book]`
- ห้ามเข้าเพราะเห็นป้าย IDM อย่างเดียว

---

## 2. องค์ประกอบ

### 2.1 Market Structure (BOS / CHoCH)

- **BOS:** ราคาปิดทะลุ swing high/low ล่าสุดไปทางเดียวกับเทรนด์ → เทรนด์ไปต่อ
- **CHoCH:** ราคาปิดทะลุ swing high/low สวนเทรนด์เดิม → อาจเปลี่ยนฝั่ง
- มี 2 ระดับ:
  - **Swing** (โครงสร้างใหญ่) ใช้หา Bias
  - **Internal** (โครงสร้างย่อย) ใช้เป็น trigger
- `swing_length` `[TBD]` (เริ่มทดสอบที่ 50)
- `internal_length` `[TBD]` (เริ่มทดสอบที่ 5)
- ใช้ราคาปิด (close) ยืนยันการทะลุ `[TBD: close vs wick]`

### 2.2 Order Block (OB)

- แท่งเทียนฝั่งตรงข้ามแท่งสุดท้ายก่อนเกิด displacement ที่ทำให้เกิด BOS/CHoCH
- Bullish OB = แท่งแดงสุดท้ายก่อนราคาวิ่งขึ้นทะลุโครงสร้าง (Bearish OB กลับกัน)
- โซนเป็นโมฆะ (mitigated/invalid) เมื่อราคาปิดทะลุขอบด้านไกลของโซน
- ใช้เฉพาะ Internal OB ตามค่าเริ่มต้นของหนังสือ `[book]`

### 2.3 Fair Value Gap (FVG)

- **Bullish FVG:** `low[0] > high[2]` ช่องว่างคือ `(high[2], low[0])`
- **Bearish FVG:** `high[0] < low[2]` ช่องว่างคือ `(high[0], low[2])`
- `min_fvg_size = 50` points `[book]`
- `use_volume_threshold = true` `[book]` — แท่งกลางต้องมี volume spike `[inferred]`
- `fvg_extension = 20` bars `[book]`
- `max_fvg_display = 10` `[book]`
- **Fresh:** ราคายังไม่แตะกึ่งกลาง (midpoint) ของ FVG
- **Filled:** ราคาแตะ midpoint แล้ว → ตัดทิ้ง
- ระดับ entry ที่แนะนำ: บริเวณ midpoint
- ถ้า FVG ซ้อนหรืออยู่ใกล้ OB ฝั่งเดียวกัน = โซนคุณภาพสูง

### 2.4 Liquidity (BSL / SSL) และ Sweep

- **BSL:** กลุ่มของ high ที่ใกล้กัน (equal highs) ≥ `min_touches` จุด
- **SSL:** กลุ่มของ low ที่ใกล้กัน (equal lows) ≥ `min_touches` จุด
- `liquidity_lookback = 100` bars `[book]`
- `min_touches = 3` `[book]`
- `tolerance = 0.02%` `[book]` — ใช้ตัดสินว่า high/low สองจุด "เท่ากัน"
- **Sweep:** ไส้เทียนทะลุระดับแล้วราคากลับมาปิดในกรอบเดิม `[TBD: หนังสือเขียนว่า "ปิดทะลุ" ต้องทดสอบทั้งสองแบบ]`
- ใช้งาน 3 แบบ:
  - เป็น TP (Buy มอง BSL, Sell มอง SSL)
  - เป็น trigger กลับตัว (sweep แล้วตามด้วย internal CHoCH)
  - เป็นตัวกรอง: ถ้าราคากำลังจะชน liquidity ฝั่งตรงข้ามใกล้ ๆ ห้ามเข้าสวน

### 2.5 Premium / Discount

- ช่วงราคาคำนวณจาก swing high ถึง swing low ล่าสุด
- ระดับที่ใช้ `[book]`:

| ระดับ | สูตร |
|---|---|
| Premium 90 | low + 0.90 × range |
| Premium 75 | low + 0.75 × range |
| Equilibrium | low + 0.50 × range |
| Discount 25 | low + 0.25 × range |
| Discount 10 | low + 0.10 × range |

### 2.6 Market Profile (POC / VAH / VAL) — แบบย่อ

- ใช้ Typical Price `(H+L+C)/3` ถ่วงด้วย Volume `[book]`
- POC = VWAP ของช่วงที่ใช้คำนวณ `[inferred]`
- VAH / VAL = POC ± k × ส่วนเบี่ยงเบนมาตรฐานถ่วงด้วยวอลุ่ม `[book]`; `k` `[TBD]` (เริ่มที่ 1.0)
- ช่วงที่ใช้คำนวณ `[TBD]` (เริ่มที่ session ก่อนหน้า หรือ 100 bars)
- ใช้เป็นเป้า TP และแนวรับ-ต้าน

### 2.7 Kill Zones (เวลาไทย) `[book]`

| ช่วง | เวลา | การใช้งาน |
|---|---|---|
| Asia | 07:00 – 13:00 | วางแผนเท่านั้น ไม่เข้าเทรด |
| London | 14:00 – 17:00 | เข้าเทรดได้ |
| NY AM | 20:00 – 23:00 | เข้าเทรดได้ |

ข้อควรระวัง: เวลาในหนังสือเป็นค่าตายตัว ไม่ปรับตาม Daylight Saving ของ UK/US ควร backtest ทั้งแบบตายตัวและแบบเลื่อนตาม DST

### 2.8 Volume Spike `[book]`

```
volume[0] > 1.5 × volume[1]
```

ต้องเป็นแท่งทิศเดียวกับ Bias (แท่งเขียวสำหรับ Buy, แท่งแดงสำหรับ Sell)

### 2.9 Inducement (IDM)

- swing ย่อยที่อยู่ก่อนถึงโซน มักเป็นจุดล่อให้เข้าเร็ว
- ใช้เป็นคำเตือนเท่านั้น: ถ้ามี IDM ระหว่างราคากับโซน ให้รอราคากวาด IDM ก่อน `[inferred]`

---

## 3. คะแนนรวม (Confluence Score)

หนังสือไม่เปิดเผยสูตร น้ำหนักด้านล่างอนุมานจากภาพแดชบอร์ดที่แสดง "S30+OB20", "S30+KZ15+OB20", "+V10" `[inferred]`

| ปัจจัย | คะแนน |
|---|---|
| Structure ตรงฝั่ง | 30 |
| ราคาอยู่ใน/ใกล้ OB ฝั่งเดียวกัน | 20 |
| PD ตรงฝั่ง | 25 `[TBD]` |
| อยู่ใน Kill Zone | 15 |
| Volume spike | 10 |
| **รวม** | **100** |

เกณฑ์ขึ้นสัญญาณ:
- คะแนน ≥ 60 `[inferred: ป้ายที่เห็นคือ 60%, 70%, 75%]`
- มีปัจจัยที่ผ่าน ≥ 3 ข้อ `[book]`

---

## 4. Candlestick Patterns (SOLO-DUO-TRIO)

ใช้เป็น trigger เพิ่มเติม สัญญาณจาก pattern จะนับเฉพาะเมื่อทิศตรงกับ Bias และคะแนนรวมผ่านเกณฑ์ `[book]`

นิยามตัวแปร: `body = |C-O|`, `range = H-L`, `upper = H - max(O,C)`, `lower = min(O,C) - L`

### 4.1 SOLO (1 แท่ง)

**Hammer (Buy)** — ต้องเกิดหลังขาลง
- `body < 0.30 × range`
- `lower ≥ 2 × body`
- `upper ≤ 0.5 × body`

**Shooting Star (Sell)** — ต้องเกิดหลังขาขึ้น
- `body < 0.30 × range`
- `upper ≥ 2 × body`
- `lower ≤ 0.5 × body`

เกรด:

| เกรด | เงื่อนไข | ความน่าเชื่อถือ (ตามหนังสือ) |
|---|---|---|
| A | ไส้ ≥ 3 × body, ไม่มีไส้ฝั่งตรงข้าม, สีตรงทิศ, อยู่ในโซน | 70–80% |
| B | ไส้ 2–3 × body, ไส้ฝั่งตรงข้ามเล็กน้อย, หลังเทรนด์ | 55–70% |
| C | ไส้ 2 × body, ไม่มีบริบท | < 55% → ไม่เทรด |

### 4.2 DUO (2 แท่ง)

**Bullish Engulfing (Buy)** — หลังขาลง หรือที่ Demand Zone
- แท่ง 1 แดง, แท่ง 2 เขียว
- `O[0] ≤ C[1]` และ `C[0] ≥ O[1]` (ตัวเทียนแท่ง 2 กลืนตัวเทียนแท่ง 1)

**Bearish Engulfing (Sell)** — กลับกัน หลังขาขึ้น หรือที่ Supply Zone

เกรด:

| เกรด | เงื่อนไข | ความน่าเชื่อถือ (ตามหนังสือ) |
|---|---|---|
| A | body2 ≥ 1.5 × body1, กลืนทั้ง High-Low, วอลุ่มสูง, ที่ key level | 75–85% |
| B | กลืนตัวเทียน ขนาดใกล้กัน หลังเทรนด์ | 60–75% |
| C | กลืนแค่ตัวเทียน ไม่มีบริบท | < 60% → ไม่เทรด |

ตัวกรอง: ไม่เทรด Engulfing ที่เกิดตอนวอลุ่มต่ำหรือนอกเวลาตลาดหลัก

### 4.3 TRIO (3 แท่ง)

**Morning Star (Buy)**
- แท่ง 1: ขาลงตัวใหญ่
- แท่ง 2: ตัวเทียนเล็ก
- แท่ง 3: ขาขึ้น ปิดเกินครึ่งหนึ่งของตัวเทียนแท่ง 1

**Evening Star (Sell)** — กลับกัน

แบบย่อย:
- **TRIO-1:** classic (แท่ง 1 ใหญ่ → แท่ง 2 เล็ก → แท่ง 3 ใหญ่)
- **TRIO-2:** momentum ค่อย ๆ อ่อนลง (แท่ง 1 เล็ก → แท่ง 2 เล็ก → แท่ง 3 ใหญ่)
- **TRIO-3:** แท่ง 2 เป็นสีตรงข้าม (divergence)

เกรด:

| เกรด | เงื่อนไข | ความน่าเชื่อถือ (ตามหนังสือ) |
|---|---|---|
| A | แท่ง 2 มี gap, แท่ง 3 ปิดเกิน 50%, วอลุ่มแท่ง 3 สูง, ที่ key level | 80–90% |
| B | ไม่มี gap, แท่ง 3 ปิดเกิน 50%, หลังเทรนด์ชัด | 65–80% |
| C | แท่ง 3 ปิดไม่ถึง 50% | < 65% → ไม่เทรด |

หมายเหตุ: ทองซื้อขายเกือบ 24 ชม. gap จึงเกิดน้อย ควรนิยาม gap ว่าเป็นช่องว่างระหว่างตัวเทียน (body gap) `[TBD]`

### 4.4 บริบทที่ใช้กรองสัญญาณ pattern

บริบทที่ดี:
- เกิดที่ OB, FVG หรือ Liquidity pool
- ทิศตรงกับเทรนด์ของ timeframe ใหญ่
- เกิดหลัง liquidity sweep

บริบทที่ต้องข้าม:
- เกิดกลางกรอบ หรือในช่วง sideway
- สวนเทรนด์ของ timeframe ใหญ่
- เกิดช่วงวอลุ่มต่ำ (Asia)
- เกิดก่อนข่าวแรง (high-impact news)

---

## 5. Entry / Stop Loss / Take Profit

### 5.1 Entry

- **ฝั่ง SMC (โซน + trigger):** เข้าเมื่อ trigger ยืนยันปิดแท่ง
- **ฝั่ง pattern:** รอแท่งยืนยันถัดไป
  - Buy: แท่งยืนยันปิดเหนือ High ของ pattern
  - Sell: แท่งยืนยันปิดใต้ Low ของ pattern

### 5.2 Stop Loss

| ที่มาของ setup | ตำแหน่ง SL |
|---|---|
| Buy จาก OB/FVG | ใต้ขอบล่างของโซน หรือใต้ swing low ที่ทำให้ไอเดียผิด |
| Sell จาก OB/FVG | เหนือขอบบนของโซน หรือเหนือ swing high ที่ทำให้ไอเดียผิด |
| Pattern | ใต้ Low (Buy) / เหนือ High (Sell) ของ pattern + buffer |

- ห้ามวาง SL กลางโซน
- `sl_buffer` = 5–10 pips `[book]` (ทอง: 1 pip = $0.10 → $0.50–1.00 `[TBD: ยืนยันนิยาม pip กับโบรกเกอร์]`)
- ห้ามย้าย SL หนี

### 5.3 Take Profit

| เป้า | สัดส่วนปิด | ระดับ |
|---|---|---|
| TP1 | 30–50% | 1R หรือ POC / liquidity จุดแรก (เอาตัวที่ใกล้กว่า) |
| TP2 | ที่เหลือ | 2R หรือ BSL/SSL ใหญ่ / VAH / VAL |
| TP3 (ถ้ามี) | — | swing high/low ถัดไป |

- เมื่อ TP1 สำเร็จ เลื่อน SL ไปจุดทุน (BE)
- โค้ด: `tp_mode=liquidity` ใช้ BSL/SSL, swing high/low และ internal high/low เป็นเป้า (ยังไม่มี POC/VAH/VAL) ดูรายละเอียดใน [backtest.md](backtest.md)

---

## 6. การจัดการความเสี่ยง

| ค่า | ค่าเริ่มต้น | ที่มา |
|---|---|---|
| ความเสี่ยงต่อไม้ | 1% ของ equity | `[book]` SOLO-DUO-TRIO แนะนำ 1–2%; TKT แนะนำ 1–3% สำหรับมือใหม่ |
| ความเสี่ยงต่อไม้สูงสุด | 2% | `[book]` |
| จำนวน setup ต่อวัน | ≤ 2 | `[book]` "1–2 setup ที่ดีที่สุดต่อวัน" |
| เปิดพร้อมกันหลาย position | ไม่อนุญาต | `[book]` |
| ขนาด lot | `risk_amount / (SL distance × มูลค่าต่อจุด)` | — |

ตัวกรองตลาด (ตัวอย่าง C ในหนังสือ) — ถ้าเจอข้อใดข้อหนึ่ง ให้ลดขนาดหรือหยุดเทรด:
- BOS/CHoCH สลับทิศบ่อย
- ราคาค้างอยู่แถว Equilibrium นาน ไม่มี displacement
- FVG เกิดน้อย หรือถูกเติมเร็ว
- Liquidity ถูกกวาดสลับไปมา

---

## 7. พารามิเตอร์ทั้งหมด

| กลุ่ม | ชื่อ | ค่าเริ่มต้น | ที่มา |
|---|---|---|---|
| Structure | `swing_length` | 50 | `[TBD]` |
| Structure | `internal_length` | 5 | `[TBD]` |
| FVG | `min_fvg_size_points` | 50 | `[book]` |
| FVG | `fvg_extension_bars` | 20 | `[book]` |
| FVG | `max_fvg` | 10 | `[book]` |
| FVG | `fvg_use_volume` | true | `[book]` |
| Liquidity | `liq_lookback` | 100 | `[book]` |
| Liquidity | `liq_min_touches` | 3 | `[book]` |
| Liquidity | `liq_tolerance_pct` | 0.02 | `[book]` |
| PD | `discount_max` | 0.25 | `[book]` |
| PD | `premium_min` | 0.75 | `[book]` |
| Profile | `va_k` | 1.0 | `[TBD]` |
| Volume | `vol_spike_mult` | 1.5 | `[book]` |
| Time | `killzones` | London 14–17, NY 20–23 (UTC+7) | `[book]` |
| Score | `min_score` | 60 | `[inferred]` |
| Score | `min_factors` | 3 | `[book]` |
| Pattern | `max_body_ratio` | 0.30 | `[book]` |
| Pattern | `min_wick_body` | 2.0 | `[book]` |
| Pattern | `max_opp_wick_body` | 0.5 | `[book]` |
| Pattern | `engulf_a_ratio` | 1.5 | `[book]` |
| Pattern | `star_close_pct` | 0.5 | `[book]` |
| Pattern | `min_grade` | B | `[inferred]` |
| Risk | `risk_pct` | 1.0 | `[book]` |
| Risk | `max_trades_per_day` | 2 | `[book]` |
| Exit | `tp1_r` | 1.0 | `[book]` |
| Exit | `tp2_r` | 2.0 | `[book]` |
| Exit | `tp1_close_pct` | 0.5 | `[book]` |
| Exit | `move_sl_be_after_tp1` | true | `[book]` |
| Exit | `sl_buffer_pips` | 5 | `[book]` |

---

## 8. แผนทดสอบ

1. เขียนตัวตรวจจับแต่ละองค์ประกอบแยกกัน พร้อม unit test (FVG, swing/BOS/CHoCH, OB, liquidity, PD, pattern)
2. Backtest ข้อมูล XAUUSD 15m และ 5m อย่างน้อย 2 ปี โดยรวม spread และ commission จริง
3. ทดสอบแยก 3 แบบ แล้วเทียบผล:
   - SMC อย่างเดียว
   - Pattern อย่างเดียว
   - SMC + Pattern
4. Optimize เฉพาะค่า `[TBD]` ด้วย walk-forward ห้าม optimize บนข้อมูลทั้งชุด
5. ตัวชี้วัด: win rate, profit factor, expectancy (R), max drawdown, จำนวนเทรดต่อเดือน
6. ตรวจว่า win rate ที่หนังสืออ้าง (55–90%) เกิดขึ้นจริงหรือไม่ ถือว่าเป็นคำอ้างจนกว่า backtest จะยืนยัน
7. Forward test บนบัญชี demo อย่างน้อย 1 เดือน ก่อนใช้บัญชีจริง

---

## 9. คำถามที่ยังเปิดอยู่

- ค่า swing length ของโครงสร้าง Swing และ Internal
- Sweep นับจากไส้ทะลุ หรือต้องปิดทะลุ
- สูตรคะแนนจริง และน้ำหนักของ PD
- ช่วงเวลาที่ใช้คำนวณ Market Profile
- นิยาม pip/point ของทองกับโบรกเกอร์ที่ใช้ (50 points = $0.50 หรือ $5.00)
- Kill Zone ต้องเลื่อนตาม DST หรือไม่
