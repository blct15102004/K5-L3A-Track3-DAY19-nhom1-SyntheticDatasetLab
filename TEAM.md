# Team

LAB 19 · Dataset từ environment của bạn. Nhóm 1–3 người · 105 phút trong buổi · nộp 12:45–13:00.

Hai phần: **environment** (task + verifier) và **dataset** (sinh → chấm → lọc). Nộp ba thứ: code, dataset, README một trang. Cách chấm: [RUBRIC.md](RUBRIC.md).

## Thông tin nhóm

- Tên nhóm (`TenNhom`, không dấu, không khoảng trắng): `nhom1`
- Lớp: `L3A`
- Nơi nộp (repo, notebook hoặc thư mục; hình thức tự do, miễn người khác mở ra và hiểu được): `https://github.com/blct15102004/K5-L3A-Track3-DAY19-nhom1-SyntheticDatasetLab`
- Task nhóm chọn: Sinh và kiểm chứng JSON Schema (Draft 2020-12) từ đặc tả ngôn ngữ tự nhiên

## Thành viên

Họ tên đầy đủ và MSSV của mọi thành viên. Nhóm một người chỉ điền dòng 1; nhóm hai người để trống dòng 3.

Vai do nhóm tự chia theo hai phần của lab:

- **Environment:** task, `reset` / action / `step`, chỗ model làm việc.
- **Verifier:** code trả PASS hoặc FAIL kèm lý do, và một ca đã thử lừa verifier (kết quả, và cách vá nếu lách được).
- **Dataset và README:** số lượt sinh, số giữ, vài mẫu bị loại kèm lý do, giới hạn còn thiếu.

| STT | Họ và tên | MSSV | Vai |
| --: | --------- | ---- | --- |
|   1 | Bùi Lê Công Tuấn | 2A202603610 | Environment, Verifier, Dataset và README (làm cá nhân) |
|   2 |           |      |     |
|   3 |           |      |     |

## Cá nhân

Mỗi thành viên tự viết một mục bên dưới (chép mẫu, đổi tiêu đề thành họ tên không dấu và MSSV, ví dụ `## NguyenVanAn-20241234`).

## BuiLeCongTuan-2A202603610

### Phần việc phụ trách

Phụ trách toàn bộ cả Phần 1 (Environment & Verifier: `src/tasks.py`, `src/env.py`, `src/verifier.py`, `src/exploits.py`, `tests/test_env_and_verifier.py`) và Phần 2 (Pipeline sinh/lọc dataset, kiểm đếm số liệu & báo cáo: `src/generate_dataset.py`, `src/compute_metrics.py`, `data/`, `README.md`).

### Đóng góp cụ thể

- **Task & Environment:** Xây dựng bộ sinh task xác định theo `seed` (3 cấp độ `easy`/`medium`/`hard`, gồm tuple Draft 2020-12 `prefixItems`+`items: false`, `dependentSchemas`, union 3 nhánh loại trừ lẫn nhau, `contains`/`minContains`/`maxContains`, `patternProperties`, đệ quy `$defs`/`$ref`) kèm `reference_solution()` đạt `24/24` seed PASS.
- **Verifier & Red-Team:** Xây dựng `HardenedVerifier` (`hardened_v2`) 9 lớp kiểm định xác định (chặn markdown wrapper, boolean schema `true`/`false`, root `enum`/`const` memorization, remote `$ref`, từ khóa sai/Draft-07, regex lỗi và full positive/negative matrix). Chạy 8 đòn Red-Team exploit: `NaiveVerifier (v1)` bị lừa `6/8`, `HardenedVerifier (v2)` chặn `8/8` (đã phát hiện và vá lỗ hổng `E7_unanchored_regex` trên tier `hard` bằng cách bổ sung ca âm `hn_unanchored_tx_id`, `hn_b1_code_unanchored`).
- **Dataset:** Dùng `gemini-3.5-flash-lite` (ngày `2026-12-03`, `temperature=1.0`, `N=18` task, `k=4` lượt/task) sinh **72** rollouts (`0` lỗi API), giữ **50** mẫu `PASS` (**32** schema độc nhất cho SFT), ghép **28** cặp DPO từ **10/18** task hỗn hợp, và lưu **22** mẫu `FAIL` kèm lý do (`INVALID_METASCHEMA`: 12, `FALSE_POSITIVE`: 9, `UNKNOWN_SCHEMA_KEYWORD`: 1).
- **AI coding assistant:** Có sử dụng AI coding assistant để hỗ trợ dựng khung code, test và tài liệu (đã ghi rõ trong mục này và trong `README.md`); toàn bộ logic verifier, bộ ca kiểm thử và số liệu đều được tác giả kiểm tra và chạy xác minh trực tiếp.

### Bằng chứng

- **Files:** `src/tasks.py`, `src/env.py`, `src/verifier.py`, `src/exploits.py`, `src/generate_dataset.py`, `src/compute_metrics.py`, `tests/test_env_and_verifier.py`, `data/rollouts.jsonl`, `data/dataset_sft.jsonl`, `data/dataset_dpo.jsonl`, `data/rejected_samples.jsonl`, `data/metrics_summary.json`, `data/exploit_report.json`, `README.md`.
- **Commits:** `2931bc9`, `50d88b7`.
- **Lệnh kiểm chứng & tính lại toàn bộ số liệu:**
  - `.\.venv\Scripts\python.exe -m pytest -v` (`30 passed`)
  - `.\.venv\Scripts\python.exe -m src.exploits` (`Naive v1 bypassed: 6/8 | Hardened v2 bypassed: 0/8`)
  - `.\.venv\Scripts\python.exe -m src.compute_metrics` (`72 rollouts: 50 PASS / 22 FAIL`, `Live re-verification mismatches: 0`)
