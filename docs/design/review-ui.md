# Thiết kế giao diện rà soát tối thiểu (C2.2)

## 1. Mục tiêu và phạm vi

Trang rà soát cho phép người dùng xem các ứng viên thiết bị đã trích xuất từ CAD, đối chiếu
nguồn gốc, sửa thông tin/số lượng và ghi nhận quyết định xác nhận hoặc loại trừ. Trang chỉ làm
việc với dữ liệu trong bộ nhớ; chưa đọc/mở hồ sơ, chưa lập BOM, chưa xuất Excel, chưa tra cứu
Catalog và chưa vẽ hình học CAD.

## 2. Luồng dữ liệu

```text
DxfReadResult + PanelRegion
        │
        ▼
select_region() ──> RegionSelection
        │
        ▼
extract_candidates() ──> tuple[DeviceCandidate]
        │
        ▼
MainWindow.load_candidates() / ReviewPage.load_candidates()
        │
        ▼
ReviewTableModel._items  (DeviceCandidate | ConfirmedDevice | ExcludedDevice)
        │
        ├── dòng đang chọn ──> ReviewPage ──> SourceView
        └── thao tác sửa/xác nhận/loại trừ ──> snapshot mới
```

`ReviewTableModel` giữ danh sách snapshot bất biến. Mọi thao tác nghiệp vụ tạo đối tượng mới
từ `core.models` thay vì sửa tại chỗ. Model phát `dataChanged` cho dòng bị đổi và `statsChanged`
để trang cập nhật thống kê. Lỗi nhập liệu được phát qua `operationRejected` và hiển thị inline,
không dùng hộp thoại chặn để bảo đảm kiểm thử offscreen không bị treo.

## 3. Bảng rà soát

| Cột | Nguồn dữ liệu | Chế độ |
|---|---|---|
| `TAG` | Thuộc tính `TAG` trong `SourceReference.attributes` | Chỉ đọc |
| `Handle` | `SourceReference.handle` | Chỉ đọc |
| `Tên thiết bị` | `DeviceDetails.name` | Sửa khi `PENDING` |
| `Mã hàng` | `DeviceDetails.product_code` | Sửa khi `PENDING` |
| `Thông số` | `DeviceDetails.specification` | Sửa khi `PENDING` |
| `Đơn vị` | `DeviceDetails.unit` | Sửa khi `PENDING` |
| `Số lượng` | `DeviceDetails.quantity` | Sửa khi `PENDING`; phải là `Decimal` hữu hạn dương |
| `Trạng thái` | `PENDING`, `CONFIRMED`, `EXCLUDED` | Chỉ đọc |
| `Vai trò nguồn` | `PRIMARY`, `COMPARISON` | Chỉ đọc |

Số lượng được hiển thị dạng thập phân gọn (`Decimal("1.50")` thành `1.5`) và nhập lại bằng
`Decimal`. Chuỗi rỗng, chữ, `0`, số âm, `NaN` và `Infinity` bị từ chối, giá trị cũ được giữ
nguyên. Các trường text được cắt khoảng trắng đầu/cuối; cho phép để trống để người dùng bổ sung
sau, nhưng không thể xác nhận khi còn thiếu.

`ReviewCounts` trả về `total`, `pending`, `confirmed`, `excluded` và `missing_fields`.
`missing_fields` chỉ đếm các mục còn `PENDING` đang thiếu trường, vì mục đã xác nhận không thể
thiếu và mục đã loại trừ không cần xử lý tiếp.

## 4. Quy tắc chuyển trạng thái

| Từ | Thao tác | Đến | Điều kiện |
|---|---|---|---|
| `PENDING` | `setData` / `revise_item` | `PENDING` | Dòng hợp lệ, trường được sửa, số lượng hợp lệ |
| `PENDING` | `confirm_item` | `CONFIRMED` | Vai trò `PRIMARY`, đủ trường bắt buộc, có người rà soát và căn cứ số lượng |
| Bất kỳ | `exclude_item` | `EXCLUDED` | Có người thực hiện và lý do loại trừ |
| `CONFIRMED` / `EXCLUDED` | `revise_item` / `reset_item` | `PENDING` | Tạo snapshot mới, giữ nguyên nguồn và `candidate_id` |
| `CONFIRMED` / `EXCLUDED` | `setData` trực tiếp | Không đổi | Bị từ chối; phải chuyển về `PENDING` trước |

`confirm_item` kiểm tra lại cả vai trò nguồn, trường thiếu, người rà soát và căn cứ số lượng
trước khi gọi `DeviceCandidate.confirm()`. Mục `COMPARISON` bị chặn vì chỉ là nguồn đối chiếu,
không tạo đóng góp xác nhận cho BOM. Thông báo thiếu trường dùng tên tiếng Việt của các trường
`name`, `product_code`, `specification`, `unit`, `quantity`.

Nút **Chuyển về chờ rà soát** gọi `reset_item`, đưa mục đã xác nhận hoặc đã loại trừ về
`PENDING` để mở lại chế độ sửa. Thao tác loại trừ hiện chấp nhận mọi trạng thái và thay snapshot
hiện tại bằng `ExcludedDevice` dựng từ candidate gốc, phục vụ trường hợp phát hiện sai sót sau
khi đã xác nhận.

## 5. Khu vực nguồn CAD

`SourceView` hiển thị:

- tên bản vẽ và 12 ký tự đầu của SHA-256;
- handle;
- layer;
- tọa độ WCS `(X, Y, Z)`;
- tên block;
- bảng chỉ đọc gồm toàn bộ cặp `Tag` / `Text gốc`, giữ nguyên thứ tự và giá trị rỗng.

Widget lấy dữ liệu từ `candidate.source`, kể cả khi mục đã `CONFIRMED` hoặc `EXCLUDED`; do đó
quyết định rà soát vẫn truy ngược được về nguồn CAD ban đầu.

## 6. Thành phần giao diện

- `ReviewPage`: tiêu đề, dòng thống kê, `QTableView`, `SourceView`, nhóm nhập người rà soát /
  căn cứ số lượng / lý do loại trừ, ba nút thao tác và nhãn thông báo inline.
- `MainWindow`: đặt `ReviewPage` làm central widget và cung cấp `load_candidates()` để nạp dữ
  liệu từ luồng đọc DXF hoặc kiểm thử.
- `style.qss`: bổ sung style cho bảng, tiêu đề, nhóm thao tác và trạng thái thông báo.

## 7. Kiểm thử

- Unit test `tests/unit/test_review_table_model.py`: hình dạng bảng, header, dữ liệu, flags,
  sửa hợp lệ, số lượng không hợp lệ, chặn `COMPARISON`, chặn thiếu trường, xác nhận, loại trừ,
  chuyển `CONFIRMED`/`EXCLUDED` về `PENDING`, thống kê.
- Integration test `tests/integration/test_review_page.py`: nạp ứng viên thật từ fixture DXF,
  chọn dòng, kiểm tra nguồn, sửa ô, bấm nút xác nhận/loại trừ/chuyển trạng thái và kiểm tra
  `MainWindow`.
- `tests/conftest.py` đặt `QT_QPA_PLATFORM=offscreen` mặc định để test không mở cửa sổ desktop.
- Kiểm thử khởi động trong `tests/integration/test_startup.py` được cập nhật để xác nhận
  `MainWindow` chứa `ReviewPage` thay vì nhãn chào mừng cũ.

## 8. Giới hạn và việc chưa làm

- Chưa có nút nhập DXF/chọn vùng trên giao diện; dữ liệu được nạp qua API của `MainWindow`
  hoặc `ReviewPage`.
- Chưa lưu người rà soát, căn cứ, lý do hoặc trạng thái ra đĩa; đóng ứng dụng sẽ mất phiên.
- Chưa gộp BOM, xuất Excel, tra cứu Catalog, kiểm tra trùng thiết bị hoặc xem hình học CAD.
- Bảng chưa có sắp xếp/lọc/tìm kiếm; mỗi lần chỉ thao tác trên một dòng đang chọn.
- Số lượng chưa quy đổi đơn vị; đơn vị chỉ là text do người dùng sửa.
- `missing_fields` chỉ phản ánh mục `PENDING`; mục bị loại trừ không còn được tính là cần xử lý.
