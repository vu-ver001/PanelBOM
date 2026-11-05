# Lộ trình phát triển PanelBOM theo từng chặng

Ngày lập: 04/11/2026. Mục tiêu bảo vệ: tháng 4/2027, chưa có ngày nộp chính thức.

Đây là kế hoạch thực hiện, không phải bằng chứng các chức năng đã hoàn thành. Mọi hạng mục dưới đây ở trạng thái dự kiến cho đến khi có đầu ra và audit tương ứng.

## 1. Đích đến và giới hạn

Hoàn thành ứng dụng desktop Windows giúp kỹ sư đọc một loại hồ sơ DXF đã khảo sát, chọn phạm vi tủ, rà soát thiết bị, xác nhận số lượng, lưu hồ sơ và xuất BOM Excel có truy nguồn.

- Công nghệ đã chọn: Python, PySide6, ezdxf, openpyxl; JSON có phiên bản để lưu hồ sơ; pytest, Ruff và PyInstaller.
- Giữ core độc lập với Qt; services điều phối; ui hiển thị và tiếp nhận thao tác.
- Đầu vào phiên bản đầu là DXF xuất từ AutoCAD. Chưa cam kết đọc trực tiếp DWG.
- Ưu tiên một mẫu tủ, nhóm thiết bị có dữ liệu xác nhận và một nguồn thống kê chính. Bản bố trí hoặc biểu diễn khác dùng đối chiếu khi đã khai báo vai trò.
- Chưa làm quản lý kho, báo giá, phân quyền, đồng bộ máy chủ, thiết kế điện tự động hoặc bóc chiều dài dây.
- AI viết mã là phương pháp phát triển. Tính năng AI trong sản phẩm là yêu cầu riêng, cần chốt với giảng viên trong tháng 11.

Không có kế hoạch bảo đảm hết mọi rủi ro. Kế hoạch này giảm rủi ro bằng đầu ra nhỏ, kiểm tra thật và thời gian dự phòng.

## 2. Điểm xuất phát và quỹ thời gian

Repository đã có khung package, cửa sổ PySide6 và môi trường phát triển. Các module nghiệp vụ phần lớn là vị trí giữ chỗ; chưa có bộ kiểm thử nghiệp vụ. Có prototype cũ ngoài repository để tham khảo, cần kiểm tra lại từng phần trước khi tái sử dụng.

Khung dự án và bộ quy tắc hiện còn thay đổi chưa commit. Audit tài liệu trước đây không chứng nhận chất lượng khung ứng dụng. Trước thao tác nhánh hoặc lưu Git, xử lý trạng thái này theo quyết định của người dùng và quy tắc Git đã cung cấp.

Giả định 12–15 giờ/tuần, gồm cả học, khảo sát, lập trình và báo cáo:

| Việc mỗi tuần | Thời lượng dự kiến |
|---|---|
| Khảo sát nghiệp vụ, đọc và giải thích mã | 3 giờ |
| Triển khai từng hạng mục với AI | 5–6 giờ |
| Kiểm thử, review, sửa lỗi và audit | 3–4 giờ |
| Cập nhật báo cáo và tiến độ | 1–2 giờ |

Một hạng mục nên hoàn thành trong 1–3 buổi. Nếu quá 3 buổi hoặc khó nêu tiêu chí kiểm tra, tách nhỏ tiếp. Chỉ có một hạng mục triển khai đang làm tại một thời điểm. Khi công việc thực tập tăng, giảm số hạng mục; giữ phần kiểm tra và audit.

## 3. Vòng làm việc cho mỗi hạng mục

1. Chọn một mã việc trong kế hoạch; đọc AGENTS.md, mã liên quan và audit trước đó.
2. Viết phiếu việc: vấn đề, đầu vào, đầu ra, ngoài phạm vi, tiêu chí nghiệm thu, file dự kiến sửa và kiểm tra cần chạy.
3. Ghi trạng thái ban đầu, thay đổi có sẵn và giả định. Làm rõ nghiệp vụ chưa biết trước khi viết quy tắc phụ thuộc vào nó.
4. AI triển khai đúng hạng mục; bổ sung kiểm thử có ý nghĩa cho nghiệp vụ và lỗi cần ngăn tái diễn.
5. Chạy phần vừa làm. Người dùng xem đầu vào, đầu ra và giải thích được chức năng chính.
6. Review diff cuối cùng cùng các chỗ gọi, kiểm tra dữ liệu thiếu/sai và các đường lỗi quan trọng. Tự review phải ghi đúng là tự review.
7. Sửa phát hiện, chạy lại kiểm tra bị ảnh hưởng; ghi audit theo mẫu, gồm hash và kết quả thực tế.
8. PASS mới đủ điều kiện kỹ thuật để lưu commit. Chỉ commit khi người dùng yêu cầu/cho phép; push cần yêu cầu hoặc xác nhận theo quy tắc Git.
9. Ghi việc tiếp theo rồi dừng ở phạm vi đã giao. Một chặng gồm nhiều hạng mục, không giao cả chặng cho AI thực hiện một lần.

FAIL: còn tiêu chí không đạt. INCOMPLETE: thiếu bằng chứng hoặc điều kiện kiểm tra. Cả hai đều chưa qua cổng nghiệm thu. Khi nội dung liên quan thay đổi sau PASS, phải đánh giá lại tác động và cập nhật bằng chứng.

Review bằng một lượt/chat khác có thể giúp phát hiện lỗi, nhưng không thay thế chạy thử và đối chứng. Cùng một AI tự review không được ghi là kiểm tra độc lập.

## 4. Lịch các chặng

| Chặng | Thời gian mục tiêu | Kết quả cần có |
|---|---|---|
| 0. Nền dự án và nghiệp vụ | 04–15/11/2026 | Khung được kiểm tra; một mẫu tủ và nguồn đếm được xác nhận |
| 1. Hợp đồng dữ liệu và đọc DXF | 16–29/11 | Đọc được dữ liệu trong phạm vi hỗ trợ, giữ căn cứ nguồn |
| 2. Luồng tối thiểu tới Excel | 30/11–13/12 | Một mẫu đi từ DXF qua rà soát tới Excel |
| 3. Nhận dạng và ghép mã có kiểm soát | 14–27/12 | Quy tắc theo mẫu, giải quyết thiếu và xung đột |
| 4. Giao diện và lưu hồ sơ | 28/12–17/01/2027 | Người dùng làm trọn quy trình, đóng rồi mở lại được |
| 5. Dùng thử và đóng gói | 18–31/01 | Bản thử nội bộ, chạy được trên máy Windows thứ hai |
| 6. Đánh giá | 01–28/02 | Số liệu có đối chứng, phân tích lỗi và giới hạn |
| 7. Báo cáo và bảo vệ | 01/03–tháng 4 | Báo cáo, slide, bản demo và phương án dự phòng |

Các ngày là mốc mục tiêu, phụ thuộc lịch nộp và người hỗ trợ thực tế. Dành ít nhất một phần mỗi tuần để sửa lỗi tồn đọng; tháng 2 cần dự phòng lịch nghỉ và khả năng hẹn kỹ sư.

## 5. Các hạng mục thực hiện lần lượt

### Chặng 0 — Có nền tảng kiểm chứng được

| Mã | Việc nhỏ | Điều kiện nghiệm thu |
|---|---|---|
| C0.1 | Kiểm tra khung hiện tại | Kiểm tra cài đặt, điểm vào, cấu hình CI, cách bảo vệ dữ liệu và file chưa theo dõi; ghi đúng phần chưa có test |
| C0.2 | Chốt một mẫu tủ và cách bóc thủ công | Có bảng thiết bị, vùng nguồn, cách xác định số lượng và xác nhận của kỹ sư; giữ riêng các câu hỏi chưa rõ |
| C0.3 | Chốt phạm vi với giảng viên | Biết hạn nộp, yêu cầu đánh giá, yêu cầu AI và chức năng bắt buộc; có đặc tả rút gọn |
| C0.4 | Chuẩn bị mẫu thử tự tạo | DXF nhỏ, bảng kết quả mong đợi và thông tin nguồn; không chứa dữ liệu công ty |

Chỉ chuyển sang quy tắc bóc thật khi C0.2 có căn cứ. Trong lúc chờ kỹ sư, vẫn làm C0.1 và mẫu tổng hợp; không lấy kết quả trên mẫu tự tạo để tuyên bố độ đúng trên hồ sơ công ty.

Bạn cần hiểu: khác nhau giữa ký hiệu CAD, thiết bị thực, mã hàng và số lượng; phần nào là sơ đồ, phần nào là bố trí; vì sao không cộng hai biểu diễn của cùng thiết bị.

### Chặng 1 — Đọc đúng và giữ được nguồn

| Mã | Việc nhỏ | Điều kiện nghiệm thu |
|---|---|---|
| C1.1 | Mô hình dữ liệu tối thiểu | Tách nguồn CAD, ứng viên và mục đã xác nhận; có định danh, trạng thái, đơn vị và căn cứ số lượng; test bất biến quan trọng |
| C1.2 | Đọc nguồn DXF cơ bản | Đọc TEXT/MTEXT, INSERT/ATTRIB cần cho mẫu; giữ nội dung gốc, layer, handle và tọa độ; file sai báo lỗi rõ |
| C1.3 | Chọn phạm vi một tủ | Lọc theo quy tắc điểm/vùng được ghi rõ; test điểm biên, vùng rỗng và không trộn các tủ |
| C1.4 | Khai báo khả năng hỗ trợ | Kiểm kê nested block, MINSERT, Xref và trường hợp ngoài phạm vi; cảnh báo rõ, không âm thầm coi bỏ qua là đọc đủ |

Chỉ triển khai block lồng hoặc MINSERT nếu mẫu đã chốt cần chúng; mỗi loại là một hạng mục riêng có test phép biến đổi tọa độ và số lần xuất hiện. Nếu chưa hỗ trợ, đánh dấu kết quả chưa đầy đủ và chặn xác nhận cuối khi ảnh hưởng nguồn đếm.

Định danh nguồn cần đủ phân biệt các lần xuất hiện. Handle của thành phần trong block có thể lặp qua nhiều lần chèn; khi hỗ trợ trường hợp này phải lưu thêm đường dẫn lần chèn/chỉ số mảng phù hợp.

Cổng chặng: công cụ kiểm tra đọc được một mẫu, liệt kê dữ liệu và cảnh báo đối chiếu được với kết quả mong đợi. Chưa gọi số đối tượng CAD là số thiết bị.

Bạn cần hiểu: dữ liệu đi qua những hàm nào, lỗi được báo ở đâu, tọa độ dùng hệ nào và những loại nguồn chưa hỗ trợ.

### Chặng 2 — Có một luồng nhỏ chạy từ đầu đến cuối

| Mã | Việc nhỏ | Điều kiện nghiệm thu |
|---|---|---|
| C2.1 | Tạo ứng viên từ một mẫu block đã biết | Mỗi ứng viên có nguồn, lý do gợi ý và trạng thái chờ kiểm tra; tiêu đề không bị coi là thiết bị chỉ vì chứa từ khóa |
| C2.2 | Rà soát tối thiểu trên UI | Xem nguồn, sửa thông tin/số lượng, xác nhận hoặc loại trừ có lý do; thiếu điều kiện thì không xác nhận được |
| C2.3 | Lập BOM từ mục đã xác nhận | Gộp theo quy tắc được chốt; không gộp khác thông số/đơn vị/tủ; truy ngược được nguồn của tổng số lượng |
| C2.4 | Xuất Excel cơ bản | Giá trị và kiểu ô đúng; nguồn chữ không bị thực thi thành công thức; lỗi ghi được báo; file mở lại đọc được |

Giai đoạn này có thể nhập mã hàng thủ công. Chưa cần giao diện đẹp, viewer CAD hoàn chỉnh hoặc thuật toán tự ghép mã.

Cổng chặng: thực hiện trọn một mẫu DXF → ứng viên → người dùng rà soát → BOM → Excel. Nếu còn mục chưa xử lý, chỉ cho xuất bản nháp có thông báo rõ; bản xác nhận cuối yêu cầu xử lý đầy đủ trong phạm vi đã chọn.

Bạn cần tự chạy một lần không nhờ AI thao tác, chỉ ra dòng Excel tương ứng nguồn nào và giải thích vì sao số lượng đó được chấp nhận.

### Chặng 3 — Giảm thao tác mà vẫn kiểm soát sai sót

| Mã | Việc nhỏ | Điều kiện nghiệm thu |
|---|---|---|
| C3.1 | Nhập danh mục nhỏ | Kiểm tra cột bắt buộc, mã trùng, đơn vị và thông số; lỗi có dòng/vị trí để sửa; dữ liệu thật giữ riêng |
| C3.2 | Gợi ý ghép mã theo quy tắc | Phân biệt khớp duy nhất, nhiều lựa chọn và không khớp; có lý do; không tự đoán mã còn thiếu |
| C3.3 | Rà soát xung đột và đếm trùng | Chặn xác nhận trường hợp mâu thuẫn; nguồn đối chiếu không tự tăng số lượng; test các phản ví dụ cụ thể |
| C3.4 | Bổ sung mẫu nhận dạng cần thiết | Mỗi mẫu mới có dữ liệu và kiểm thử riêng; phân biệt chữ mô tả, ký hiệu và thông tin thiết bị |

Các quy tắc lấy từ hồ sơ đã khảo sát; không mở rộng bằng từ khóa rộng rồi coi mọi dòng khớp là thiết bị. Giữ dữ liệu trước khi người dùng sửa để đo chất lượng gợi ý sau này.

Cổng chặng: bộ kiểm thử nghiệp vụ đạt; mỗi gợi ý giải thích được căn cứ; lỗi thiếu hoặc mâu thuẫn xuất hiện ở danh sách cần xử lý.

Bạn cần hiểu: điều kiện nào tạo gợi ý, điều kiện nào cho phép xác nhận, và trường hợp nào phải nhờ kỹ sư.

### Chặng 4 — Làm thành ứng dụng dùng được hằng ngày

| Mã | Việc nhỏ | Điều kiện nghiệm thu |
|---|---|---|
| C4.1 | Lưu và mở hồ sơ JSON | Giữ vùng, nguồn, trạng thái và thay đổi người dùng; có schema version; lưu lỗi không làm mất bản tốt trước đó |
| C4.2 | Hoàn thiện nhập/chọn nguồn | Có mã tủ, vai trò nguồn, cảnh báo, trạng thái đọc; đọc file lớn không làm UI đứng; lỗi worker được xử lý |
| C4.3 | Hoàn thiện trang rà soát | Lọc mục chưa xử lý, xem nội dung nguồn, nhập dữ liệu có kiểm tra; trạng thái cập nhật nhất quán |
| C4.4 | Hoàn thiện BOM/xuất và trạng thái sửa | Nháp/xác nhận rõ ràng; sửa dữ liệu đã xác nhận phải xác nhận lại phần liên quan; báo thay đổi chưa lưu |
| C4.5 | Kiểm thử cả luồng | Nhập → sửa → lưu → đóng → mở → xuất; BOM và căn cứ giữ nguyên; xử lý nguồn bị chuyển, thiếu hoặc đổi phiên bản |

Truy nguồn ban đầu bằng nội dung, handle, tọa độ và thông tin bản vẽ. Viewer có tô sáng vùng là mở rộng nếu cần và còn thời gian. Không để việc xây viewer chặn luồng chính.

Cổng chặng: một người dùng khác hoàn thành một mẫu theo hướng dẫn ngắn. Kiểm tra trực tiếp khả năng đọc và thao tác trên màn hình Windows; smoke test offscreen không thay được việc này.

### Chặng 5 — Chạy thử thực tế và đóng gói

| Mã | Việc nhỏ | Điều kiện nghiệm thu |
|---|---|---|
| C5.1 | Chạy thử có kỹ sư đối chiếu | Ghi lỗi/khó dùng, nguồn số lượng và kết quả trước/sau sửa; không để AI tự chứng nhận nghiệp vụ điện |
| C5.2 | Sửa lỗi cản trở sử dụng | Mỗi lỗi tái hiện được có kiểm tra phù hợp; không còn lỗi làm mất dữ liệu hoặc sai kết quả trong phạm vi nghiệm thu |
| C5.3 | Đóng gói Windows | Chạy trên máy không có môi trường Python phát triển; QSS/tài nguyên đủ; lưu và xuất được ở vị trí người dùng chọn |
| C5.4 | Viết hướng dẫn và chốt bản thử | Có cách cài, dữ liệu hỗ trợ, giới hạn, mở/lưu/xuất và cách xử lý lỗi thường gặp |

Đo thời gian đọc trên file đại diện và ghi cấu hình máy, dung lượng, số đối tượng. Chốt ngưỡng chấp nhận cùng người dùng sau phép đo ban đầu; không hứa số giây tùy ý.

Cổng chặng: có bản thử nội bộ dùng được và audit tương ứng. Chưa có máy thứ hai thì kiểm tra đóng gói còn INCOMPLETE. Từ cuối tháng 1, ưu tiên sửa lỗi và đánh giá; tính năng mới chỉ nhận nếu bắt buộc và có đánh đổi phạm vi rõ ràng.

### Chặng 6 — Đánh giá để bảo vệ được kết quả

| Mã | Việc nhỏ | Điều kiện nghiệm thu |
|---|---|---|
| C6.1 | Chốt bộ đối chứng | Mục tiêu 3–5 hồ sơ/vùng cùng dạng nếu tiếp cận được; có người/ngày/phạm vi xác nhận; dành mẫu chưa dùng chỉnh quy tắc |
| C6.2 | Đo chất lượng gợi ý | Ghi đúng/thừa/thiếu, sai mã/sai lượng và số mục cần sửa; đo riêng trước và sau người dùng sửa |
| C6.3 | Đo thời gian làm việc | Ghi bóc thủ công, chuẩn bị, chạy, kiểm tra và sửa; nêu người thực hiện, thứ tự thử và ảnh hưởng việc đã biết mẫu |
| C6.4 | Viết kết quả và giới hạn | Có bảng số liệu thật, phân tích lỗi, phiên bản được đo và phạm vi có thể kết luận |

Định nghĩa đơn vị đo trước khi chạy: ứng viên, thiết bị thực hay dòng BOM. Precision = TP/(TP+FP), recall = TP/(TP+FN), chỉ áp dụng khi đã có quy tắc ghép với đối chứng; mẫu số bằng 0 ghi N/A. Độ đúng số lượng so theo khóa BOM được chốt. Không lấy tỷ lệ sau khi sửa thủ công để quảng bá độ chính xác tự động.

Các vùng sao chép trong một bản vẽ không tương đương nhiều hồ sơ độc lập. Nếu dùng mẫu đánh giá để chỉnh quy tắc, ghi rõ và tìm mẫu giữ lại khác nếu có. Không đủ dữ liệu thì thu hẹp kết luận, không tự tạo số đo đạt yêu cầu.

### Chặng 7 — Đóng đồ án và chuẩn bị bảo vệ

| Mã | Việc nhỏ | Điều kiện nghiệm thu |
|---|---|---|
| C7.1 | Hoàn thiện báo cáo trước 15/03 | Yêu cầu, thiết kế, triển khai, kiểm thử và số liệu khớp ứng dụng; trích dẫn và trình bày theo mẫu trường |
| C7.2 | Chuẩn bị demo và slide trước 31/03 | Có mẫu được phép dùng, kịch bản chính, tình huống thiếu dữ liệu, bản quay dự phòng; chạy trên máy bảo vệ |
| C7.3 | Tập giải thích và phản biện | Tự giải thích kiến trúc, quy tắc đếm/gộp, kiểm thử, hạn chế và phần AI hỗ trợ; đúng thời lượng trường quy định |
| C7.4 | Chốt bản nộp theo lịch trường | Ghi phiên bản mã, ứng dụng, dữ liệu demo và báo cáo; mọi sửa sau đó có dấu vết và kiểm tra |

Viết báo cáo song song: tháng 11 viết bài toán/yêu cầu; tháng 12–1 viết thiết kế/triển khai; tháng 2 viết đánh giá. Không chờ ứng dụng xong mới bắt đầu viết.

## 6. Cách giao việc cho AI

Mỗi lần sao chép mẫu dưới đây và thay phần trong dấu ngoặc:

```text
Thực hiện duy nhất hạng mục [C1.2] trong docs/KE_HOACH_VIBECODE.md.
Đọc AGENTS.md, mã liên quan và audit gần nhất trước khi sửa.

Mục tiêu: [hành vi cần đạt].
Đầu vào và kết quả mong đợi: [mẫu, dữ liệu và kết quả có căn cứ].
Ngoài phạm vi: [những việc chưa làm].
Tiêu chí nghiệm thu: [các điều kiện có thể kiểm tra].

Ghi trạng thái ban đầu và thay đổi có sẵn. Đề xuất phạm vi sửa,
triển khai, kiểm thử phù hợp, tự review, sửa phát hiện rồi ghi audit.
Không coi số test bằng 0 là PASS cho nghiệp vụ.
Giải thích luồng dữ liệu và 3 điểm tôi cần hiểu để tự bảo vệ phần này.
Dừng tại hạng mục này; chưa commit/push trong yêu cầu này.
```

Để yêu cầu kiểm tra thêm sau triển khai:

```text
Rà soát hạng mục [mã việc] dựa trên diff, tiêu chí nghiệm thu và dữ liệu
đối chứng. Đọc cả các chỗ gọi liên quan. Tìm tình huống làm sai kết quả,
mất dữ liệu hoặc báo thành công dù xử lý chưa đủ. Với mỗi phát hiện,
ghi vị trí, cách tái hiện, mức độ và kiểm tra cần thêm.
Chỉ kết luận theo bằng chứng đã xem/chạy; cập nhật audit tương ứng.
Nếu chỉ rà soát thì chưa sửa mã, chưa commit/push.
```

Khi audit PASS và muốn lưu mốc, yêu cầu rõ mã việc và phạm vi file cần commit. Kiểm tra lại nội dung chuẩn bị commit có khớp audit. Không dùng một lệnh “làm tiếp” để ngầm giao toàn bộ backlog hoặc tự đẩy GitHub.

## 7. Theo dõi tiến độ và điều chỉnh

Mỗi hạng mục ghi: mã, tiêu chí, trạng thái, trở ngại, đường dẫn audit, commit nếu có và việc tiếp theo. Trạng thái dùng: Chưa làm → Đang làm → Đang kiểm tra → PASS; hoặc FAIL/INCOMPLETE khi chưa đạt.

Cuối mỗi tuần, dành 20–30 phút xem lại:

- Có đầu ra nào chạy được và bản thân giải thích được?
- Audit nào còn thiếu bằng chứng hoặc lỗi chưa xử lý?
- Có giả định nghiệp vụ nào cần kỹ sư xác nhận?
- Lịch thực tế còn đủ không; cần bỏ mở rộng nào?
- Đã ghi được gì vào báo cáo tốt nghiệp?

| Tình huống | Cách điều chỉnh |
|---|---|
| Đến 15/11 chưa có người xác nhận mẫu | Tiếp tục nền kỹ thuật bằng dữ liệu tổng hợp; hẹn kỹ sư/giảng viên để chọn mẫu đơn giản hoặc nguồn có cấu trúc; ghi rõ nghiệp vụ còn thiếu |
| Đến 29/11 dữ liệu CAD quá khó | Thu hẹp loại block/nguồn; tăng thao tác người dùng chọn và xác nhận; thống nhất lại phạm vi với giảng viên |
| Đến 13/12 chưa có Excel từ luồng thật | Hoãn viewer, trang trí và ghép mã tự động; ưu tiên hoàn tất luồng C2 |
| Chậm hơn kế hoạch hai tuần | Cắt mẫu tủ thứ hai, viewer nâng cao, dashboard và AI tùy chọn; giữ kiểm tra, truy nguồn, lưu và xuất |
| Giảng viên bắt buộc tính năng AI | Chốt thí nghiệm nhỏ ngay trong tháng 11, dữ liệu và cách đo riêng; thay thế một phần mở rộng tương đương thay vì cộng việc vô hạn |
| Không đủ dữ liệu đánh giá | Ghi nghiên cứu trên mẫu giới hạn; công bố quan hệ giữa các mẫu; không tuyên bố dùng tốt cho mọi bản vẽ |
| Trường yêu cầu nộp sớm | Dời mốc chốt tính năng lên trước; giữ ít nhất vài tuần sửa báo cáo và tập demo theo lịch thực tế |

## 8. Việc bắt đầu ngay

Hạng mục đề xuất đầu tiên: C0.1 — kiểm tra khung dự án hiện có, lập danh sách thiếu và audit đúng phạm vi. Đây là việc kỹ thuật có thể làm trong khi chờ buổi trao đổi nghiệp vụ.

Việc người dùng chủ động sắp xếp cùng tuần: một buổi 30–45 phút với kỹ sư để xác nhận mẫu và cách đếm; một buổi trao đổi với giảng viên về phạm vi, AI và hạn nộp. Chưa có xác nhận thì đánh dấu đang chờ.

Đầu ra của tuần đầu cần nhỏ và rõ: nền ứng dụng được kiểm tra, câu hỏi nghiệp vụ có trạng thái trả lời, một mẫu bóc có căn cứ hoặc danh sách phần chưa xác nhận. Chưa bắt đầu đồng loạt tất cả các module.
