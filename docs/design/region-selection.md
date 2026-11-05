# Lọc nguồn theo vùng C1.3

`select_region(read_result, panel_region)` chọn các SourceReference của một bản vẽ đã đọc. Chưa có thao tác kéo khung trên giao diện; dùng API hoặc công cụ inspect_dxf.

## Hợp đồng

- Rectangle: xmin, ymin, xmax, ymax hữu hạn, chiều rộng/cao dương. Không tự đảo góc hoặc sửa tọa độ nhập sai.
- PanelRegion: region_id, panel_id, DrawingRevision, Rectangle, SourceRole và tập layer tùy chọn. Mã tủ/vai trò do người dùng khai báo, chưa được xác minh bằng nội dung bản vẽ.
- Vùng và kết quả đọc phải cùng SHA-256. Đổi tên file nhưng cùng nội dung được phép; sửa nội dung thì phải chọn/xác nhận lại vùng. Kiểm tra này vẫn thực hiện khi không có nguồn.
- Lấy điểm neo trong hệ XY thế giới, bỏ qua Z, gồm chính xác các cạnh và góc. Chưa có dung sai tự động. TEXT/INSERT đã được bộ đọc chuyển OCS sang WCS.
- `layers=None` lấy mọi layer. Khi cung cấp danh sách, khớp chính xác tên và hoa/thường với nguồn đang lưu; tầng chọn layer nên lấy tên từ bản vẽ. Danh sách rỗng hoặc tên trắng bị từ chối. Đây là quy ước bộ lọc, không phải tuyên bố về cách CAD so tên layer.
- Chọn theo điểm neo, không theo phần hình học giao với khung. OUT của mẫu ở x=-1 bị loại dù hình block có phần nằm trong vùng A.
- Bảo toàn thứ tự và đối tượng nguồn. Không sửa source, không tạo ứng viên hoặc số lượng và không tự xác nhận.

RegionSelection giữ vùng khai báo, tuple các nguồn được chọn và toàn bộ cảnh báo bộ đọc. Danh sách cảnh báo đầu vào được sao sang tuple để tránh thay đổi bên ngoài làm mất cảnh báo đã trả về.

Nếu kết quả đọc bị ghép nguồn khác fingerprint hoặc lặp source_key, bộ lọc từ chối toàn bộ trước khi trả kết quả, kể cả nguồn bất thường nằm ngoài khung. Không âm thầm khử trùng hoặc bỏ nguồn sai phiên bản.

## Quy tắc nguồn và giới hạn

Nguồn chính/đối chiếu được gắn với vùng, không sửa nội dung CAD gốc. Khi tạo ứng viên ở bước sau, service phải truyền đúng panel_id/role từ vùng; COMPARISON không trở thành đóng góp BOM đã xác nhận.

Mọi cảnh báo đọc vẫn được giữ kể cả vùng không có nguồn. C1.2 chưa có đủ thông tin tọa độ cho mọi cảnh báo nên chưa tự kết luận cảnh báo nằm ngoài vùng có thể bỏ qua. CLI vẫn trả 2 nếu có vấn đề khi đọc, dù vùng chọn nhìn có vẻ đầy đủ.

C1.4 bổ sung `selection.support.require_no_blockers()` để kiểm tra điều kiện nhập trước các bước xử lý sau. Xem `import-support.md`; vượt qua điều kiện này chưa phải xác nhận thiết bị hoặc BOM.

Hai vùng chồng nhau hoặc chung cạnh có thể cùng lấy một nguồn vì quy tắc gồm biên. Bộ lọc một vùng chưa có quản lý nhiều vùng, phát hiện/gỡ gán trùng hoặc chứng minh khung tương ứng đúng một tủ. Các bước hồ sơ/BOM phải kiểm tra gán trùng trước khi cộng số lượng. C0.2 vẫn cần xác nhận phạm vi thật cùng kỹ sư.

Vùng rỗng trả tuple nguồn rỗng, không coi là lỗi hoặc bằng chứng không có thiết bị. Chưa có polygon, bounding box của đối tượng, lọc theo khoảng Z hoặc logic nhận dạng.

## Ví dụ công cụ kiểm kê

Từ gốc repository, chọn vùng A chỉ lấy layer thử của thiết bị:

```powershell
.\.venv\Scripts\python.exe scripts/inspect_dxf.py tests/fixtures/dxf/synthetic_panel_v1.dxf --bounds 0 0 100 80 --panel-id A --layer DEMO_PRIMARY_A
```

JSON giữ số liệu toàn file ở cấp ngoài: `source_count=13`. Trường `selection` ghi metadata vùng, `source_count=5` và `source_counts={"INSERT":5}`. Khi không chọn vùng, `selection=null`. Bỏ `--layer` thì vùng A có 8 nguồn: 5 INSERT và 3 nguồn chữ/ghi chú; không tự nhận dạng chúng thành thiết bị.

`--layer` có thể lặp để chọn nhiều layer. `--role comparison` khai báo vùng đối chiếu. `--region-id` đặt ID vùng, mặc định `selected` cho một lần chạy CLI. Đây chưa phải ID được quản lý/lưu bền vững.

Các tùy chọn vùng cần `--bounds` và `--panel-id`. Đầu vào sai trả mã 2 với thông báo, không traceback. Quy ước mã thoát và phạm vi bộ đọc giữ nguyên như docs/design/dxf-reader.md.
