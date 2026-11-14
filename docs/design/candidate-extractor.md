# Trích xuất ứng viên thiết bị C2.1

`extract_candidates(selection)` chuyển các nguồn CAD đã lọc vùng thành ứng viên thiết bị
`DeviceCandidate` ở trạng thái `PENDING`. Đây là bước nhận dạng theo một mẫu block đã biết, không
phải xác nhận thiết bị, lập BOM hay tra cứu Catalog.

## Hợp đồng đầu vào

- Đầu vào là `RegionSelection` do `core.region_filter.select_region()` tạo từ cùng một
  `DxfReadResult`.
- Hàm gọi `selection.support.require_no_blockers()` trước khi đọc bất kỳ nguồn nào. Chỉ cần một
  `ReadIssue` còn hiệu lực thì `ImportBlockedError` được ném ra và không có ứng viên nào được tạo,
  kể cả khi vùng chọn rỗng.
- Đầu vào sai kiểu bị từ chối bằng `TypeError`. Nguồn trong selection phải là `SourceReference`.
- Hàm không sửa selection, `SourceReference`, `RawAttribute` hay bất kỳ giá trị CAD gốc nào.

## Mẫu block đã biết

Một nguồn chỉ được chuyển thành ứng viên khi đồng thời:

1. Là `CadEntityType.INSERT`.
2. Có đủ sáu tag thuộc tính: `TAG`, `DEVICE`, `POLES`, `RATING`, `CODE`, `UNIT`.
3. Không có tag nào trong sáu tag trên bị lặp.

Tag được so khớp sau khi bỏ khoảng trắng đầu/cuối và chuyển thành chữ hoa. Tag bổ sung ngoài sáu
tag trên được phép và không ảnh hưởng kết quả. Tên block không phải điều kiện nhận diện trong C2.1;
mẫu được nhận diện bằng bộ thuộc tính, không bằng tên block của fixture.

Thiếu tag hoặc lặp tag là lỗi cấu trúc của mẫu, nên nguồn được đưa vào `ignored_sources` với lý do
cụ thể. Ngược lại, tag có mặt nhưng giá trị rỗng vẫn là ứng viên hợp lệ và được giữ ở trạng thái
`PENDING` để người dùng bổ sung.

`TEXT` và `MTEXT` không bao giờ được phân tích thành thiết bị, dù nội dung chứa `MCCB`, `MCB`,
`công tơ`, `kWh` hoặc từ khóa tương tự. Chúng luôn nằm trong `ignored_sources` kèm lý do.

## Ánh xạ sang `DeviceDetails`

| Nguồn CAD | Trường thực tế trong `models.py` | Quy tắc |
|---|---|---|
| `DEVICE` | `name` | Bỏ khoảng trắng đầu/cuối; giữ nguyên phần chữ bên trong |
| `CODE` | `product_code` | Bỏ khoảng trắng; rỗng thành `""` |
| `POLES` + `RATING` | `specification` | Chỉ ghép khi `RATING` có giá trị; rỗng thành `""` |
| `UNIT` | `unit` | Bỏ khoảng trắng; rỗng thành `""` |
| một lần chèn `INSERT` | `quantity` | Luôn `Decimal("1")` |
| `TAG` | không có trường riêng | Dùng để kiểm tra mẫu; giá trị gốc vẫn nằm trong `source.attributes` |

Phiếu C2.1 dùng tên khái niệm `item_name` và `part_number`; mô hình hiện tại đặt tên tương ứng là
`name` và `product_code`. Các trường văn bản của `DeviceDetails` không nhận `None`: trường thiếu
được biểu diễn bằng chuỗi rỗng và xuất hiện trong `details.missing_fields`. Vì vậy Q3 thiếu
`RATING`/`CODE` có `specification == ""`, `product_code == ""`, và `confirm(...)` bị từ chối cho
đến khi người dùng bổ sung dữ liệu.

Nếu `RATING` rỗng thì `POLES` không được dùng thay thế. `POLES` một mình không đủ mô tả thông số và
không được phép vượt qua điều kiện xác nhận.

## Kết quả

`CandidateExtractionResult` là dataclass bất biến, giữ thứ tự nguồn trong selection:

- `candidates`: các `DeviceCandidate` đã tạo.
- `ignored_sources`: các `IgnoredSource`, mỗi phần tử giữ `source` gốc và `reason` không rỗng.

`DeviceCandidate` kế thừa đúng `panel_id` và `source_role` từ vùng, giữ nguyên đối tượng
`SourceReference`, và luôn có `status is ReviewStatus.PENDING`. `candidate_id` có dạng
`f"{panel_id}:{source.handle}"`; handle đã được mô hình chuẩn hóa chữ hoa. Với phạm vi đọc hiện tại,
handle là duy nhất trong một bản vẽ nên định danh ổn định trong một vùng.

Ví dụ:

```python
from panelbom.core.candidate_extractor import extract_candidates

result = extract_candidates(selection)
for candidate in result.candidates:
    print(candidate.candidate_id, candidate.details.missing_fields)
for ignored in result.ignored_sources:
    print(ignored.source.entity_type, ignored.reason)
```

## Đối chiếu fixture

`tests/fixtures/dxf/synthetic_panel_v1.dxf` qua bộ đọc, lọc vùng và trích xuất cho kết quả:

- Vùng A chỉ lấy layer `DEMO_PRIMARY_A`: 5 ứng viên `Q0`, `Q1`, `Q2`, `Q3`, `B0`; không có nguồn
  bị bỏ qua.
- Q3 giữ `PENDING`, thiếu `product_code` và `specification`; không thể xác nhận.
- Vùng B: 1 ứng viên `Q1` với thông số `2P 20A`.
- Vùng A_COMPARISON: 1 ứng viên `Q0` với vai trò `COMPARISON`; không thể xác nhận đóng góp BOM.
- Toàn bản vẽ: 8 ứng viên từ 8 `INSERT`; 4 `TEXT` và 1 `MTEXT` bị bỏ qua có lý do, không nguồn chữ
  nào trở thành thiết bị.

## Giới hạn

- Không đọc hoặc suy đoán từ chữ tự do, dynamic block, block lồng, MINSERT hay Xref.
- Không hỗ trợ nhiều mẫu block cấu hình được; C2.1 chỉ nhận đúng bộ sáu tag ở trên.
- Không tra cứu Catalog, không gộp dòng, không xuất Excel và không có UI.
- Không xác nhận thiết bị, không kiểm tra trùng ứng viên giữa nhiều vùng/hồ sơ và không thay đổi
  `source_role`.
- `require_no_blockers()` là điều kiện nhập, không phải chứng nhận dữ liệu điện đúng.
