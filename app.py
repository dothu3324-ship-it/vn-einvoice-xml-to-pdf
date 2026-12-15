"""Ứng dụng Streamlit chuyển đổi nhiều file hóa đơn điện tử (.xml) sang bản in A4 & PDF."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from html_renderer import render_invoice_html
from pdf_exporter import (
    PDFExportError,
    create_pdf_zip_bytes,
    get_pdf_backend_info,
    html_to_pdf_bytes,
)
from xml_parser import (
    InvoiceData,
    build_safe_pdf_filename,
    format_vn_number,
    parse_invoice_xml,
)

SAMPLE_XML_PATH = Path(__file__).resolve().parent / "invoice.xml"


@dataclass
class ParsedFileEntry:
    """Lưu trữ kết quả parse của từng file XML đầu vào."""

    source_name: str
    raw_bytes: bytes
    invoice: InvoiceData
    pdf_filename: str


st.set_page_config(
    page_title="Chuyển đổi Hóa đơn Điện tử XML sang PDF A4",
    page_icon="🧾",
    layout="wide",
)


@st.cache_data(show_spinner=False, max_entries=200)
def _render_and_export_pdf_cached(
    raw_bytes: bytes,
    source_name: str,
    show_empty_fields: bool,
    show_border: bool,
) -> bytes:
    """Render HTML bản in A4 sạch và chuyển sang PDF (có cache theo nội dung & tùy chọn)."""
    invoice = parse_invoice_xml(raw_bytes, source_filename=source_name)
    html_for_pdf = render_invoice_html(
        invoice,
        show_empty_fields=show_empty_fields,
        show_border=show_border,
        for_preview=False,
    )
    return html_to_pdf_bytes(html_for_pdf)


def _load_inputs(uploaded_files, use_sample_xml: bool) -> list[tuple[str, bytes]]:
    """Thu thập danh sách `(tên_file, bytes)` từ file upload và/hoặc file mẫu."""
    inputs: list[tuple[str, bytes]] = []
    if uploaded_files:
        for file in uploaded_files:
            inputs.append((file.name, file.getvalue()))
    elif use_sample_xml and SAMPLE_XML_PATH.is_file():
        inputs.append((SAMPLE_XML_PATH.name, SAMPLE_XML_PATH.read_bytes()))
    return inputs


def _build_summary_rows(entries: list[ParsedFileEntry]) -> list[dict[str, str]]:
    """Tạo dữ liệu bảng tóm tắt hóa đơn tương thích `st.dataframe` (không phụ thuộc pandas)."""
    rows: list[dict[str, str]] = []
    for entry in entries:
        inv = entry.invoice
        buyer_name = inv.nm_ten or inv.nm_ho_ten or "(Khách lẻ)"
        signed_status = (
            f"Đã ký ({inv.seller_signature.signing_time_display or 'OK'})"
            if inv.seller_signature.is_signed
            else "Chưa có CKS"
        )
        rows.append(
            {
                "File XML": entry.source_name,
                "Ký hiệu": inv.ky_hieu,
                "Số HĐ": inv.so_hoa_don,
                "Ngày lập": inv.ngay_lap_raw,
                "Người bán": inv.nb_ten,
                "MST bán": inv.nb_mst,
                "Người mua": buyer_name,
                "Chưa thuế": inv.tong_tien_chua_thue,
                "Thuế GTGT": inv.tong_tien_thue,
                "Tổng thanh toán": inv.tong_tien_bang_so,
                "Chữ ký số": signed_status,
                "Tên file PDF": entry.pdf_filename,
            }
        )
    return rows


def main() -> None:
    st.title("🧾 Chuyển đổi Hóa đơn Điện tử (.xml) sang Bản in A4 & PDF")
    st.caption(
        "Đọc hàng loạt file XML hóa đơn điện tử Việt Nam, loại bỏ hoàn toàn hình nền "
        "`viewinvoice-bg.jpg`, xem trước chuẩn khổ giấy A4 và xuất PDF từng file hoặc nén `.zip`."
    )

    backend_id, backend_desc = get_pdf_backend_info()

    with st.sidebar:
        st.header("⚙️ Tùy chọn bản in")
        show_empty_fields = st.checkbox(
            "Hiển thị cả mục/cột trống (như mẫu gốc TCT)",
            value=False,
            help="Khi tắt, các dòng/cột không có dữ liệu như Mã cửa hàng, Số hộ chiếu... sẽ được ẩn cho bản in gọn hơn.",
        )
        show_border = st.checkbox(
            "Hiển thị khung viền đôi",
            value=True,
        )
        naming_option = st.radio(
            "Quy tắc đặt tên file PDF",
            options=("invoice_info", "source_filename"),
            format_func=lambda opt: (
                "{Ký hiệu}_{Số HĐ}_{MST bán}.pdf"
                if opt == "invoice_info"
                else "Theo tên file XML gốc"
            ),
        )

        st.divider()
        st.subheader("🖨️ Trạng thái xuất PDF")
        if backend_id is not None:
            st.success(f"Sẵn sàng: **{backend_desc}**")
        else:
            st.error(backend_desc)

        use_sample_xml = False
        if SAMPLE_XML_PATH.is_file():
            st.divider()
            use_sample_xml = st.checkbox(
                "Dùng thử với file mẫu `invoice.xml`",
                value=False,
                help="Tự động nạp file `invoice.xml` có sẵn khi chưa upload file nào.",
            )

    uploaded_files = st.file_uploader(
        "Chọn một hoặc nhiều file hóa đơn điện tử (.xml)",
        type=["xml"],
        accept_multiple_files=True,
    )

    raw_inputs = _load_inputs(uploaded_files, use_sample_xml)
    if not raw_inputs:
        st.info(
            "Hãy tải lên một hoặc nhiều file `.xml` hóa đơn điện tử ở khung phía trên để bắt đầu xem trước và xuất PDF."
        )
        return

    parsed_entries: list[ParsedFileEntry] = []
    parse_errors: list[tuple[str, str]] = []
    used_pdf_names: set[str] = set()

    for filename, raw_bytes in raw_inputs:
        try:
            invoice = parse_invoice_xml(raw_bytes, source_filename=filename)
            pdf_name = build_safe_pdf_filename(
                invoice,
                naming_mode=naming_option,
                existing_names=used_pdf_names,
            )
            used_pdf_names.add(pdf_name)
            parsed_entries.append(
                ParsedFileEntry(
                    source_name=filename,
                    raw_bytes=raw_bytes,
                    invoice=invoice,
                    pdf_filename=pdf_name,
                )
            )
        except Exception as exc:
            parse_errors.append((filename, str(exc)))

    if parse_errors:
        with st.expander(f"⚠️ Có {len(parse_errors)} file không đọc được", expanded=True):
            for fname, err in parse_errors:
                st.error(f"**{fname}**: {err}")

    if not parsed_entries:
        st.warning("Không có hóa đơn XML hợp lệ nào để hiển thị.")
        return

    # Chỉ số tổng hợp
    total_pre_tax = sum(e.invoice.tong_chua_thue_num for e in parsed_entries)
    total_vat = sum(e.invoice.tong_thue_num for e in parsed_entries)
    total_amount = sum(e.invoice.tong_thanh_toan_num for e in parsed_entries)

    col_m1, col_m2, col_m3, col_m4 = st.columns(4)
    col_m1.metric("Số hóa đơn hợp lệ", f"{len(parsed_entries)}")
    col_m2.metric("Tổng tiền chưa thuế", format_vn_number(round(total_pre_tax, 2), empty_default="0"))
    col_m3.metric("Tổng tiền thuế GTGT", format_vn_number(round(total_vat, 2), empty_default="0"))
    col_m4.metric("Tổng thanh toán", format_vn_number(round(total_amount, 2), empty_default="0"))

    # Bảng tóm tắt
    st.subheader("📋 Bảng tóm tắt hóa đơn đã đọc")
    st.dataframe(
        _build_summary_rows(parsed_entries),
        use_container_width=True,
        hide_index=True,
    )

    # Khu vực xuất gộp ZIP cho nhiều hóa đơn
    st.subheader("📦 Xuất hàng loạt (.zip)")
    zip_state_key = (
        tuple(
            (e.source_name, hashlib.sha256(e.raw_bytes).hexdigest(), e.pdf_filename)
            for e in parsed_entries
        ),
        show_empty_fields,
        show_border,
    )

    col_zip_btn, col_zip_dl = st.columns([1, 2])
    with col_zip_btn:
        generate_zip_clicked = st.button(
            f"Tạo file all_invoices.zip ({len(parsed_entries)} hóa đơn)",
            type="primary",
            disabled=(backend_id is None),
            use_container_width=True,
        )

    if generate_zip_clicked:
        progress_bar = st.progress(0, text="Đang kết xuất PDF...")
        pdf_bundle: list[tuple[str, bytes]] = []
        export_failures: list[str] = []

        for idx, entry in enumerate(parsed_entries, start=1):
            progress_bar.progress(
                idx / len(parsed_entries),
                text=f"Đang xử lý ({idx}/{len(parsed_entries)}): {entry.pdf_filename}",
            )
            try:
                pdf_bytes = _render_and_export_pdf_cached(
                    entry.raw_bytes,
                    entry.source_name,
                    show_empty_fields,
                    show_border,
                )
                pdf_bundle.append((entry.pdf_filename, pdf_bytes))
            except PDFExportError as exc:
                export_failures.append(f"{entry.source_name}: {exc}")

        progress_bar.empty()

        if pdf_bundle:
            zip_bytes = create_pdf_zip_bytes(pdf_bundle)
            st.session_state["zip_cache_key"] = zip_state_key
            st.session_state["zip_cache_bytes"] = zip_bytes
            st.session_state["zip_cache_count"] = len(pdf_bundle)

        if export_failures:
            for msg in export_failures:
                st.error(msg)

    with col_zip_dl:
        if st.session_state.get("zip_cache_key") == zip_state_key:
            zip_bytes = st.session_state["zip_cache_bytes"]
            count = st.session_state["zip_cache_count"]
            st.download_button(
                label=f"⬇️ Tải xuống all_invoices.zip ({count} file PDF)",
                data=zip_bytes,
                file_name="all_invoices.zip",
                mime="application/zip",
                use_container_width=True,
            )

    # Khu vực xem trước & tải từng hóa đơn
    st.divider()
    st.subheader("👁️ Xem trước bản in A4 & tải từng hóa đơn")

    option_labels = [
        f"{idx + 1}. {e.invoice.ky_hieu or '-'} / {e.invoice.so_hoa_don or '-'} — "
        f"{e.invoice.nb_ten or e.source_name} ({e.source_name})"
        for idx, e in enumerate(parsed_entries)
    ]
    selected_idx = st.selectbox(
        "Chọn hóa đơn cần xem trước:",
        options=range(len(parsed_entries)),
        format_func=lambda idx: option_labels[idx],
    )
    selected_entry = parsed_entries[selected_idx]

    preview_html = render_invoice_html(
        selected_entry.invoice,
        show_empty_fields=show_empty_fields,
        show_border=show_border,
        for_preview=True,
    )
    clean_print_html = render_invoice_html(
        selected_entry.invoice,
        show_empty_fields=show_empty_fields,
        show_border=show_border,
        for_preview=False,
    )

    col_dl_pdf, col_dl_html = st.columns(2)
    with col_dl_pdf:
        if backend_id is not None:
            try:
                single_pdf_bytes = _render_and_export_pdf_cached(
                    selected_entry.raw_bytes,
                    selected_entry.source_name,
                    show_empty_fields,
                    show_border,
                )
                st.download_button(
                    label=f"⬇️ Tải PDF ({selected_entry.pdf_filename})",
                    data=single_pdf_bytes,
                    file_name=selected_entry.pdf_filename,
                    mime="application/pdf",
                    use_container_width=True,
                )
            except PDFExportError as exc:
                st.error(str(exc))
        else:
            st.warning("Chưa có engine xuất PDF. Bạn vẫn có thể tải HTML sạch và in thành PDF từ trình duyệt.")

    with col_dl_html:
        html_filename = Path(selected_entry.pdf_filename).with_suffix(".html").name
        st.download_button(
            label=f"⬇️ Tải bản in HTML ({html_filename})",
            data=clean_print_html.encode("utf-8"),
            file_name=html_filename,
            mime="text/html",
            use_container_width=True,
        )

    components.html(preview_html, height=1120, scrolling=True)


if __name__ == "__main__":
    main()
