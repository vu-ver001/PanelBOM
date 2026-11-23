# Catalog fixtures C3.1

Toàn bộ dữ liệu trong thư mục này là dữ liệu tổng hợp do
`scripts/generate_catalog_fixtures.py` sinh ra, không đọc hoặc sao chép danh mục
của công ty. Mã hàng, hãng và thông số chỉ minh họa cho cấu trúc tệp; không phải
catalog của hãng đã được duyệt để dùng trong sản xuất.

## Tệp hợp lệ

- `sample_electrical_catalog.csv`: tiêu đề tiếng Việt, phân tách bằng dấu `;`,
  mã hóa UTF-8 có BOM; có mã Hyundai MCCB, MCB, contactor, đèn báo pha, cầu chì,
  khóa tủ, công tơ, thanh cái và phụ kiện.
- `sample_electrical_catalog.xlsx`: cùng nội dung với tiêu đề tiếng Anh, có một
  dòng trống để kiểm tra việc bỏ qua dòng trống.

Hai tệp hợp lệ phải cho ra cùng danh sách `CatalogItem` sau chuẩn hóa.

## Tệp lỗi

- `invalid_missing_columns.csv`: thiếu cột `name`.
- `invalid_duplicate_part_no.csv`: `ABN103c 100A` xuất hiện ở dòng 2 và dòng 5
  (1-indexed), dòng 5 khác hoa thường và có khoảng trắng thừa.
- `invalid_row_missing_part_no.csv`: dòng 3 có tên nhưng thiếu mã hàng.
- `empty.csv`: tệp 0 byte.
- `header_only.csv`: chỉ có tiêu đề, không có dòng dữ liệu.
- `invalid_utf8.csv`: byte không phải UTF-8.
- `invalid_workbook.xlsx`: nội dung văn bản nhưng mang đuôi `.xlsx`.

## Tạo lại

Từ gốc repository:

```powershell
.\.venv\Scripts\python.exe scripts/generate_catalog_fixtures.py
```

Script từ chối ghi đè tệp đã tồn tại. Xóa hoặc đổi tên fixture cũ trước khi sinh
lại có chủ đích.

## Giới hạn

Fixture chỉ kiểm tra cấu trúc đọc/ghi, chuẩn hóa đơn vị và tra cứu. Chưa đại diện
cho toàn bộ biến thể catalog thực tế, chưa có công thức Excel, ô gộp, nhiều sheet,
tệp `.xls` cũ hoặc danh mục nhiều hãng trùng mã hàng.
