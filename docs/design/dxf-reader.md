# Bộ đọc DXF C1.2

`panelbom.core.dxf_reader.read_dxf(path)` nhận đường dẫn `.dxf`, trả `DxfReadResult` bất biến. Không nhận diện thiết bị hoặc tự cấp số lượng/xác nhận.

## Đọc và truy nguồn

1. Đọc byte file đúng một lần; từ chối file không mở được, Binary DXF hoặc thiếu cặp kết thúc `0/EOF`.
2. Đọc phiên bản/codepage từ header. Dùng UTF-8 từ R2007 trở lên, codepage khai báo cho phiên bản trước đó, theo ezdxf. Giải mã strict; không tự bỏ ký tự lỗi.
3. Chuẩn hóa LF/CRLF/CR qua TextIOWrapper. Parse cùng bản chụp byte đã dùng tính SHA-256; không đọc lại file để tính hash.
4. Trích Modelspace INSERT, TEXT, MTEXT. Giữ handle, layer, tên block, thứ tự/cặp tag-text ATTRIB, text và điểm neo WCS.
5. Trả dữ liệu nguồn cùng kiểm kê các loại đối tượng và danh sách vấn đề.

TEXT/INSERT chuyển điểm chèn từ OCS sang WCS. MTEXT đã lưu điểm chèn WCS. Đây là điểm neo, không phải bounding box hoặc vị trí hiển thị theo mọi kiểu căn chữ. `$INSUNITS` được giữ dưới dạng mã gốc; không tự đổi đơn vị hoặc suy ra kích thước thực tế.

Raw text là nội dung sau khi ezdxf giải mã DXF, giữ mã định dạng MTEXT như `\P`. Không sửa font CAD cũ hoặc chuyển bảng mã theo font, không diễn giải công thức, không đọc hình học thành thiết bị.

## Kết quả và vấn đề

- `drawing`: tên file hiển thị và SHA-256 nội dung.
- `dxf_version`, `units_code`: thông tin DXF.
- `sources`: tuple SourceReference cho các lần xuất hiện đọc được. ATTRIB nằm trong INSERT, không được cộng thành các nguồn thiết bị riêng.
- `modelspace_counts`: số đối tượng cấp cao nhất từng loại.
- `ignored_counts`: các loại không được chuyển thành SourceReference, gồm hình học thông thường.
- `issues` và `has_issues`: nội dung không đọc đủ hoặc không trích được, có handle khi áp dụng.

Các cảnh báo tối thiểu ở C1.2: block thiếu định nghĩa, nội dung block chưa mở rộng, INSERT dạng mảng, Xref, ATTRIB chứa MTEXT nhúng, Layout có dữ liệu, loại nguồn chưa hỗ trợ, đối tượng không hợp lệ hoặc trùng khóa nguồn.

Block chỉ gồm hình học/ATTDEF được giữ thành một SourceReference cho INSERT kèm ATTRIB. Block có INSERT/TEXT/MTEXT hoặc loại dữ liệu khác bên trong được cảnh báo; chưa duyệt các đối tượng đó. Không tải Xref từ đĩa và không sửa nguồn.

Mảng chèn chỉ được giữ một đối tượng nguồn với cảnh báo, không dùng nó để suy ra số thiết bị. Dữ liệu paperspace không trích; chưa chọn Layout từ UI. Một bản vẽ rỗng hợp lệ trả tuple nguồn rỗng.

`has_issues == False` chỉ cho biết không gặp vấn đề đã kiểm kê trong phạm vi này, không chứng minh đã hiểu đầy đủ hồ sơ. Các bước service/UI sau phải hiển thị giới hạn/vấn đề và không cho kết quả thiếu dữ liệu đi qua xác nhận cuối mà chưa được xử lý.

Lỗi mức file ném `DxfReadError`. Lỗi một nguồn được ghi `invalid_source` và giữ các nguồn hợp lệ còn lại; kết quả có vấn đề không được trình bày như nhập đầy đủ.

## Công cụ kiểm kê

```powershell
.\.venv\Scripts\python.exe scripts/inspect_dxf.py tests/fixtures/dxf/synthetic_panel_v1.dxf
```

In JSON tổng hợp ra stdout, không tạo file đầu ra. Bộ mẫu hiện có 13 nguồn: 8 INSERT, 4 TEXT, 1 MTEXT; có 3 khung LWPOLYLINE được kiểm kê riêng. Đây là số nguồn CAD, không phải số thiết bị hoặc dòng BOM.

Mã thoát: 0 khi đọc không có vấn đề được báo, 1 khi lỗi mức file, 2 khi có nguồn/phạm vi chưa đọc đủ hoặc sai cú pháp dòng lệnh. Gọi trực tiếp API có thể xử lý chi tiết danh sách vấn đề.

## Giới hạn

Chưa duyệt đệ quy, mở rộng MINSERT, xử lý dynamic block hoặc gắn thuộc tính bằng vị trí. Lọc vùng/vai trò đã có ở core, xem `region-selection.md`. Khả năng hỗ trợ và điều kiện nhập được ghi trong `import-support.md`; thuộc tính `support` của kết quả cung cấp trạng thái và `require_no_blockers()`. Chưa có worker nền, tiến độ hoặc hủy đọc; chưa nối UI. Toàn bộ file được giữ trong bộ nhớ để bảo đảm tính nhất quán nguồn.
