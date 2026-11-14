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

## Công nghệ

| Thành phần | Công nghệ |
|---|---|
| Ứng dụng | Desktop Windows |
| Ngôn ngữ | Python 3.11 trở lên, môi trường phát triển Python 3.13 |
| Giao diện | PySide6 |
| Đọc DXF | ezdxf |
| Xuất Excel | openpyxl |
| Lưu hồ sơ dự kiến | JSON có phiên bản cấu trúc |
| Đóng gói | PyInstaller |
| Công cụ phát triển | pytest, Ruff, GitHub Actions |

Các thư viện và cấu hình công cụ được khai báo trong `pyproject.toml`. Nhóm `dev` chứa công cụ kiểm tra và đóng gói.

## Chuẩn bị môi trường trên Windows

Chạy các lệnh sau tại thư mục repository, với Python đã được cài sẵn.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

Khởi động cửa sổ ứng dụng bằng một trong hai lệnh.

```powershell
.\.venv\Scripts\python.exe -m panelbom
.\.venv\Scripts\panelbom.exe
```

## Cấu trúc mã nguồn

```text
src/panelbom/
├── __main__.py             # điểm vào python -m panelbom
├── app.py                  # khởi tạo QApplication và nạp QSS
├── config.py               # cấu hình dùng chung
├── core/                   # mô hình, DXF, ghép mã, BOM, lưu và xuất
├── services/               # điều phối luồng nghiệp vụ
└── ui/                     # cửa sổ, các trang, worker, bảng và tài nguyên

tests/                      # unit, integration và fixtures
data/samples/               # dữ liệu mẫu
scripts/                    # công cụ khảo sát và đánh giá
packaging/                  # cấu hình đóng gói trong các bước tiếp theo
docs/                       # yêu cầu, thiết kế và kết quả kiểm tra
.github/workflows/ci.yml    # cài package, chạy Ruff và pytest
```

`core` độc lập với Qt. `services` điều phối nghiệp vụ, còn `ui` đảm nhiệm tương tác và công việc chạy nền. Các module chỉ có docstring hiện là vị trí dành cho chức năng sẽ triển khai.

## Kiểm tra mã nguồn

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest
```

Kiểm thử nền chạy ứng dụng trong tiến trình riêng, dùng Qt offscreen để kiểm tra điểm vào, cửa sổ, tài nguyên giao diện và khả năng đóng ứng dụng. Các kiểm tra này chưa đánh giá bố cục trực tiếp trên màn hình hoặc nghiệp vụ bóc tách. CI trả lỗi khi kiểm thử thất bại hoặc không tìm thấy test.

Chỉ dùng DXF tổng hợp tự tạo trong `tests/fixtures/dxf/`. Bản vẽ và dữ liệu công ty giữ ngoài repository hoặc trong `data/private/`; không stage các dữ liệu này.

## Trạng thái

Repository đã có cấu trúc package, môi trường phát triển, cửa sổ khởi động PySide6, mô hình dữ liệu core, trang rà soát ứng viên tối thiểu, bộ lập BOM và bộ xuất Excel trong core. Nút xuất Excel trên giao diện còn cần tích hợp.

Bộ đọc core hiện trích nguồn INSERT/ATTRIB, TEXT và MTEXT cấp cao nhất trong Modelspace, có kiểm kê và cảnh báo giới hạn. Có thể chạy kiểm kê bộ mẫu bằng lệnh sau; chưa tích hợp chức năng này vào giao diện.

```powershell
.\.venv\Scripts\python.exe scripts/inspect_dxf.py tests/fixtures/dxf/synthetic_panel_v1.dxf
```

Chi tiết phạm vi và mã thoát của công cụ nằm trong `docs/design/dxf-reader.md`. Số nguồn CAD không phải số thiết bị.

Core cũng có bộ lọc vùng chữ nhật theo điểm neo, gắn với phiên bản bản vẽ và giữ cảnh báo nhập. Ví dụ chọn vùng A của bộ mẫu:

```powershell
.\.venv\Scripts\python.exe scripts/inspect_dxf.py tests/fixtures/dxf/synthetic_panel_v1.dxf --bounds 0 0 100 80 --panel-id A --layer DEMO_PRIMARY_A
```

Kết quả `selection` có 5 nguồn INSERT trong tổng 13 nguồn toàn file. Chưa có chọn vùng bằng chuột trên giao diện; quy tắc biên/layer và giới hạn được ghi trong `docs/design/region-selection.md`.

Kết quả nhập có trạng thái `support`: `no_known_blockers` hoặc `blocked`, kèm phạm vi đọc và hướng xử lý vấn đề. Core có `require_no_blockers()` để các bước sau kiểm tra điều kiện nhập; cảnh báo vẫn được giữ qua bước lọc vùng. Đây chưa phải xác nhận thiết bị/BOM. Chi tiết tại `docs/design/import-support.md`.

Trang rà soát tối thiểu nhận `DeviceCandidate`, hiển thị bảng và nguồn CAD, cho sửa thông tin/số lượng, xác nhận hoặc loại trừ có căn cứ. Mục đã xác nhận được đưa về `PENDING` trước khi sửa lại. Chưa có nút xuất Excel trên giao diện, lưu JSON hoặc xem hình học CAD. Chi tiết tại `docs/design/review-ui.md`.

Core có `build_bom()` gộp các `ConfirmedDevice` theo đúng tủ, mã hàng, thông số, đơn vị và tên, giữ nguồn từng contribution và đánh dấu `is_final=False` khi còn mục `PENDING`. Chưa có nút xuất BOM trên giao diện. Chi tiết tại `docs/design/bom-builder.md`.

Core có `export_bom_to_excel()` ghi workbook hai sheet `BOM` và `TruyNguyon`, giữ quantity là ô số, ép text thành chuỗi an toàn trước formula injection, đánh dấu bản nháp và ghi file theo cơ chế tạm rồi thay thế. Chưa có nút xuất trên giao diện. Chi tiết tại `docs/design/excel-export.md`.

## Các bước tiếp theo

- Khảo sát quy trình bóc tách và xác nhận hồ sơ mẫu.
- Chốt yêu cầu, dữ liệu đầu vào và tiêu chí đánh giá.
- Thiết kế giao diện và cấu trúc ứng dụng.
- Tích hợp nút xuất Excel vào luồng giao diện.
- Đánh giá kết quả trên dữ liệu có đối chứng.
