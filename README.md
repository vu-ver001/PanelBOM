# PanelBOM

Ứng dụng hỗ trợ chuẩn hóa dữ liệu bản vẽ CAD và lập bảng kê thiết bị điện cho tủ điện công nghiệp.

Dự án được phát triển trong khuôn khổ đồ án tốt nghiệp ngành Công nghệ phần mềm, hướng tới quy trình làm việc với AutoCAD và Excel tại doanh nghiệp.

## Mục tiêu

- Đọc dữ liệu từ bản vẽ DXF và lựa chọn phạm vi một tủ.
- Trích xuất thông tin thiết bị từ các nguồn CAD được hỗ trợ.
- Hỗ trợ người dùng đối chiếu, sửa thông tin và xác nhận số lượng.
- Lưu căn cứ nguồn cho từng mục trong bảng kê.
- Tổng hợp các mục đã xác nhận và xuất Excel.

## Phạm vi phiên bản đầu

Phiên bản đầu tập trung vào một mẫu hồ sơ tủ điện được khảo sát, xử lý từng tủ và ưu tiên các nhóm thiết bị có dữ liệu kiểm chứng.

Các thông tin thiếu hoặc mâu thuẫn được đưa vào danh sách rà soát. Kết quả phục vụ công việc thực tế cần được người có chuyên môn kiểm tra và xác nhận.

## Luồng sử dụng dự kiến

1. Mở DXF được xuất từ AutoCAD.
2. Chọn vùng bản vẽ và khai báo mã tủ.
3. Rà soát các mục thiết bị được trích xuất.
4. Bổ sung mã hàng, thông số, đơn vị và số lượng theo căn cứ đã kiểm tra.
5. Xác nhận kết quả, lưu hồ sơ và xuất bảng kê Excel.

## Định hướng công nghệ

| Thành phần | Công nghệ dự kiến |
|---|---|
| Ứng dụng | Desktop Windows |
| Ngôn ngữ | Python |
| Giao diện | PySide6 |
| Đọc DXF | ezdxf |
| Xuất Excel | openpyxl |
| Đóng gói | PyInstaller |

Lựa chọn công nghệ và cách lưu hồ sơ sẽ được chốt trong giai đoạn thiết kế.

## Trạng thái

Repository đang ở giai đoạn khởi tạo. Mã nguồn, hướng dẫn cài đặt và dữ liệu mẫu phù hợp sẽ được bổ sung trong các giai đoạn triển khai.

## Các bước tiếp theo

- Khảo sát quy trình bóc tách và xác nhận hồ sơ mẫu.
- Chốt yêu cầu, dữ liệu đầu vào và tiêu chí đánh giá.
- Thiết kế giao diện và cấu trúc ứng dụng.
- Xây dựng luồng đọc DXF, rà soát và xuất Excel.
- Đánh giá kết quả trên dữ liệu có đối chứng.
