# บอท ThaiWater: ระดับน้ำ -> คิวรออนุมัติ

บอทดึงระดับน้ำจาก ThaiWater (สสน.) แล้วส่งเข้าตาราง `alerts` ด้วยสถานะ `pending` เท่านั้น
คนต้องกดอนุมัติในหน้าแอดมินก่อนจึงขึ้นเว็บ

## กติกาที่ใช้ (ค่าเริ่มต้น ปรับได้ที่หัวไฟล์ thaiwater_waterlevel.py)
- น้ำสูงกว่าตลิ่ง หรือ situation_level = 5 -> "เสี่ยงภัยสูง" (high)
- ต่ำกว่าตลิ่งไม่เกิน 0.5 ม. -> "เฝ้าระวัง" (watch)
- นอกนั้นไม่ส่ง / ข้ามข้อมูลที่เก่ากว่า 12 ชั่วโมง / สูงสุด 60 รายการต่อรอบ
- รหัสกันซ้ำ: สถานี + ระดับ + วันที่ (หนึ่งสถานีเข้าคิวได้ไม่เกินวันละหนึ่งครั้งต่อระดับ)

## ทดสอบในเครื่อง (ไม่เขียนฐานข้อมูล)
    python thaiwater_waterlevel.py --file sample_waterlevel.json --dry-run
    python thaiwater_waterlevel.py --dry-run

## ติดตั้งบน GitHub Actions
1. สร้าง repository แบบ **Private** แล้วอัปโหลดไฟล์ทั้งหมดในโฟลเดอร์นี้ (รวม .github/)
2. Settings > Secrets and variables > Actions > New repository secret สร้าง 2 ตัว
   - `SUPABASE_URL` = Project URL ของ Supabase
   - `SUPABASE_SECRET_KEY` = คีย์ secret (sb_secret_...) จากหน้า API Keys  **ห้ามส่งให้ใคร ห้ามใส่ในไฟล์**
3. แท็บ Actions > "ThaiWater water-level bot" > Run workflow
4. ตรวจตาราง bot_runs ใน Supabase และการ์ด "รายการรออนุมัติ" ในหน้าแอดมิน

## ข้อจำกัดที่ต้องรู้
- ยังไม่มีการหมดอายุของรายการที่อนุมัติแล้ว (ต้องเพิ่มก่อนใช้งานจริง)
- ความหมายของ situation_level และคุณภาพข้อมูลระดับตลิ่งของแต่ละสถานีต้องให้ผู้รู้ตรวจ
- ตรวจเงื่อนไขการใช้ข้อมูลของ ThaiWater ก่อนเปิดใช้อัตโนมัติ
