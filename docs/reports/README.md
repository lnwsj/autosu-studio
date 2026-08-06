# Evidence reports

หนึ่ง run ต้องอยู่ใต้ `<task_slug>_<YYYYMMDD_HHMMSS>/` และมีอย่างน้อย:

```text
report.md
report.html
summary.json
test_matrix.json
screenshots/<pair_id>__01_open_page.png ... __05_audio_ready_or_error.png
api/<pair_id>__request.json
api/<pair_id>__response.json
api/<pair_id>__timing.json
pairs/<pair_id>__binding.json
logs/*.log
```

PASS ได้เมื่อ completeness/consistency 100%, checks passed ทั้งหมด, critical errors 0,
secret scan ผ่าน และไฟล์ที่อ้างมีอยู่จริง หาก pair ใดไม่ครบให้ FAIL ทั้ง testcase
