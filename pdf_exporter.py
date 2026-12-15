"""Bộ chuyển đổi HTML bản in hóa đơn sang PDF (bytes) và đóng gói `.zip`.

Thứ tự ưu tiên backend:
1. WeasyPrint (tối ưu cho Streamlit Cloud / Linux với `packages.txt`).
2. Playwright Chromium headless (nếu đã cài sẵn trong môi trường).
3. Microsoft Edge / Google Chrome / Chromium headless CLI trên máy local.
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path


class PDFExportError(RuntimeError):
    """Lỗi khi không thể kết xuất HTML sang PDF."""


def _try_import_weasyprint():
    """Thử nạp WeasyPrint; trả về module hoặc None nếu thiếu thư viện hệ thống."""
    try:
        import weasyprint  # type: ignore

        return weasyprint
    except (ImportError, OSError):
        return None


def _find_headless_browser() -> str | None:
    """Tìm đường dẫn Edge/Chrome/Chromium khả dụng trên hệ thống (dự phòng cho máy local)."""
    candidates = [
        "msedge",
        "chrome",
        "google-chrome",
        "chromium",
        "chromium-browser",
    ]
    for cmd in candidates:
        found = shutil.which(cmd)
        if found:
            return found

    if os.name == "nt":
        windows_paths = [
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
            / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
            / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("LocalAppData", ""))
            / "Google/Chrome/Application/chrome.exe",
        ]
        for path in windows_paths:
            if path.is_file():
                return str(path)
    return None


def _playwright_available() -> bool:
    """Kiểm tra nhanh xem playwright có khả dụng không."""
    try:
        import playwright.sync_api  # type: ignore  # noqa: F401

        return True
    except ImportError:
        return False


def get_pdf_backend_info() -> tuple[str | None, str]:
    """Trả về `(backend_id, mô_tả_thân_thiện)` của engine xuất PDF đang sẵn sàng."""
    if _try_import_weasyprint() is not None:
        return "weasyprint", "WeasyPrint (khuyên dùng cho Streamlit Cloud & Linux)"

    if _playwright_available():
        return "playwright", "Playwright Chromium headless"

    browser = _find_headless_browser()
    if browser:
        return "browser_cli", f"Trình duyệt headless local ({Path(browser).name})"

    return (
        None,
        "Chưa tìm thấy engine xuất PDF. Trên Linux/Streamlit Cloud cần `weasyprint` + "
        "`packages.txt`; trên Windows cần cài GTK3 cho WeasyPrint hoặc có sẵn Microsoft Edge/Chrome.",
    )


def _export_with_weasyprint(html_content: str) -> bytes:
    weasyprint = _try_import_weasyprint()
    if weasyprint is None:
        raise PDFExportError("WeasyPrint chưa sẵn sàng trong môi trường này.")
    try:
        return weasyprint.HTML(string=html_content).write_pdf()
    except Exception as exc:
        raise PDFExportError(f"Lỗi WeasyPrint khi xuất PDF: {exc}") from exc


def _export_with_playwright(html_content: str) -> bytes:
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except ImportError as exc:
        raise PDFExportError("Playwright chưa được cài đặt.") from exc

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.set_content(html_content, wait_until="load")
                return page.pdf(
                    format="A4",
                    print_background=True,
                    prefer_css_page_size=True,
                )
            finally:
                browser.close()
    except Exception as exc:
        raise PDFExportError(f"Lỗi Playwright khi xuất PDF: {exc}") from exc


def _export_with_browser_cli(html_content: str, browser_path: str) -> bytes:
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_root = Path(tmp_dir)
        html_path = tmp_root / "invoice.html"
        pdf_path = tmp_root / "invoice.pdf"
        user_data_dir = tmp_root / "profile"
        html_path.write_text(html_content, encoding="utf-8")

        cmd = [
            browser_path,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--no-first-run",
            "--no-default-browser-check",
            "--no-pdf-header-footer",
            f"--user-data-dir={user_data_dir}",
            f"--print-to-pdf={pdf_path}",
            html_path.as_uri(),
        ]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if not pdf_path.is_file() or pdf_path.stat().st_size == 0:
            # Thử lại với cờ `--headless` cũ cho các bản Chromium/Edge đời cũ hơn
            cmd[1] = "--headless"
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )

        if not pdf_path.is_file() or pdf_path.stat().st_size == 0:
            err_msg = (result.stderr or result.stdout or "").strip()
            raise PDFExportError(
                f"Trình duyệt headless không xuất được PDF (mã thoát {result.returncode}): {err_msg}"
            )
        return pdf_path.read_bytes()


def html_to_pdf_bytes(html_content: str) -> bytes:
    """Chuyển chuỗi HTML bản in hóa đơn sang nội dung PDF (`bytes`).

    Raises:
        PDFExportError: Nếu không có backend xuất PDF nào hoạt động.
    """
    errors: list[str] = []

    if _try_import_weasyprint() is not None:
        try:
            return _export_with_weasyprint(html_content)
        except PDFExportError as exc:
            errors.append(str(exc))

    if _playwright_available():
        try:
            return _export_with_playwright(html_content)
        except PDFExportError as exc:
            errors.append(str(exc))

    browser_path = _find_headless_browser()
    if browser_path:
        try:
            return _export_with_browser_cli(html_content, browser_path)
        except PDFExportError as exc:
            errors.append(str(exc))

    detail = " | ".join(errors) if errors else "Không tìm thấy WeasyPrint, Playwright hoặc Chrome/Edge headless."
    raise PDFExportError(
        f"Không thể xuất file PDF. Chi tiết: {detail}. "
        "Hãy kiểm tra cài đặt WeasyPrint + thư viện hệ thống trong `packages.txt`."
    )


def create_pdf_zip_bytes(pdf_entries: list[tuple[str, bytes]]) -> bytes:
    """Đóng gói danh sách `(tên_file_pdf, pdf_bytes)` thành file `.zip` trong bộ nhớ."""
    buffer = io.BytesIO()
    used_names: set[str] = set()

    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for filename, content in pdf_entries:
            base = Path(filename).stem or "hoa_don"
            ext = Path(filename).suffix or ".pdf"
            unique_name = f"{base}{ext}"
            counter = 2
            while unique_name.lower() in used_names:
                unique_name = f"{base}_{counter}{ext}"
                counter += 1
            used_names.add(unique_name.lower())
            zf.writestr(unique_name, content)

    buffer.seek(0)
    return buffer.getvalue()
