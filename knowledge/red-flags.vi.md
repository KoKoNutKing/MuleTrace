---
source: internal
doc: Danh mục dấu hiệu đáng ngờ MuleTrace
url: ""
lang: vi
---

<!-- DRAFT. Bản tiếng Việt tương ứng với knowledge/red-flags.md. Giữ nguyên mã RF-CODE
     đồng bộ với docs/redflag-table.md và các detector trong detectors/. -->

## RF-STRUCT: Chia nhỏ giao dịch ngay dưới ngưỡng

Nhiều giao dịch chuyển tiền có giá trị sát dưới ngưỡng báo cáo hoặc ngưỡng xác thực sinh
trắc học được thực hiện liên tiếp trong vài giờ, nhằm tránh kích hoạt kiểm soát tự động.
Hành vi chia nhỏ giao dịch là dấu hiệu điển hình của phương thức structuring và được kiểm
tra bởi detector `structuring`.

## RF-PASS: Chuyển tiền đi ngay sau khi nhận

Tiền vừa ghi có vào tài khoản đã lập tức được chuyển đi trong vài phút, để lại số dư gần
bằng không. Đây là đặc trưng của tài khoản trung gian (mule account) chỉ dùng để luân
chuyển dòng tiền qua nhiều lớp nhằm cản trở truy vết. Được kiểm tra bởi detector
`rapid_pass_through`.

## RF-FANOUT: Phân tán tiền tới nhiều đối tác mới

Một tài khoản chuyển tiền tới nhiều tài khoản thụ hưởng chưa từng giao dịch trước đó trong
khung thời gian ngắn. Mô hình phân tán (fan-out) thường xuất hiện ngay sau khi nhận tiền
lừa đảo để chia dòng tiền sang nhiều tài khoản trung gian. Được kiểm tra bởi detector
`fan_out`.

## RF-FANIN: Gom tiền từ nhiều người gửi

Nhiều tài khoản không có mối liên hệ rõ ràng đồng loạt chuyển tiền về một tài khoản gom
trong thời gian ngắn. Mô hình gom tiền (fan-in) thường là bước tập trung dòng tiền từ
nhiều nạn nhân hoặc nhiều tài khoản trung gian cấp dưới. Được kiểm tra bởi detector
`fan_in`.

## RF-SCATTER: Phân tán rồi gom lại (scatter-gather)

Dòng tiền từ một tài khoản nguồn được chia qua nhiều tài khoản trung gian khác nhau rồi
sau đó gom lại về một tài khoản đích trong cùng khung thời gian. Mô hình scatter-gather
kết hợp phân tán và gom tiền để che giấu quan hệ trực tiếp giữa nguồn và đích. Được kiểm
tra bởi detector `scatter_gather`.

## RF-CYCLE: Dòng tiền chạy vòng tròn

Tiền đi qua một chuỗi tài khoản trung gian rồi quay trở lại chính tài khoản xuất phát trong
thời gian ngắn. Dòng tiền vòng tròn (round-tripping) thường dùng để tạo doanh số giả, thử
luồng trung gian hoặc che giấu nguồn gốc tiền. Được kiểm tra bởi detector `cycle`.

## RF-SHARED: Dùng chung thiết bị, số điện thoại hoặc địa chỉ IP

Nhiều tài khoản đứng tên các cá nhân khác nhau nhưng cùng đăng nhập hoặc thực hiện giao
dịch từ một thiết bị, số điện thoại hoặc địa chỉ IP. Đây là dấu hiệu cho thấy một đối
tượng hoặc nhóm đang điều khiển tập trung mạng lưới tài khoản trung gian. Được kiểm tra
bởi detector `shared_device`.

## RF-DORMANT: Tài khoản ngủ đông bỗng phát sinh giao dịch lớn

Tài khoản gần như không hoạt động trong thời gian dài bất ngờ nhận và chuyển đi liên tiếp
nhiều khoản tiền lớn. Tài khoản ngủ đông thường bị mua bán, thuê mượn hoặc chiếm đoạt để
làm lớp trung chuyển ngắn hạn. Dấu hiệu chỉ tra cứu tri thức (không có detector riêng).

## RF-PROFILE: Giao dịch bất thường so với hồ sơ khách hàng

Quy mô, tần suất hoặc giá trị giao dịch vượt xa nghề nghiệp, thu nhập khai báo hay lịch sử
giao dịch thông thường mà không có chứng từ giải trình hợp lý. Điều tra viên cần đối chiếu
hồ sơ KYC cùng các dấu hiệu chia nhỏ giao dịch. Dấu hiệu chỉ tra cứu tri thức.

## RF-CASH: Giao dịch tiền mặt lớn không rõ nguồn gốc

Nộp hoặc rút tiền mặt giá trị lớn lặp lại nhiều lần nhưng không tương xứng với hoạt động
kinh doanh thực tế, thường diễn ra sát trước hoặc sau các giao dịch chuyển khoản. Nhằm
cắt đứt dấu vết điện tử ở khâu đặt tiền hoặc hòa nhập. Dấu hiệu chỉ tra cứu tri thức.

## RF-CRYPTO: Chuyển nhanh sang tài sản ảo hoặc giao dịch P2P

Tiền chuyển vào từ nhiều nguồn không liên quan được chuyển nhanh tới các đầu mối giao dịch
P2P hoặc sàn tài sản ảo để thoát khỏi hệ thống ngân hàng nội địa. Bước chuyển sang tài sản
ảo làm tăng độ khó cho việc truy vết và thu hồi tài sản. Dấu hiệu chỉ tra cứu tri thức.

## RF-NOMINEE: Tài khoản đứng tên hộ hoặc cho thuê

Tài khoản do người đứng tên hộ mở rồi bàn giao thông tin đăng nhập, SIM hoặc thiết bị xác
thực cho người khác sử dụng để nhận phí. Tài khoản thuê mượn là hạ tầng phổ biến của các
mạng lưới rửa tiền và lừa đảo. Dấu hiệu chỉ tra cứu tri thức.

## RF-OFFSHORE: Chuyển tiền xuyên biên giới qua công ty bình phong

Chuyển tiền ra nước ngoài cho pháp nhân mới thành lập hoặc khu vực rủi ro cao với nội dung
thanh toán mơ hồ và không có hóa đơn, hợp đồng thương mại thực chất. Thường kết hợp với
các bước luân chuyển nội địa. Dấu hiệu chỉ tra cứu tri thức.
