# VALUQUANT • Dashboard So Sánh & Chấm Điểm Chiến Lược Chứng Khoán

100% hạ tầng GitHub miễn phí (GitHub Actions + GitHub Pages).

## Hướng dẫn đưa lên chạy thật (3 bước)

1. **Tạo Repo & Upload code:**
   - Tạo 1 Repository mới trên GitHub (Public hoặc Private đều được, Public thì chạy GitHub Actions không giới hạn phút).
   - Đẩy toàn bộ các file này lên nhánh `main` (nhớ giữ thư mục `.github/workflows/` và `data/`).

2. **Chạy cào dữ liệu lần đầu & Bật Web:**
   - Vào tab **Actions** trên GitHub -> Chọn workflow **Update VN Stock Data** -> Bấm **Run workflow** (chờ ~30–60 giây để Python cào dữ liệu 5 năm của các mã trong `watchlist.json` vào thư mục `data/`).
   - Vào **Settings -> Pages -> Source: Deploy from a branch (`main` / `/ (root)`)** -> Save để lấy link Web Dashboard.

3. **Kích hoạt nút "Cập nhật dữ liệu" ngay trên Web Dashboard:**
   - Trên GitHub cá nhân: Vào **Settings (của tài khoản) -> Developer settings -> Personal access tokens -> Fine-grained tokens -> Generate new token**.
   - Chọn **Only select repositories** (chọn đúng repo này) -> Mục **Repository permissions -> Actions: Read and write**.
   - Mở link Web Dashboard, bấm biểu tượng **Bánh răng** góc trên phải, dán `username/ten-repo` và Token vào. Từ đó về sau anh chỉ cần bấm **Cập nhật dữ liệu** ngay trên Web!
