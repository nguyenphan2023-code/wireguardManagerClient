# Hướng dẫn WireGuard Manager

## Quy trình sử dụng khuyến nghị

Quy trình thường dùng: chọn hồ sơ backend -- [work] --> Nhập mật khẩu người dùng --> Kết nối --> Tải danh sách Client (chỉnh sửa trên thẻ Client) để điều khiển giao diện mạng.

Thực hiện theo thứ tự dưới đây khi thiết lập và quản lý máy chủ WireGuard:

1. **Cấu hình Settings.** Thiết lập các thư mục Output, Client, Backend và Backup. Kiểm tra URL dùng để tra cứu địa chỉ IPv4 công khai; chọn `curl` hoặc `wget` nếu cần kiểm tra IP công khai.
2. **Tạo Backend profile.** Nhập tên máy chủ, địa chỉ máy chủ, tên người dùng và cổng SSH, giao diện WireGuard cùng cổng lắng nghe. Chọn sử dụng cặp khóa WireGuard hiện có hoặc tạo cặp khóa mới. Cấu hình xác thực SSH bằng khóa nếu cần.
3. **Tạo Client profile.** Trong bảng Client, chọn backend rồi tạo một client hoặc sử dụng chế độ Batch. Kiểm tra địa chỉ được cấp, DNS, AllowedIPs và tùy chọn tạo khóa trước khi lưu.
4. **Kết nối máy chủ.** Mở Working, chọn Backend profile, kiểm tra thông tin SSH rồi nhấn **Connect**. Kết nối SSH thành công không tự động tải danh sách peer WireGuard; nhấn **LoadClient** khi muốn lấy danh sách peer.
5. **Quản lý và đồng bộ cấu hình.** Sử dụng bảng Working để kiểm tra peer và các tệp cấu hình trên máy chủ, thêm hoặc xóa peer, tạo hoặc lưu cấu hình máy chủ và khởi động lại WireGuard khi cần. Sử dụng bảng Client để tạo tệp cấu hình cho client.
6. **Kiểm tra cấu hình client.** Kiểm tra các tệp `.conf` đã tạo và chỉ chuyển chúng đến đúng thiết bị dự định sử dụng. Bảo vệ khóa riêng tư và mật khẩu sao lưu.
7. **Sao lưu dữ liệu ứng dụng.** Dùng **Backup Setting** để tạo bản sao ZIP thông thường của thư mục `store`, hoặc dùng **BackupWithEncrypt** để tạo ZIP mã hóa AES-256. Lưu mật khẩu mã hóa ở một nơi riêng biệt và an toàn.

Ứng dụng quản lý các profile cục bộ và sử dụng SSH để quản trị máy chủ WireGuard từ xa. Hãy kiểm tra kỹ backend và cấu hình đích trước khi áp dụng thay đổi hoặc khởi động lại dịch vụ WireGuard.

## Settings

- **Output folder:** Thư mục mặc định lưu các tệp được tạo.
- **Client folder:** Vị trí lưu dữ liệu Client profile và các thư mục client.
- **Backend folder:** Vị trí lưu dữ liệu Backend profile và các thư mục backend.
- **Backup folder:** Thư mục đích lưu các tệp sao lưu và tệp khôi phục mật khẩu. Sử dụng **Browse**, **UseCurrent** hoặc **Open** để quản lý vị trí này.
- **UrlForPublicIpv4Check:** URL được truy cập từ backend để kiểm tra địa chỉ IPv4 công khai. Lệnh sử dụng là `curl` hoặc `wget`.
- **UI style / Color mode:** Chọn Dark Mode hoặc White Mode và một trong các giao diện màu có sẵn.
- **Language:** Chọn ngôn ngữ giao diện ở thanh bên. Lựa chọn được lưu trong `store/setting.json`.
- **Save configuration:** Lưu các giá trị Settings hiện tại.
- **Backup Setting:** Tạo tệp ZIP thông thường chứa thư mục `store` của ứng dụng trong Backup folder. Tên tệp gồm dấu thời gian Unix theo sau bởi `_backup.zip`.
- **Fixing Current Folder:** Xem trước và cập nhật các đường dẫn `base_folder` đã lưu khi dữ liệu ứng dụng được chuyển sang thư mục gốc khác. Hãy kiểm tra phần xem trước trước khi áp dụng.

## BackupWithEncrypt

Mở **BackupWithEncrypt** trong Settings để tạo tệp ZIP được bảo vệ bằng mật khẩu.

### Phạm vi sao lưu

- **Source folder:** Thư mục cần sao lưu. Mặc định là thư mục `store` của ứng dụng.
- **Backup Specific backend:** Khi không chọn, toàn bộ thư mục nguồn được sao lưu. Khi chọn, hãy đánh dấu một hoặc nhiều Backend profile; chỉ dữ liệu profile liên quan được đưa vào vùng chuẩn bị sao lưu.
- **Select all / Select none:** Chọn tất cả hoặc bỏ chọn toàn bộ Backend profile trong danh sách.
- Bản sao lưu theo backend cụ thể bao gồm tệp JSON của mỗi backend được chọn, thư mục backend theo `base_folder` đã cấu hình (nếu thư mục đó tồn tại), và các tệp JSON Client profile liên kết với backend đó. Các tệp nằm bên trong thư mục backend được sao chép đệ quy.
- Khi bật **Backup Specific backend**, bắt buộc phải chọn ít nhất một Backend profile.

### Tùy chọn tệp nén và mật khẩu

- **Archive method:** Chọn **7-Zip** hoặc **WinRAR**. Chương trình tương ứng phải được cài đặt hoặc được chọn thủ công.
- **Executable path:** Ứng dụng tự dò tìm vị trí cài đặt phổ biến nếu có thể. Dùng **Browse** nếu không tìm thấy tệp thực thi.
- **Password length:** Đặt độ dài mật khẩu được tạo trong khoảng 6 đến 80 ký tự. Mặc định là 16.
- **Uppercase / Lowercase / Use Number / Use Symbol:** Chọn các nhóm ký tự được phép xuất hiện trong mật khẩu. Mỗi khi thay đổi tùy chọn, mật khẩu sẽ được tạo lại ngay. Nếu bỏ chọn cả bốn tùy chọn, **Use Number** sẽ tự động được bật để bộ tạo mật khẩu luôn có ít nhất một nhóm ký tự.
- **Output password:** Hiển thị mật khẩu được tạo. Dùng **Generate new** để tạo mật khẩu khác hoặc **Copy** để sao chép.
- **Password for encrypt:** Mật khẩu thực tế được dùng để mã hóa tệp sao lưu. Ban đầu trường này nhận giá trị từ mật khẩu được tạo và có thể chỉnh sửa thủ công. **Show** bật/tắt hiển thị mật khẩu.
- **SaveRecovery:** Lưu mật khẩu hiện tại trong trường Password for encrypt thành tệp văn bản thuần trong Backup folder đã cấu hình. Tên tệp dựa trên dấu thời gian Unix và kết thúc bằng `_recoverypass`. Nếu tên tệp đã tồn tại, ứng dụng sẽ thêm hậu tố số. Tệp này không được mã hóa; hãy bảo vệ khỏi truy cập trái phép.
- **Open backup folder:** Mở Backup folder đã cấu hình bằng trình quản lý tệp của hệ điều hành.
- **Create encrypted ZIP backup:** Tạo tệp ZIP mã hóa trong Backup folder. Tên tệp gồm dấu thời gian Unix theo sau bởi `_backup.zip`.
- **Cancel:** Đóng hộp thoại mà không tạo tệp sao lưu.

Tệp nén sử dụng mã hóa ZIP AES-256. Mở bằng 7-Zip hoặc WinRAR và nhập mật khẩu khi được yêu cầu; trình giải nén ZIP tích hợp của Windows có thể không hỗ trợ chế độ mã hóa này. Hãy giữ mật khẩu an toàn. Nếu mất mật khẩu và không có bản khôi phục, không thể giải mã tệp sao lưu.

Mật khẩu được truyền cho tiến trình của chương trình nén đã chọn. Tránh tạo bản sao lưu mã hóa khi người dùng hoặc tiến trình không đáng tin cậy có thể xem các tham số dòng lệnh trên cùng máy tính. Tệp `*_recoverypass` chứa mật khẩu ở dạng văn bản có thể đọc được; hãy lưu trữ an toàn, không đưa tệp này vào bản sao lưu không đáng tin cậy và không chia sẻ cùng tệp ZIP đã mã hóa.

## Backend

Bảng Backend lưu các profile máy chủ. Hãy tạo profile trước khi tạo Client profile cho máy chủ đó.

- Nhập tên profile, IP/host máy chủ, giao diện WireGuard và cổng lắng nghe, địa chỉ giao diện máy chủ cùng thông tin kết nối SSH.
- Cấu hình tên người dùng SSH, cổng và tùy chọn xác thực bằng khóa riêng SSH. **Priority Key** trong Working điều khiển việc SSH có sử dụng khóa riêng đã chọn hay không; trường Password vẫn được dùng cho các lệnh sudo.
- Với khóa WireGuard, chọn chế độ sử dụng khóa hiện có hoặc tạo khóa mới. Khi sử dụng cặp khóa có sẵn, khóa công khai và khóa riêng phải khớp nhau.
- Sử dụng các thao tác của profile để tạo, chỉnh sửa, nhân bản, xóa, xem thông tin, mở thư mục backend hoặc mở profile trong Working.
- **Check** có thể truy vấn địa chỉ IPv4 công khai của backend. Backend phải được kết nối trong Working và URL/công cụ tra cứu phải được cấu hình trong Settings.
- Xóa Backend profile sẽ xóa bản ghi profile; thư mục backend của profile được giữ lại.

## Working: SSH và WireGuard

1. Chọn Backend profile. Kiểm tra IP/host, cổng SSH, tên người dùng, mật khẩu và đường dẫn khóa riêng SSH nếu có.
2. Nhấn **Connect** để thiết lập kết nối SSH. Dùng **Disconnect** để đóng phiên kết nối. Lưu ý : Cần mật khẩu của tài khoản ssh , cần để sử dụng với lệnh " sudo " mới hoạt động được với . Nếu đăng nhập bằng tài khoản root thì cần disable " Dùng sudo " của " hồ sơ máy chủ "
3. Nhấn **LoadClient** để tải danh sách peer WireGuard đang hoạt động. Chỉ kết nối SSH thì chưa tải danh sách peer.
4. Sử dụng các ô chọn peer và thao tác tương ứng để làm mới, xuất, thêm hoặc xóa peer. Kiểm tra các peer đã chọn trước khi thực hiện thay đổi trên máy chủ.
5. Dùng **Load config files** để xem các tệp cấu hình từ xa. Sử dụng các thao tác tệp có sẵn để xem hoặc tải xuống.
6. Dùng **Generate server config** để tạo cấu hình máy chủ từ xa. **Restart WireGuard** áp dụng/khởi động lại giao diện đã cấu hình; chỉ sử dụng sau khi đã kiểm tra cấu hình.
7. **SaveRunningConfig** lưu cấu hình đang chạy về máy cục bộ. **sshAuthen** mở quy trình xác thực SSH bằng khóa công khai để nối thêm khóa công khai đã chọn vào tệp `authorized_keys` của người dùng từ xa; các mục hiện có được giữ nguyên.
8. **SSH Terminal** mở terminal tương tác có PTY. Terminal hỗ trợ thao tác phổ biến với Bash, Zsh và Fish cùng hiển thị ANSI. Đây là terminal phục vụ các tác vụ thông thường, không phải bản triển khai đầy đủ mọi tính năng của xterm.
9. Dùng **Hide Logs / Show Logs** để thu gọn hoặc hiển thị lại bảng nhật ký.
10. " Xóa Peer " cần phải chọn vào checkbox thì bấm nút xóa " Peer " mới được , chọn bằng chuột và có highlight sẽ không hoạt động.

Các điều khiển cần kết nối SSH sẽ bị vô hiệu hóa cho đến khi kết nối được thiết lập. Nếu kết nối bị ngắt, hãy kết nối lại trước khi chạy các thao tác từ xa.

## Client

Bảng Client lưu các Client profile liên kết với Backend profile.

- Chọn Backend profile để lọc danh sách client.
- Dùng **Load** để tải lại danh sách, **New** để tạo profile, **Edit** để chỉnh sửa profile đang chọn và **Duplicate** để tạo bản sao.
- **Delete** xóa profile được chọn cùng thư mục client và các tệp khóa liên quan sau khi xác nhận.
- **Enable / Disable** thay đổi việc các profile được chọn có được đưa vào mặc định trong những thao tác tạo cấu hình liên quan hay không.
- **Generate client config** tạo tệp `.conf` cho các profile được chọn; nếu không có profile nào được chọn thì sử dụng các profile đang bật.
- **Generate server config** tạo tệp cấu hình máy chủ cục bộ cho Backend profile liên quan.
- **Fix client config** chuyển đổi địa chỉ client được chọn và AllowedIPs liên quan khi thay đổi subnet backend. Chọn client thuộc cùng một backend và kiểm tra phương án chuyển đổi trước khi xác nhận.
- Dùng ô chọn từng profile hoặc **Select all profiles** để thao tác theo nhóm. Menu chuột phải và thao tác **Open base folder** mở thư mục dữ liệu của client.

### Tạo Client profile ở chế độ Single và Batch

- Chế độ **Single** tạo một Client profile.
- Chế độ **Batch** cho phép chọn backend, số thứ tự profile bắt đầu, dải địa chỉ client, DNS, số giây PersistentKeepalive và AllowedIPs bổ sung nếu cần. Kiểm tra phần xem trước và các ô kế thừa trước khi tạo hàng loạt.
- Mỗi profile có thể tự tạo một cặp khóa WireGuard riêng khi bật **Generate key pair on create**.
- Quá trình tạo hàng loạt hiển thị tiến độ và làm mới danh sách Client sau khi hoàn tất. Hãy kiểm tra dải địa chỉ và số lượng trước khi tạo một batch lớn.
- Trường "AllowedIps dành cho máy khách " khi tạo file cấu hình dành cho wireguard client tunnel : " Trong file cấu hình của tunnel : nó tương ứng với trường "AllowedIPs" của [Peer] ( trong file cấu hình tunnel của khách thì Peer chính là wireguard backend server)

## Unity: Key Generator

Mở **Key Generator** từ bảng Unity.

- Chế độ **Single** tạo một cặp khóa WireGuard. Bạn cũng có thể nhập khóa riêng; khóa công khai tương ứng sẽ được suy ra tự động. Dùng các nút Show/Hide và Copy khi cần. **SaveCurrentPair** ghi `client_private.key` và `client_public.key` vào thư mục output đã chọn.
- Chế độ **Multiple** tạo số lượng cặp khóa độc lập theo yêu cầu. Ứng dụng tạo thư mục batch có dấu thời gian, bên trong là các thư mục con được đánh số, mỗi thư mục chứa một cặp khóa riêng gồm `client_private.key` và `client_public.key`.
- Giữ bí mật các tệp khóa riêng. Không gửi khóa riêng cho người dùng hoặc thiết bị khác, trừ khi thiết bị đó là chủ sở hữu dự định của khóa.

## Dữ liệu, sao lưu và khôi phục

- Ứng dụng lưu các tệp JSON profile cùng những tệp khóa/cấu hình liên quan trong các thư mục đã cấu hình. Mặc định, kho profile nằm trong thư mục `store` thuộc thư mục làm việc hiện tại của ứng dụng.
- Bản sao lưu **Backup Setting** thông thường chứa thư mục `store`. **BackupWithEncrypt** có thể sao lưu toàn bộ thư mục nguồn đã chọn hoặc một phần dữ liệu profile liên quan đến backend được chọn.
- Để khôi phục, hãy đóng ứng dụng, giải nén bản sao lưu bằng công cụ tương thích và chép các tệp vào đúng vị trí dữ liệu của ứng dụng. Nếu ứng dụng đã được chuyển sang vị trí khác, dùng **Fixing Current Folder** để kiểm tra và cập nhật các đường dẫn đã lưu.
- Nên giữ ít nhất một bản sao lưu trên thiết bị khác với máy tính đang quản lý. Hãy thử mở tệp nén và kiểm tra nội dung trước khi phụ thuộc vào bản sao lưu đó.
- Tệp khôi phục mật khẩu là văn bản thuần. Nếu có thể, hãy lưu riêng với tệp ZIP mã hóa và giới hạn quyền truy cập cho người đáng tin cậy.

## Khắc phục sự cố

- **Connect không thành công:** Kiểm tra địa chỉ máy chủ, cổng SSH, tên người dùng, phương thức xác thực, quy tắc firewall và dịch vụ SSH. Xác nhận tệp khóa riêng SSH đã chọn có thể đọc được và được máy chủ chấp nhận.
- **Các thao tác trong Working bị vô hiệu hóa:** Trước tiên hãy kết nối với backend đã chọn. Kết nối lại nếu phiên SSH đã bị ngắt.
- **Không thấy peer:** Sau khi kết nối, nhấn **LoadClient** và xác nhận WireGuard đang chạy trên giao diện đã chọn.
- **Kiểm tra IPv4 công khai thất bại:** Kiểm tra URL và tùy chọn `curl`/`wget` trong Settings, đồng thời xác minh backend có thể truy cập URL đó.
- **Không tạo được bản sao lưu mã hóa:** Xác nhận tệp thực thi 7-Zip hoặc WinRAR đã chọn tồn tại và Backup folder có quyền ghi. Dùng đúng chương trình nén để mở tệp ZIP AES-256 vừa tạo.
- **Không tìm thấy mật khẩu sao lưu:** Kiểm tra xem tệp `*_recoverypass` tương ứng đã được lưu hay chưa. Nếu không còn mật khẩu và cũng không có bản khôi phục, không thể giải mã tệp ZIP.
- **Profile vẫn trỏ đến vị trí cũ:** Dùng **Fixing Current Folder**, kiểm tra các thay đổi đường dẫn được đề xuất và chỉ áp dụng khi phần xem trước chính xác.

## Tệp trợ giúp

Bảng Help tải `help_en.md` hoặc `help_vi.md` từ thư mục làm việc hiện tại của ứng dụng. Hãy đặt tệp Markdown ngôn ngữ tương ứng bên cạnh ứng dụng khi sử dụng bảng Help. Bạn có thể chỉnh sửa các tệp này để tùy biến tài liệu hướng dẫn.
