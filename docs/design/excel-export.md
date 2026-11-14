# Thiết kế xuất Excel BOM (C2.4)

## 1. Mục tiêu và phạm vi

`export_bom_to_excel()` nhận `BomBuildResult` từ `core.bom_builder` và ghi một workbook `.xlsx`
gồm hai sheet:

1. `BOM`: bảng BOM đã gộp, metadata tủ/bản vẽ và trạng thái bản xuất.
2. `TruyNguyon`: từng contribution `ConfirmedDevice` để truy ngược nguồn CAD.

Module chỉ dùng dữ liệu trong bộ nhớ. Chưa có nút xuất trên PySide6, chưa có template in ấn,
chưa hỗ trợ `.xls`/`.csv`, chưa tra cứu Catalog và chưa lưu hồ sơ BOM.

## 2. API

```python
from panelbom.core.excel_exporter import export_bom_to_excel

result = export_bom_to_excel(
    bom,
    "output/bom.xlsx",
    drawing_info=drawing_revision,
    require_final=True,
)
```

- `bom`: `BomBuildResult`.
- `output_path`: `str | Path`, bắt buộc có đuôi `.xlsx` (không phân biệt hoa thường).
- `drawing_info`: `DrawingRevision | None`. Nếu có, ghi tên và SHA-256 vào sheet BOM.
- `require_final`: nếu `True` và `bom.is_final == False`, từ chối bằng `ValueError` trước khi tạo
  file.
- Kết quả `ExcelExportResult` gồm `path`, `lines_exported`, `total_quantity` (Decimal gốc) và
  `is_final`.

## 3. Bố cục sheet BOM

Header bảng ở dòng 7, dữ liệu từ dòng 8:

| Cột | Nội dung | Kiểu |
|---|---|---|
| A | STT | số |
| B | Mã hàng | text |
| C | Tên thiết bị | text |
| D | Thông số | text |
| E | Đơn vị | text |
| F | Số lượng | số |
| G | Căn cứ nguồn CAD | text |

Các dòng metadata:

- Dòng 1: `PanelBOM — Bảng BOM thiết bị`.
- Dòng 2: tên tủ. Một tủ ghi trực tiếp; nhiều tủ ghi `Nhiều tủ: A, B`.
- Dòng 3/4: tên bản vẽ và SHA-256, hoặc `Không cung cấp`.
- Dòng 5: `BẢN XÁC NHẬN` nếu final, `BẢN NHÁP — CÒN MỤC CHƯA XỬ LÝ` nếu còn PENDING.

Cột `Căn cứ nguồn CAD` tóm tắt TAG và handle theo thứ tự contribution, ví dụ
`Q1, Q2 (handles: A1, A2)`. Nếu thiếu TAG, cột chỉ ghi `handles: ...`.

## 4. Sheet truy nguyên

Header ở dòng 4, dữ liệu từ dòng 5. Mỗi contribution là một dòng:

| Cột | Nội dung |
|---|---|
| A | Mã hàng của dòng BOM tham chiếu |
| B | Handle CAD |
| C | Layer |
| D | Tọa độ WCS dạng `(X, Y, Z)` |
| E | Người rà soát |
| F | Căn cứ số lượng |

Sheet giữ thứ tự dòng BOM và thứ tự contribution. Tên sheet `TruyNguyon` theo đúng phiếu việc
C2.4. Trạng thái bản nháp/xác nhận cũng được ghi ở dòng 2 của sheet này.

## 5. Chống Formula Injection

Mọi giá trị văn bản đi qua `_text_cell()`:

```python
cell.value = value
cell.data_type = "s"
```

Cell được openpyxl ghi thành inline string (`t="inlineStr"`), kể cả khi chuỗi bắt đầu bằng
`=`, `+`, `-`, `@`, tab hoặc carriage return. Excel không nhận đó là công thức. Giá trị được giữ
nguyên; không thêm dấu nháy đơn vào nội dung.

Áp dụng cho mã hàng, tên, thông số, đơn vị, tên tủ, tên bản vẽ, layer, người rà soát, căn cứ số
lượng và tóm tắt nguồn. Handle CAD đã được model giới hạn là hex nhưng vẫn ghi qua cùng hàm text.

Lưu ý: XML 1.0 chuẩn hóa carriage return thành line feed khi đọc lại. Chuỗi vẫn là text an toàn;
giá trị CR gốc không giữ nguyên byte-for-byte.

## 6. Kiểu số lượng

- `STT` là số nguyên.
- `quantity` được đổi thành `int` nếu là số nguyên, ngược lại thành `float` để Excel có thể dùng
  `SUM()`.
- `number_format` hiển thị tối đa 15 chữ số thập phân, không làm tròn về ba chữ số.
- `ExcelExportResult.total_quantity` vẫn là tổng `Decimal` chính xác từ BOM, không lấy tổng từ
  cell Excel.
- Excel giới hạn độ chính xác số khoảng 15 chữ số; quantity cực lớn/phi thực bị từ chối rõ ràng.

## 7. Ghi file an toàn

- Kiểm tra đuôi `.xlsx`, thư mục cha tồn tại và đích không phải thư mục trước khi tạo workbook.
- Ghi workbook vào file tạm cùng thư mục bằng `tempfile.mkstemp()`.
- Chỉ sau khi ghi thành công mới `os.replace()` file tạm lên đích.
- Nếu tạo file tạm, ghi hoặc thay thế thất bại, file tạm được dọn; file đích cũ được giữ nguyên.
- Lỗi I/O được bọc trong `ExcelExportError` với đường dẫn và nguyên nhân gốc.
- File sinh ra được kiểm tra mở lại bằng `openpyxl.load_workbook()`.

## 8. Bản nháp và bản xác nhận

- Mặc định `require_final=False`: BOM còn PENDING vẫn xuất được nhưng hai sheet đều ghi rõ
  `BẢN NHÁP — CÒN MỤC CHƯA XỬ LÝ`.
- `require_final=True`: chỉ xuất khi `is_final=True`; nếu không, ném `ValueError` và không để lại
  file.
- `is_final` của C2.3 chỉ phụ thuộc `pending_count`; conflict mã hàng không tự chặn export ở
  C2.4. Quy tắc chặn theo conflict thuộc C3.3.

## 9. Giới hạn

- Chưa có UI, template in, định dạng nâng cao, `.xls`, `.csv`.
- Sheet BOM dùng hợp đồng cột của C2.4, chưa có cột tủ cho từng dòng khi xuất nhiều tủ trong một
  workbook. Nên lọc `build_bom(..., panel_id=...)` trước khi xuất nếu cần một tủ.
- Không kiểm tra `drawing_info` có khớp với mọi contribution; người gọi chịu trách nhiệm truyền
  đúng bản vẽ.
- Không tự chống trùng nguồn; thuộc C3.3.
- Không xuất danh sách conflict thành sheet riêng.
- CR trong text được XML chuẩn hóa thành LF khi mở lại.

## 10. Kiểm thử

- Unit: metadata, đủ dòng BOM, quantity numeric, text numeric-like, formula injection với
  `=`, `+`, `-`, `@`, tab, CR, draft/final, require_final, rỗng, provenance, đuôi file, thư mục
  thiếu/đích là thư mục, kiểu tham số, lỗi save/replace, mở lại không cảnh báo.
- Integration: DXF → vùng A → C2.1 → ReviewTableModel C2.2 → `build_bom` C2.3 →
  `export_bom_to_excel`; mở lại workbook và đối chiếu fixture, gồm bản nháp còn Q3 và bản final
  sau khi loại trừ Q3.
