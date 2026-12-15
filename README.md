# Ứng dụng Chuyển đổi Hóa đơn Điện tử XML sang Bản in A4 & PDF

Ứng dụng Streamlit giúp đọc nhiều file hóa đơn điện tử Việt Nam (`.xml`) theo chuẩn Thông tư 78 / Nghị định 123, render thành bản in A4 sạch đẹp (**loại bỏ hoàn toàn hình nền `viewinvoice-bg.jpg` và tài nguyên cục bộ dễ lỗi 404**), xem trước trực tiếp trên trình duyệt, xuất PDF từng hóa đơn và tải gộp thành `all_invoices.zip`.

---

## 1. Cấu trúc dự án

```text
tai_pdf_dau_vao/
├── app.py              # Giao diện Streamlit (upload nhiều XML, bảng tóm tắt, xem trước A4, tải PDF/ZIP)
├── xml_parser.py       # Parse XML an toàn (UTF-8, namespace chữ ký số), định dạng số & ngày chuẩn Việt Nam
├── html_renderer.py    # Kết xuất HTML + CSS inline chuẩn A4 (không ảnh nền ngoài, chữ ký số & QR SVG)
├── pdf_exporter.py     # Xuất PDF (ưu tiên WeasyPrint, dự phòng Playwright / Edge / Chrome headless) & nén ZIP
├── requirements.txt    # Thư viện Python cho cả local và Streamlit Cloud
├── packages.txt        # Thư viện hệ thống Debian cho WeasyPrint & font tiếng Việt trên Streamlit Cloud
├── .gitignore          # Loại trừ file tạm, venv, PDF/ZIP đầu ra khi đẩy lên GitHub
└── README.md           # Hướng dẫn sử dụng và deploy
```

---

## 2. Cơ chế tương thích Local & Streamlit Cloud

- **Trên Streamlit Cloud (Linux/Debian)**:
  - `requirements.txt` cài đặt `streamlit`, `weasyprint`, `segno`.
  - `packages.txt` cài đặt các thư viện gốc (`libpango-1.0-0`, `libpangocairo-1.0-0`, `libpangoft2-1.0-0`, `libharfbuzz0b`, `libharfbuzz-subset0`, `shared-mime-info`, `fontconfig`) cùng font `fonts-liberation` và `fonts-dejavu-core` để hiển thị tiếng Việt có dấu chuẩn xác khi xuất PDF bằng **WeasyPrint**.
- **Trên máy Local (Windows / macOS)**:
  - Nếu máy đã cài thư viện GTK3/Pango cho WeasyPrint, ứng dụng dùng trực tiếp **WeasyPrint**.
  - Nếu trên Windows chưa cài GTK3 cho WeasyPrint, `pdf_exporter.py` tự động chuyển sang backend dự phòng **Playwright** hoặc **Microsoft Edge / Google Chrome headless** có sẵn trên máy để vẫn xuất được PDF mà không lỗi.

---

## 3. Hướng dẫn chạy thử trên máy Local (Windows)

### Bước 1: Mở Terminal tại thư mục dự án
```powershell
cd D:\Software\tai_pdf_dau_vao
```

### Bước 2: Tạo và kích hoạt môi trường ảo
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
*(Nếu PowerShell báo chặn script, chạy `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` rồi kích hoạt lại.)*

### Bước 3: Cài đặt thư viện Python
```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```
> **Lưu ý trên Windows:** Khi cài `weasyprint`, pip vẫn cài gói Python bình thường nhưng nếu máy chưa có GTK3/Pango Runtime thì ứng dụng sẽ tự động dùng Microsoft Edge hoặc Google Chrome có sẵn trên Windows để xuất PDF. Nếu bạn muốn dùng WeasyPrint trực tiếp trên Windows, có thể cài thêm GTK3 Runtime (từ MSYS2/WeasyPrint Windows docs) hoặc cài `playwright` (`pip install playwright` và `playwright install chromium`).

### Bước 4: Khởi chạy ứng dụng Streamlit
```powershell
streamlit run app.py
```
Trình duyệt sẽ mở địa chỉ `http://localhost:8501`. Bạn có thể tick **"Dùng thử với file mẫu `invoice.xml`"** ở thanh bên trái (nếu có file `invoice.xml` trong thư mục) hoặc kéo-thả nhiều file `.xml` hóa đơn để kiểm tra xem trước bản in và tải PDF / `all_invoices.zip`.

---

## 4. Hướng dẫn đưa lên GitHub và Deploy lên Streamlit Community Cloud

### Bước 1: Đưa mã nguồn lên GitHub
1. Tạo một repository mới trên GitHub (ví dụ: `vn-einvoice-xml-to-pdf`), có thể để Public hoặc Private.
2. Tại thư mục dự án, khởi tạo Git và push code:
   ```powershell
   git init
   git add app.py xml_parser.py html_renderer.py pdf_exporter.py requirements.txt packages.txt .gitignore README.md
   git commit -m "Initial commit: VN e-invoice XML to A4 PDF converter"
   git branch -M main
   git remote add origin https://github.com/<ten-tai-khoan>/<ten-repo>.git
   git push -u origin main
   ```
   *(Đảm bảo `requirements.txt` và `packages.txt` nằm ngay tại thư mục gốc của repository).*

### Bước 2: Deploy lên Streamlit Community Cloud
1. Truy cập https://share.streamlit.io/ và đăng nhập bằng tài khoản GitHub.
2. Nhấn **Create app** (hoặc **New app**).
3. Chọn:
   - **Repository**: `<ten-tai-khoan>/<ten-repo>`
   - **Branch**: `main`
   - **Main file path**: `app.py`
4. Nhấn **Deploy!**.
5. Chờ vài phút để Streamlit Cloud cài đặt các gói trong `packages.txt` và `requirements.txt`. Sau khi khởi động xong, mục **Trạng thái xuất PDF** ở sidebar sẽ hiển thị `Sẵn sàng: WeasyPrint (khuyên dùng cho Streamlit Cloud & Linux)`.
