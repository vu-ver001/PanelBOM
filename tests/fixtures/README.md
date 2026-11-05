# Dữ liệu tổng hợp C0.4

`dxf/synthetic_panel_v1.dxf` được tạo mới bằng `scripts/generate_sample_dxf.py`, không đọc hoặc sao chép hồ sơ công ty. Ký hiệu là hình chữ nhật thử nghiệm; thông số và mã DEMO chỉ là nhãn dữ liệu, không phải thiết kế điện được duyệt.

`expected/synthetic_panel_v1.json` là đáp án viết riêng theo kịch bản, không được tự sinh từ kết quả bộ đọc. Không sửa đáp án chỉ để khớp một bộ đọc sai. Khi đổi kịch bản, cập nhật nguồn sinh, fixture, đáp án và audit tương ứng.

## Kịch bản

- A: vùng `(0, 0)–(100, 80)`, nguồn thống kê, layer DEMO_PRIMARY_A.
- B: vùng `(200, 0)–(300, 80)`, tủ khác, có TAG Q1 trùng A nhưng thông số khác.
- A_COMPARISON: vùng `(0, 100)–(100, 180)`, nguồn đối chiếu A; Q0 tại đây không làm tăng số lượng.
- Chọn theo điểm chèn INSERT trong hệ XY thế giới, lấy cả điểm trên cạnh. Đây là quy ước của bộ mẫu; chưa áp dụng cho mọi bản vẽ.
- B0 ở x=0 phải được lấy; OUT ở x=-1 phải bị loại, kể cả hình học block có phần cắt qua khung A.
- A có 5 lần chèn trong vùng. Q3 thiếu RATING và CODE, giữ chờ kiểm tra. Chỉ trong kịch bản giả định người dùng xác nhận Q0/Q1/Q2/B0 mới có 4 đóng góp, gộp thành 3 mã hàng với số lượng 1/2/1.
- Khi Q3 chưa xử lý, không coi kết quả là BOM xác nhận cuối. JSON lưu điều kiện này cho các test nghiệp vụ tương lai.
- Tiêu đề chứa MCCB/MCB/công tơ và chữ kWh riêng lẻ không đủ căn cứ tạo thiết bị. Có Unicode tiếng Việt và MTEXT chứa `=SUM(1,2)` để thử giữ nguồn và xuất chữ an toàn về sau.

Tổng Modelspace: 8 INSERT, 4 TEXT, 1 MTEXT và 3 khung LWPOLYLINE. Mỗi INSERT có 6 ATTRIB. ATTDEF và hình bên trong block không phải các thiết bị riêng.

## Tạo lại và kiểm tra

Từ gốc repository, xuất sang một đường dẫn mới, ví dụ:

```powershell
.\.venv\Scripts\python.exe scripts/generate_sample_dxf.py --output tests/fixtures/dxf/synthetic_panel_v1_regenerated.dxf
.\.venv\Scripts\python.exe -m pytest -q tests/integration/test_synthetic_fixture.py
```

Công cụ từ chối ghi đè file có sẵn. Lệnh kiểm thử tự tạo bản mới trong thư mục tạm để so với đáp án, đồng thời kiểm tra fixture đã lưu. Bản tạo thủ công trong ví dụ không tự được bộ test thu thập; cần đọc/so sánh riêng trước khi thay fixture chính.

Handle, GUID và thời gian tạo có thể đổi khi sinh lại; test so nội dung/ngữ nghĩa theo cặp layer/TAG và tọa độ, không đòi byte giống nhau. Đây là quy ước nhận diện riêng của mẫu, không phải định danh nguồn đủ cho block lồng hoặc MINSERT.

## Giới hạn

Chưa có block lồng, MINSERT, Xref, xoay/tỷ lệ chèn, chuyển hệ tọa độ hoặc font CAD cũ. Chưa chứng nhận khả năng nhận dạng, gộp hay xuất Excel của ứng dụng. Các test hiện xác nhận chất lượng dữ liệu thử, không thay test bộ đọc cần viết ở các hạng mục sau.
