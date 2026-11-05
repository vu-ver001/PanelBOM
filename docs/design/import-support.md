# Khả năng đọc và kiểm tra điều kiện nhập C1.4

Hợp đồng `dxf-modelspace-v1` được khai báo tại `core/read_support.py`. Reader và kết quả lọc vùng cùng cung cấp thuộc tính `support`, không lưu một cờ trạng thái rời có thể lệch khỏi danh sách cảnh báo.

## Trạng thái

| Trạng thái | Ý nghĩa |
|---|---|
| no_known_blockers | Không có vấn đề đã phát hiện trong kết quả này; chưa chứng minh đã hiểu đầy đủ bản vẽ hoặc BOM đúng |
| blocked | Có ít nhất một vấn đề chưa xử lý; được xem/kiểm kê nguồn đã đọc nhưng chưa qua điều kiện nhập trong phạm vi hỗ trợ |

`support.require_no_blockers()` trả về bình thường khi không có vấn đề, ném `ImportBlockedError` khi còn bất kỳ vấn đề nào. Không có cơ chế cho qua bằng cờ ignore. Mã vấn đề mới/chưa biết cũng chặn, có hướng dẫn kiểm tra mặc định.

Đây là một điều kiện nhập độc lập với việc xác nhận ứng viên. Chưa có service/BOM cuối trong ứng dụng nên chưa thể chứng nhận chặn toàn bộ luồng sản phẩm. Các bước sau phải gọi điều kiện này trước khi xử lý dữ liệu như một nguồn đã đọc đủ, rồi kiểm tra riêng dữ liệu thiếu, nguồn đối chiếu, xung đột và xác nhận người dùng.

## Phạm vi khai báo

| Nội dung | Mức hỗ trợ |
|---|---|
| ASCII DXF và nguồn Modelspace cấp cao nhất | Đọc encoding khai báo; INSERT/ATTRIB, TEXT, MTEXT |
| Block INSERT | Giới hạn: giữ nguồn cha và ATTRIB gắn trực tiếp, không mở rộng nội dung |
| Block lồng hoặc tham chiếu vòng | Chưa mở rộng; báo nested_insert_not_expanded, không đệ quy hoặc suy số lượng |
| MINSERT | Chưa mở rộng; kể cả khoảng cách 0 vẫn báo nếu khai báo số hàng/cột lớn hơn 1 |
| Xref và overlay | Chưa đọc; nhận diện các cờ XREF/XREF_OVERLAY, không mở file ngoài |
| Paperspace, MTEXT nhúng trong thuộc tính | Báo chưa trích xuất |
| DWG/Binary DXF | Từ chối ở mức file, không có kết quả nhập thành công |
| Font CAD cũ/dynamic block | Không chuyển font hoặc đánh giá dynamic block; không cam kết tự phát hiện hết các trường hợp này |

Danh sách máy đọc được là `READER_CAPABILITIES`; CLI in nó trong `support.capabilities`. Phạm vi này áp dụng cho dữ liệu có cấu trúc đã công bố, không phải mọi chức năng của mọi phiên bản DXF.

## Xử lý vấn đề

ReadIssue có code, message, handle tùy trường hợp và action mô tả hướng xử lý. ImportAssessment giữ tuple các vấn đề và issue_counts theo mã. Số vấn đề không phải số thiết bị lỗi; cùng một nguồn có thể có nhiều vấn đề.

Đầu vào ImportAssessment phải là tuple/list các ReadIssue; chuỗi, bytes, dict, None hoặc bool bị từ chối kể cả khi rỗng. Không diễn giải một payload sai kiểu thành kết quả không có cảnh báo.

- nested_insert_not_expanded khác block_content_not_read: mã thứ nhất chỉ rõ có INSERT bên trong; mã thứ hai dành cho chữ/nội dung khác chưa mở rộng.
- minsert_not_expanded và xref_not_read vẫn giữ đối tượng cha để truy nguồn, không biến số hàng/cột hoặc Xref thành số thiết bị.
- missing_block/invalid_source/unsupported_entity cần kiểm tra nguồn hoặc triển khai hỗ trợ trước khi tuyên bố nhập đầy đủ.
- paperspace_not_read và attribute_mtext_not_read cần chuyển sang nguồn trong phạm vi hỗ trợ hoặc bổ sung bộ đọc tương ứng.

Hướng dẫn là gợi ý xử lý dữ liệu, không tự sửa bản vẽ hoặc thực hiện thao tác CAD. Không tự explode, tải Xref hoặc bỏ đối tượng chưa hiểu.

## Qua bước lọc vùng và CLI

`select_region` tiếp tục giữ mọi vấn đề của lần đọc, cả khi vùng rỗng. `selection.support.require_no_blockers()` vẫn chặn như trên kết quả toàn file. Chưa có đủ vị trí cho mọi vấn đề nên chưa tự bỏ cảnh báo được cho là ở ngoài khung.

CLI in scope_id, status, blocking_issue_count, issue_counts, capabilities và action cho từng vấn đề. Mã thoát giữ nguyên: 0 không có vấn đề đã báo, 1 lỗi mức file, 2 kết quả có vấn đề hoặc tham số sai.

Khi có blocked, chỉ được hiểu rằng công cụ đã đọc/kiểm kê một phần. Không sửa bằng cách xóa cảnh báo, đổi mã cảnh báo hoặc đổi trạng thái thủ công. Sau khi sửa nguồn hoặc bổ sung khả năng đọc, nhập lại và tạo kết quả mới có fingerprint tương ứng.

## Giới hạn kiểm chứng

Bộ test gồm block lồng/vòng, mảng trùng vị trí, Xref/overlay, thuộc tính nhiều dòng, paperspace, vấn đề chưa biết và việc giữ chặn qua vùng rỗng. Không đánh giá điện, không thay xác nhận của kỹ sư, không tự chứng minh dữ liệu không có vấn đề khi không phát hiện được đặc tính ngoài phạm vi.
