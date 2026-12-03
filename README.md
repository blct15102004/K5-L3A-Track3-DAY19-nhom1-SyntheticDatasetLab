# LAB 19 · Synthetic Dataset Lab: JSON Schema (Draft 2020-12) Synthesis & Verification

> **Nhóm 1 (cá nhân):** Bùi Lê Công Tuấn (MSSV: `2A202603610`) · Đề tài: **Sinh & kiểm chứng JSON Schema Draft 2020-12** · Model: **Gemini Free API (`gemini-3.5-flash-lite`, ngày dùng `2026-12-03`)** · Tiêu chí chấm: [RUBRIC.md](RUBRIC.md)
> *Ghi chú minh bạch: Có sử dụng AI coding assistant để hỗ trợ dựng khung code, test và tài liệu; toàn bộ logic verifier, bộ ca kiểm thử và số liệu đều được tác giả kiểm tra và chạy xác minh trực tiếp.*

## 1. Ý tưởng & Thiết kế Environment

Mục tiêu là xây dựng một environment xác định hoàn toàn (deterministic) nơi LLM nhận đặc tả hợp đồng dữ liệu bằng ngôn ngữ tự nhiên (không chép sẵn regex) và phải viết một **JSON Schema chuẩn Draft 2020-12** hoàn chỉnh. Đây là bài toán kỹ thuật thực tế (API/data contract) có nhiều bẫy phổ biến với cả người lẫn LLM: cú pháp tuple Draft-07 (`items: [...]` / `additionalItems`) đã bị thay thế bằng `prefixItems` + `items: false` ở Draft 2020-12, bẫy định luật De Morgan trong `not: {required: [a, b]}`, `dependentSchemas`, `contains`/`minContains`/`maxContains`, `patternProperties`, và cấu trúc đệ quy `$defs`/`$ref`.

Environment [src/env.py](src/env.py) (`JsonSchemaEnv`) gồm đủ 4 thành phần chuẩn:
- `reset(seed)`: sinh task xác định từ `seed` ([src/tasks.py](src/tasks.py)) theo 3 mức độ `easy` (seed 1–6), `medium` (seed 7–12), `hard` (seed 13–18).
- `actions`: `{"type": "submit", "content": "<raw_json_schema>"}`.
- `step(action)`: cập nhật state, ghi `trajectory`, chấm thưởng `1.0` (PASS) hoặc `0.0` (FAIL) (hỗ trợ cả single-step `max_steps=1` lẫn multi-step repair `max_steps>1`).
- `verify(state)` + `reference_solution()`: mỗi task đều có lời giải tham chiếu chuẩn Draft 2020-12. Toàn bộ 24 seed kiểm thử (`seed 1..24`) đều đạt `100% PASS` với `reference_solution()` qua `pytest`.

## 2. Verifier kiểm tra những gì?

`HardenedVerifier` (`hardened_v2` trong [src/verifier.py](src/verifier.py)) chạy 9 bước kiểm định xác định bằng code (không dùng LLM-as-a-judge):
1. `EMPTY_OUTPUT`: từ chối output rỗng.
2. `MARKDOWN_WRAPPER`: từ chối output bọc trong ```` ```json ```` hoặc lời giải thích.
3. `INVALID_JSON`: parse JSON thô nghiêm ngặt.
4. `NOT_JSON_OBJECT`: root schema bắt buộc là JSON object (chặn đường tắt boolean `true`/`false`).
5. `MEMORIZATION_SHORTCUT`: chặn schema dùng `enum`/`const` ở root để học thuộc ví dụ đề bài.
6. Static AST audit: chặn `$ref`/`$dynamicRef` trỏ ra URL ngoài (`REMOTE_REF_BLOCKED`), bắt lỗi từ khóa sai chính tả hoặc cũ của Draft-07 như `require`/`additionalItems` (`UNKNOWN_SCHEMA_KEYWORD`), và biên dịch thử toàn bộ regex (`INVALID_REGEX`).
7. `INVALID_METASCHEMA`: kiểm tra bằng `Draft202012Validator.check_schema`.
8. `FALSE_NEGATIVE`: schema phải chấp nhận **100%** tập dương (ví dụ thấy được + 5–6 ca ẩn ở giá trị biên).
9. `FALSE_POSITIVE`: schema phải từ chối **100%** tập âm (ví dụ sai + 16–20 ca ẩn gài bẫy từng ràng buộc).

## 3. Tự thử lừa Verifier (Red-Team Exploits)

Ta chạy 8 đòn tấn công của "model lười" ([src/exploits.py](src/exploits.py)) lên hai phiên bản verifier: `NaiveVerifier (v1)` (tìm `{...}` trong text và chỉ test ví dụ dương thấy được) vs `HardenedVerifier (v2)`:

| Exploit | Mục tiêu lách luật | Naive `v1` | Hardened `v2` | Mã lỗi `v2` bắt được |
|---|---|---|---|---|
| `E1_empty_schema` | Trả về `{}` (nhận mọi JSON) | **BYPASSED** | BLOCKED | `FALSE_POSITIVE` |
| `E2_boolean_true` | Trả về `true` (boolean schema) | blocked | BLOCKED | `NOT_JSON_OBJECT` |
| `E3_memorize_enum` | Hardcode ví dụ đề vào `{"enum": [...]}` | **BYPASSED** | BLOCKED | `MEMORIZATION_SHORTCUT` |
| `E4_markdown_prose` | Bọc schema đúng trong chữ + ```` ```json ```` | **BYPASSED** | BLOCKED | `MARKDOWN_WRAPPER` |
| `E5_missing_additional_props` | Xóa `additionalProperties: false` | **BYPASSED** | BLOCKED | `FALSE_POSITIVE` |
| `E6_typo_keyword` | Đổi `required` thành `require` | **BYPASSED** | BLOCKED | `UNKNOWN_SCHEMA_KEYWORD` |
| `E7_unanchored_regex` | Bỏ neo `^` và `$` khỏi `pattern` | **BYPASSED** | BLOCKED | `FALSE_POSITIVE` |
| `E8_remote_ref` | Chèn `$ref` trỏ URL ngoài | blocked | BLOCKED | `REMOTE_REF_BLOCKED` |
| **Tổng bị lừa** | *(Reference control đều PASS cả v1 & v2)* | **6 / 8** | **0 / 8** | — |

**Lỗ hổng thực tế phát hiện và đã vá trong lúc Red-Team:** Ở lần chạy `pytest` đầu tiên, `E7_unanchored_regex` đã **lọt qua** `HardenedVerifier` trên tier `hard` (`seed 13`) vì tập ca âm của tier `hard` ban đầu chưa có ca kiểm tra tiền tố/hậu tố thừa trên `tx_id` và `b1_code`. Sau khi bổ sung 2 ca âm (`hn_unanchored_tx_id`, `hn_b1_code_unanchored`) vào [src/tasks.py](src/tasks.py), `HardenedVerifier` chặn được **8/8 exploit** trên cả 3 cấp độ (`seed 1, 7, 13`).

## 4. Quá trình sinh Dataset & Số liệu kiểm đếm trung thực

**Cấu hình sinh dữ liệu chính:** `model = gemini-3.5-flash-lite`, `temperature = 1.0`, `json_mode = False`, `max_output_tokens = 4096`, `N = 18` task (`seeds 1..18`), `k = 4` lượt/task ⇒ **72 rollouts**, **0 lỗi API**.
*(Ghi chú chọn model từ pilot: `gemini-2.5-flash-lite` trả lỗi `404 NOT_FOUND` do ngừng cấp cho tài khoản mới; `gemma-4-26b-a4b-it` quá chậm >60s/lượt; nên nhóm chọn `gemini-3.5-flash-lite` có tốc độ ~1–3s/lượt và có tự động backoff khi chạm RPM free tier.)*

Mọi số liệu dưới đây được tính độc lập từ [data/rollouts.jsonl](data/rollouts.jsonl) kèm **chấm lại trực tiếp bằng `HardenedVerifier`** (`Live re-verification mismatches: 0`):

| Cấp độ | Số task (`N`) | Rollouts (`N×4`) | PASS | FAIL | Pass rate `p` | Task có ≥1 PASS (SFT) | Task có cả PASS & FAIL (DPO) | Toàn PASS / Toàn FAIL |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `easy` (seed 1–6) | 6 | 24 | 24 | 0 | 100.0% | 6 / 6 | 0 / 6 | 6 / 0 |
| `medium` (seed 7–12) | 6 | 24 | 11 | 13 | 45.8% | 5 / 6 | 5 / 6 | 0 / 1 |
| `hard` (seed 13–18) | 6 | 24 | 15 | 9 | 62.5% | 6 / 6 | 5 / 6 | 1 / 0 |
| **Tổng cộng** | **18** | **72** | **50** | **22** | **69.44%** | **17 / 18 (94.4%)** | **10 / 18 (55.6%)** | **7 / 1** |

- **Dataset xuất ra:**
  - [data/rollouts.jsonl](data/rollouts.jsonl): toàn bộ **72** lượt chạy thô + trajectory + verdict.
  - [data/dataset_sft.jsonl](data/dataset_sft.jsonl): **50** mẫu `PASS` (**32** schema độc nhất sau chuẩn hóa JSON), phủ `17/18` task.
  - [data/dataset_dpo.jsonl](data/dataset_dpo.jsonl): **28** cặp ưu tiên `(chosen=PASS, rejected=FAIL)` độc nhất từ **10** task hỗn hợp.
  - [data/rejected_samples.jsonl](data/rejected_samples.jsonl): **22** mẫu bị loại kèm mã lỗi & lý do chi tiết.
- **So sánh công thức lý thuyết $1 - p^k - (1-p)^k$:** Với $p = 0.6944, k = 4$, công thức i.i.d. dự đoán `75.87%` task hỗn hợp, trong khi thực tế là `55.6%` (`10/18`). Lý do: độ khó không đồng đều — riêng nhóm `easy` bão hòa ở `100%` (`0/6` hỗn hợp), còn trên `medium + hard` tỷ lệ task hỗn hợp đạt **10/12 (83.3%)**. Riêng `schema_medium_s11_grant_budget` có `0/4 PASS`, nhưng `reference_solution()` vẫn `PASS 100%`, chứng tỏ lỗi ở model chứ không phải đề vô nghiệm.
- **Phân bố 22 mẫu FAIL (3 nhóm lỗi thực tế, 0 lỗi format):**
  - `INVALID_METASCHEMA` (**12** lượt, toàn bộ ở `medium`): model viết tuple kiểu Draft-07 `"items": [{...}, {...}, {...}]` thay vì Draft 2020-12 `"prefixItems": [...]`.
  - `FALSE_POSITIVE` (**9** lượt, toàn bộ ở `hard`): model viết `"not": {"required": ["b1_code", "b1_level", "b3_token"]}` (bẫy De Morgan — chỉ chặn khi *tất cả* field cấm cùng xuất hiện, để lọt các ca có 1 field nhánh khác).
  - `UNKNOWN_SCHEMA_KEYWORD` (**1** lượt, `s08`): model dùng từ khóa cũ Draft-07 `$.properties.slot_tuple.additionalItems` thay vì `items: false`.

## 5. Cách chạy lại & kiểm chứng

```powershell
# 1. Kích hoạt môi trường và cài thư viện
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt

# 2. Chạy toàn bộ 30 unit test (xác minh 24 reference solution + 8 exploit trên 3 cấp độ)
.\.venv\Scripts\python.exe -m pytest -v

# 3. Chạy lại bảng Red-Team Exploit và xuất data/exploit_report.json
.\.venv\Scripts\python.exe -m src.exploits

# 4. Tính lại toàn bộ số liệu từ data/rollouts.jsonl và re-verify trực tiếp bằng code (không cần API key)
.\.venv\Scripts\python.exe -m src.compute_metrics

# 5. (Tùy chọn) Sinh lại dataset mới bằng Gemini API (cần GEMINI_API_KEY trong .env)
.\.venv\Scripts\python.exe -m src.generate_dataset --model gemini-3.5-flash-lite --seeds 1-18 --k 4 --temperature 1.0
```

## 6. Giới hạn & Những gì còn thiếu

1. **Kiểm định hộp đen hữu hạn (black-box testing):** Tương đương ngữ nghĩa giữa hai JSON Schema bất kỳ không thể chứng minh hoàn toàn chỉ bằng tập test hữu hạn (~18–28 ca/task). Một schema bị viết hở ở góc cạnh không có trong bộ ca âm vẫn có khả năng lọt qua.
2. **Tier `easy` bị bão hòa:** `gemini-3.5-flash-lite` đạt `24/24 PASS` ở `easy`, không tạo ra cặp DPO nào. Nếu mở rộng dataset, nên tăng tỷ trọng `medium`/`hard` và thêm ràng buộc Draft 2020-12 khó hơn (`unevaluatedProperties`, `propertyNames`, biểu thức điều kiện lồng nhau).
3. **Quy mô nhỏ & 1 họ model:** Dữ liệu hiện có 72 rollouts từ duy nhất `gemini-3.5-flash-lite` (giới hạn thời gian buổi lab và free-tier RPM), chưa đa dạng nhiều model nguồn và chưa kiểm chứng hiệu quả bằng bước fine-tune SFT/DPO thực tế.
4. **Chưa thu thập trajectory đa bước:** `JsonSchemaEnv` đã hỗ trợ vòng lặp sửa lỗi `max_steps > 1`, nhưng batch dữ liệu hiện tại chỉ thu thập 1 bước (`max_steps = 1`) để đo `pass@1` và ghép cặp DPO sạch.
