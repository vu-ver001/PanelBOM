# Mô hình dữ liệu C1.1

Core dùng dataclass bất biến của Python, không phụ thuộc Qt. Chưa có lưu JSON hoặc hợp đồng schema lưu trữ trong hạng mục này.

## Dữ liệu nguồn

- DrawingRevision: tên hiển thị và SHA-256 nội dung. Đổi tên file không tạo phiên bản nội dung mới; sửa nội dung tạo fingerprint khác. Bộ đọc C1.2 sẽ tính hash từ byte thực, mô hình chỉ kiểm tra định dạng.
- SourceReference: bản vẽ, handle, loại đối tượng, layer, điểm neo XYZ thế giới, text nguyên văn và ATTRIB. INSERT cần block_name.
- RawAttribute: cặp tag/text bất biến. Dùng tuple các cặp thay vì dict để không mất tag trùng, thứ tự hoặc giá trị trống. Không chuẩn hóa chữ nguồn.
- source_key = (SHA-256, insertion_path, handle). insertion_path dự phòng cho lần chèn bao ngoài/chỉ số mảng, không có nghĩa đã triển khai đọc block lồng/mảng. Bộ đọc phải cung cấp khóa lần xuất hiện nhất quán khi hỗ trợ chúng.

## Dữ liệu rà soát

DeviceDetails chứa tên, mã hàng, thông số, đơn vị và số lượng. Cho phép thiếu trường để biểu diễn ứng viên cần sửa. Số lượng dùng Decimal hữu hạn, lớn hơn 0 hoặc None khi chưa biết; chưa kiểm tra số nguyên/độ chính xác theo đơn vị hoặc tính đúng thiết kế điện.

DeviceCandidate lưu định danh ứng viên, mã tủ, nguồn, vai trò nguồn và đề xuất. Ứng viên luôn PENDING kể cả đủ thông tin. Định danh ứng viên do tầng điều phối cấp; chưa có kiểm tra trùng giữa toàn bộ hồ sơ.

| Thao tác | Kết quả | Điều kiện |
|---|---|---|
| candidate.confirm(...) | ConfirmedDevice, CONFIRMED | Nguồn PRIMARY; tên/mã/thông số/đơn vị/số lượng đầy đủ; có người rà soát và căn cứ số lượng |
| candidate.exclude(...) | ExcludedDevice, EXCLUDED | Có người rà soát và lý do loại |
| candidate.revise(details) | DeviceCandidate, PENDING | Dữ liệu mới hợp lệ về kiểu/giá trị |
| confirmed.revise(details) hoặc excluded.revise(details) | DeviceCandidate, PENDING | Bản cũ được giữ nguyên, bản sửa phải rà soát lại |

Kết quả xác nhận/loại trừ giữ snapshot ứng viên và nguồn. Không có chuyển trạng thái ngầm khi đọc CAD hoặc ghép mã. Constructor của kết quả xác nhận cũng kiểm tra điều kiện, không chỉ hàm confirm.

Ví dụ: Q3 trong mẫu tổng hợp thiếu mã và thông số nên vẫn là ứng viên; gọi confirm sẽ báo thiếu trường. Q0 trong vùng đối chiếu giữ vai trò COMPARISON nên không thể tạo đóng góp xác nhận cho BOM.

## Giới hạn và trách nhiệm các bước sau

- Đây là validation cấu trúc, không chứng minh người rà soát có thẩm quyền hoặc căn cứ số lượng đúng. Chưa xác minh mã hàng tồn tại trong danh mục.
- Nguồn đối chiếu có thể được giữ để tra cứu hoặc loại trừ có lý do; chưa có trạng thái rà soát riêng cho nguồn đối chiếu.
- Bản sửa giữ candidate_id nhưng là snapshot mới. Tầng hồ sơ sau này phải thay bản đang hoạt động, lưu lịch sử khi cần và tránh đưa cả bản cũ/bản mới vào BOM. Chưa có kho trạng thái, timestamp hay lịch sử bền vững.
- Chưa gộp thiết bị, đối chiếu xung đột, cảnh báo nhận dạng, lưu JSON hoặc xuất Excel. Các đối tượng mới chưa tích hợp UI.
- C1.2 đọc CAD thành SourceReference; bước nhận dạng tạo DeviceCandidate. Bộ dựng BOM sau này chỉ nhận kết quả đã xác nhận còn hiệu lực và kiểm tra trùng/xung đột trong phạm vi hồ sơ.
