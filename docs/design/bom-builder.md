# Thiết kế bộ lập BOM (C2.3)

## 1. Mục tiêu và phạm vi

`build_bom()` tổng hợp các mục đã xác nhận trong tầng `core` thành các dòng BOM có thể truy
ngược nguồn. Module chỉ dùng dữ liệu đã có trong bộ nhớ; chưa xuất Excel, chưa có nút trên giao
diện, chưa tra cứu Catalog và chưa lưu hồ sơ.

## 2. Đầu vào

- `items`: iterable gồm `DeviceCandidate`, `ConfirmedDevice` hoặc `ExcludedDevice`.
- `panel_id`: tùy chọn, chỉ lập BOM cho một tủ. Khi có filter, mọi thống kê
  `pending_count`/`excluded_count` cũng chỉ tính trong tủ đó.
- Đầu vào sai kiểu bị từ chối bằng `TypeError`; `panel_id` rỗng bị từ chối bằng `ValueError`.
- Hàm không sửa các snapshot rà soát hoặc `SourceReference`.

## 3. Quy tắc gộp

Chỉ `ConfirmedDevice` đóng góp số lượng. Khóa gộp là toàn bộ tuple:

```text
(panel_id, product_code, specification, unit, name)
```

Vì vậy không gộp các mục khác tủ, mã hàng, thông số, đơn vị hoặc tên thiết bị. Mỗi dòng giữ
`contributions` là tuple các `ConfirmedDevice` theo thứ tự xuất hiện trong đầu vào.

`BomLine.quantity` bằng tổng `Decimal` chính xác của
`contribution.candidate.details.quantity`; không đổi sang `float` và không làm tròn.
`BomLine` kiểm tra lại rằng mọi contribution cùng khóa, cùng tủ và tổng số lượng khớp với
`quantity`, nên không thể tạo một dòng BOM không nhất quán bằng tay.

Các dòng được giữ theo thứ tự lần xuất hiện đầu tiên của khóa trong đầu vào. Đây là thứ tự ổn
định, phản ánh trình tự rà soát; khi cần sắp xếp cho Excel, bước xuất có thể sắp xếp lại mà không
làm mất `contributions`.

## 4. Trạng thái rà soát và `is_final`

- `DeviceCandidate` (`PENDING`): tăng `pending_count`, không tạo dòng, không cộng số lượng.
- `ExcludedDevice`: tăng `excluded_count`, không tạo dòng, không cộng số lượng.
- `ConfirmedDevice`: tạo/cộng dòng BOM.
- `is_final = (pending_count == 0)`. Danh sách rỗng hoặc chỉ có `CONFIRMED`/`EXCLUDED` là final.
- Mục `EXCLUDED` không chặn final và không làm tăng số lượng.

`total_items` là số contribution đã gộp (số mục `ConfirmedDevice`), không phải tổng số lượng
thiết bị. Tổng số lượng chính xác theo `Decimal` được cung cấp qua `total_quantity`.

## 5. Phát hiện xung đột mã hàng

Sau khi gộp theo khóa đầy đủ, module kiểm tra từng cặp `(panel_id, product_code)` ở các mục đã
xác nhận:

- Nếu cùng `product_code` trong cùng tủ nhưng khác `specification`, `unit` hoặc `name`, các mục
  vẫn được tách thành các dòng riêng và một thông báo được thêm vào `conflicts`.
- Thông báo chứa tủ, mã hàng, số biến thể, mô tả từng biến thể và handle nguồn để truy vết.
- Cùng mã hàng ở hai tủ khác nhau không phải xung đột.
- `conflicts` hiện không tự đổi `is_final`; theo C2.3, final chỉ phụ thuộc còn `PENDING`. Quy tắc
  chặn xác nhận khi có xung đột thuộc phạm vi C3.3.

## 6. Kết quả

`BomBuildResult` là dataclass bất biến:

- `lines`: các `BomLine` theo thứ tự xuất hiện đầu tiên.
- `total_items`: số contribution đã gộp.
- `total_quantity`: property tổng `Decimal` của các dòng.
- `is_final`: không còn `PENDING` trong phạm vi.
- `pending_count`, `excluded_count`: số mục theo trạng thái trong phạm vi.
- `conflicts`: tuple thông báo xung đột, sắp xếp theo `(panel_id, product_code)`.

Kết quả kiểm tra tính nhất quán: `total_items` phải bằng số contribution và `is_final` phải khớp
với `pending_count == 0`.

## 7. Đối chiếu fixture

Với vùng A của `synthetic_panel_v1.dxf`, xác nhận `Q0`, `Q1`, `Q2`, `B0` và để `Q3` pending:

- `DEMO-MCCB-100`: `1` (Q0)
- `DEMO-MCB-16`: `2` (Q1 + Q2)
- `DEMO-MCCB-50`: `1` (B0)
- `pending_count = 1`, `is_final = False`, `total_items = 4`.

Nếu Q3 bị loại trừ, BOM vẫn ba dòng và `is_final = True`. Nếu Q3 được sửa mã hàng/thông số rồi
xác nhận, Q3 tham gia dòng `DEMO-MCB-16` và tổng thành `3`, `is_final = True`.

## 8. Kiểm thử

- Unit test: danh sách rỗng, một mục, gộp nhiều mục, khác từng trường khóa, xung đột mã hàng,
  pending/excluded, filter tủ, `Decimal` chính xác, lỗi kiểu và invariant dataclass.
- Integration test: đọc DXF → lọc vùng A → trích xuất ứng viên → `ReviewTableModel` xác nhận/
  loại trừ/sửa → `build_bom`, đối chiếu `manual_review_scenario`.
- Chạy offscreen vì nhánh C2.2 dùng Qt model; `bom_builder.py` không import Qt.

## 9. Giới hạn

- Không tự phát hiện hoặc gộp hai bản ghi trùng cùng nguồn; kiểm tra trùng thuộc C3.3.
- Không quy đổi đơn vị, không làm tròn số lượng, không kiểm tra Catalog hoặc giá.
- Không sắp xếp theo mã hàng; giữ thứ tự rà soát ổn định. Bước xuất Excel có thể sắp xếp riêng.
- Không sửa UI, không xuất file Excel và không lưu BOM ra JSON.
