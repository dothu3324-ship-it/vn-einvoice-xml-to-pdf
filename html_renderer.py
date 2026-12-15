"""Trình kết xuất HTML bản in hóa đơn điện tử chuẩn A4.

Tự chứa hoàn toàn (self-contained HTML + CSS inline), không phụ thuộc ảnh nền
`viewinvoice-bg.jpg`, `sign-check.jpg` hay `details.js`, tối ưu cho cả xem trước
trình duyệt và xuất PDF qua WeasyPrint / Chromium.
"""

from __future__ import annotations

import html
import io

from xml_parser import InvoiceData, InvoiceItem

try:
    import segno  # type: ignore
except ImportError:  # pragma: no cover - tùy chọn nếu chưa cài segno
    segno = None


_CHECKMARK_SVG = """
<svg class="sign-check-svg" viewBox="0 0 64 64" width="54" height="54" aria-hidden="true">
  <circle cx="32" cy="32" r="28" fill="none" stroke="#23b709" stroke-width="4" opacity="0.28"/>
  <path d="M18 33 L28 43 L47 22" fill="none" stroke="#23b709" stroke-width="5"
        stroke-linecap="round" stroke-linejoin="round" opacity="0.35"/>
</svg>
""".strip()


def _esc(value: str | None) -> str:
    """Escape HTML an toàn cho dữ liệu text."""
    return html.escape(value or "", quote=True)


def _render_qr_svg(qr_content: str) -> str:
    """Tạo inline SVG cho mã QR nếu có nội dung và thư viện `segno` khả dụng."""
    if not qr_content or segno is None:
        return ""
    try:
        qr = segno.make(qr_content, error="m")
        buf = io.BytesIO()
        qr.svg(buf, xmldecl=False, scale=2.2, border=1, dark="#000000")
        return buf.getvalue().decode("utf-8")
    except Exception:
        return ""


def _render_info_row(label: str, value: str, *, show_if_empty: bool = False) -> str:
    """Render một dòng thông tin người bán / người mua."""
    cleaned = (value or "").strip()
    if not cleaned and not show_if_empty:
        return ""
    return (
        '<li>'
        '<div class="data-item">'
        f'<div class="di-label"><span>{_esc(label)}:</span></div>'
        f'<div class="di-value"><div>{_esc(cleaned)}</div></div>'
        '</div>'
        '</li>'
    )


def _render_goods_table(items: list[InvoiceItem], *, show_empty_columns: bool) -> str:
    """Render bảng chi tiết hàng hóa, dịch vụ."""
    has_loai_hh = show_empty_columns or any(item.loai_hang_hoa.strip() for item in items)
    has_ck = show_empty_columns or any(
        item.so_tien_ck.strip() not in ("", "0") or item.ty_le_ck.strip() not in ("", "0")
        for item in items
    )

    # Xây dựng danh sách cột với tỷ lệ % cân đối cho khổ A4 (tổng luôn = 100%)
    loai_hh_width = 10 if has_loai_hh else 0
    ck_width = 8 if has_ck else 0
    name_width = 38 - loai_hh_width - ck_width

    headers: list[tuple[str, str]] = [
        ("STT", "5%"),
        ("Tính chất", "12%"),
    ]
    if has_loai_hh:
        headers.append(("Loại hàng hoá đặc trưng", f"{loai_hh_width}%"))

    headers.extend(
        [
            ("Tên hàng hóa, dịch vụ", f"{name_width}%"),
            ("Đơn vị tính", "8%"),
            ("Số lượng", "7%"),
            ("Đơn giá", "10%"),
        ]
    )
    if has_ck:
        headers.append(("Chiết khấu", f"{ck_width}%"))
    headers.extend(
        [
            ("Thuế suất", "7%"),
            ("Thành tiền chưa có thuế GTGT", "13%"),
        ]
    )

    thead_cells = "".join(
        f'<th style="width: {width};">{_esc(title)}</th>' for title, width in headers
    )

    rows_html: list[str] = []
    if not items:
        rows_html.append(
            f'<tr><td colspan="{len(headers)}" class="tx-center" style="color: #666;">'
            "Không có dữ liệu hàng hóa, dịch vụ</td></tr>"
        )
    else:
        for item in items:
            ck_display = item.so_tien_ck
            if not ck_display and item.ty_le_ck:
                ck_display = f"{item.ty_le_ck}%"
            elif not ck_display and show_empty_columns:
                ck_display = "0"

            cells = [
                f'<td class="tx-center">{_esc(item.stt)}</td>',
                f'<td class="tx-left">{_esc(item.tinh_chat)}</td>',
            ]
            if has_loai_hh:
                cells.append(f'<td class="tx-left">{_esc(item.loai_hang_hoa)}</td>')

            cells.extend(
                [
                    f'<td class="tx-left">{_esc(item.ten_hh_dv)}</td>',
                    f'<td class="tx-center">{_esc(item.dvt)}</td>',
                    f'<td class="tx-right">{_esc(item.so_luong)}</td>',
                    f'<td class="tx-right">{_esc(item.don_gia)}</td>',
                ]
            )
            if has_ck:
                cells.append(f'<td class="tx-right">{_esc(ck_display)}</td>')

            cells.extend(
                [
                    f'<td class="tx-center">{_esc(item.thue_suat)}</td>',
                    f'<td class="tx-right">{_esc(item.thanh_tien)}</td>',
                ]
            )
            rows_html.append(f"<tr>{''.join(cells)}</tr>")

    return (
        '<table class="res-tb goods-tb">'
        f"<thead><tr>{thead_cells}</tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody>"
        "</table>"
    )


def _render_summary_section(invoice: InvoiceData) -> str:
    """Render bảng tổng hợp thuế suất (trái) và bảng tổng hợp thanh toán (phải)."""
    tax_table_html = ""
    if invoice.tax_rows:
        tax_rows_str = "".join(
            "<tr>"
            f'<td class="tx-center">{_esc(row.thue_suat)}</td>'
            f'<td class="tx-right">{_esc(row.tong_tien_chua_thue)}</td>'
            f'<td class="tx-right">{_esc(row.tong_tien_thue)}</td>'
            "</tr>"
            for row in invoice.tax_rows
        )
        tax_table_html = (
            '<div class="tax-summary-col">'
            '<table class="res-tb">'
            "<thead><tr>"
            "<th>Thuế suất</th>"
            "<th>Tổng tiền chưa thuế</th>"
            "<th>Tổng tiền thuế</th>"
            "</tr></thead>"
            f"<tbody>{tax_rows_str}</tbody>"
            "</table>"
            "</div>"
        )

    totals_rows = [
        (
            "Tổng tiền chưa thuế<br><span class='sub-label'>(Tổng cộng thành tiền chưa có thuế)</span>",
            _esc(invoice.tong_tien_chua_thue),
            False,
        ),
        (
            "Tổng tiền thuế <span class='sub-label'>(Tổng cộng tiền thuế)</span>",
            _esc(invoice.tong_tien_thue),
            False,
        ),
        ("Tổng tiền phí", _esc(invoice.tong_tien_phi), False),
        ("Tổng tiền chiết khấu thương mại", _esc(invoice.tong_tien_ck_thuong_mai), False),
        ("Tổng tiền thanh toán bằng số", f"<strong>{_esc(invoice.tong_tien_bang_so)}</strong>", False),
        ("Tổng tiền thanh toán bằng chữ", f"<em>{_esc(invoice.tong_tien_bang_chu)}</em>", True),
    ]

    totals_trs = "".join(
        "<tr>"
        f'<td class="tx-left total-label-cell">{label_html}</td>'
        f'<td class="{"tx-left" if is_text else "tx-right"} total-val-cell">{val_html}</td>'
        "</tr>"
        for label_html, val_html, is_text in totals_rows
    )

    totals_col_html = (
        '<div class="totals-summary-col">'
        '<table class="res-tb">'
        f"<tbody>{totals_trs}</tbody>"
        "</table>"
        "</div>"
    )

    return f'<div class="table-horizontal-wrapper">{tax_table_html}{totals_col_html}</div>'


def _render_signature_box(cn: str, signing_time: str, *, element_id: str | None = None) -> str:
    """Render khung chữ ký số hợp lệ màu xanh lá (không dùng ảnh nền ngoài)."""
    id_attr = f' id="{element_id}"' if element_id else ""
    signer_display = _esc(cn) if cn else "Chữ ký điện tử hợp lệ"
    time_row = (
        f'<div class="sign-line">Ký ngày: {_esc(signing_time)}</div>'
        if signing_time
        else ""
    )
    return (
        '<div class="sign-box">'
        f"{_CHECKMARK_SVG}"
        '<div class="sign-box-content">'
        '<div class="sign-valid">Signature Valid</div>'
        f'<div class="sign-line">Ký bởi: <span{id_attr}>{signer_display}</span></div>'
        f"{time_row}"
        "</div>"
        "</div>"
    )


def render_invoice_html(
    invoice: InvoiceData,
    *,
    show_empty_fields: bool = False,
    show_border: bool = True,
    for_preview: bool = False,
) -> str:
    """Kết xuất đối tượng `InvoiceData` thành tài liệu HTML5 chuẩn A4 tự chứa.

    Args:
        invoice: Dữ liệu hóa đơn đã parse từ XML.
        show_empty_fields: Nếu True, giữ cả các dòng thông tin/cột trống như mẫu gốc TCT.
        show_border: Hiển thị viền đôi trang nhã quanh hóa đơn.
        for_preview: Nếu True, thêm nền xám nhẹ và bóng đổ để xem trước trực quan trên trình duyệt.
    """
    qr_svg = _render_qr_svg(invoice.qr_content)
    qr_block = (
        f'<div id="qrcodeTable">{qr_svg}</div>'
        if qr_svg
        else '<div id="qrcodeTable"></div>'
    )

    seller_rows = [
        _render_info_row("Tên người bán", invoice.nb_ten, show_if_empty=True),
        _render_info_row("Mã số thuế", invoice.nb_mst, show_if_empty=True),
        _render_info_row("Mã cửa hàng", invoice.nb_ma_cua_hang, show_if_empty=show_empty_fields),
        _render_info_row("Tên cửa hàng", invoice.nb_ten_cua_hang, show_if_empty=show_empty_fields),
        _render_info_row("Địa chỉ", invoice.nb_dia_chi, show_if_empty=True),
        _render_info_row("Điện thoại", invoice.nb_dien_thoai, show_if_empty=show_empty_fields),
        _render_info_row("Số tài khoản", invoice.nb_so_tai_khoan, show_if_empty=show_empty_fields),
    ]

    buyer_rows = [
        _render_info_row("Tên người mua", invoice.nm_ten, show_if_empty=True),
        _render_info_row("Họ tên người mua", invoice.nm_ho_ten, show_if_empty=show_empty_fields),
        _render_info_row("Mã số thuế", invoice.nm_mst, show_if_empty=True),
        _render_info_row("Mã ĐVCQHVNSNN", invoice.nm_ma_dvqhns, show_if_empty=show_empty_fields),
        _render_info_row("CCCD người mua", invoice.nm_cccd, show_if_empty=show_empty_fields),
        _render_info_row("Số hộ chiếu", invoice.nm_so_ho_chieu, show_if_empty=show_empty_fields),
        _render_info_row("Địa chỉ", invoice.nm_dia_chi, show_if_empty=True),
        _render_info_row("Số tài khoản", invoice.nm_so_tai_khoan, show_if_empty=show_empty_fields),
        _render_info_row("Hình thức thanh toán", invoice.hinh_thuc_tt, show_if_empty=True),
    ]

    bang_ke_row = ""
    if show_empty_fields or invoice.so_bang_ke or invoice.ngay_bang_ke_display:
        bang_ke_row = (
            '<li class="flex-li">'
            '<div class="data-item" style="width: 50%;">'
            '<div class="di-label"><span>Số bảng kê:</span></div>'
            f'<div class="di-value"><div>{_esc(invoice.so_bang_ke)}</div></div>'
            "</div>"
            '<div class="data-item" style="width: 50%;">'
            '<div class="di-label"><span>Ngày bảng kê:</span></div>'
            f'<div class="di-value"><div>{_esc(invoice.ngay_bang_ke_display)}</div></div>'
            "</div>"
            "</li>"
        )

    currency_note = ""
    if invoice.don_vi_tien_te and invoice.don_vi_tien_te.upper() != "VND":
        currency_note = (
            f'<p class="day">Đơn vị tiền tệ: {_esc(invoice.don_vi_tien_te)}'
            f' &mdash; Tỷ giá: {_esc(invoice.ty_gia)}</p>'
        )

    mccqt_line = (
        f'<p class="day">MCCQT: <strong>{_esc(invoice.mccqt)}</strong></p>'
        if invoice.mccqt
        else ""
    )

    seller_sign_html = ""
    if invoice.seller_signature.is_signed:
        seller_sign_html = _render_signature_box(
            invoice.seller_signature.cn,
            invoice.seller_signature.signing_time_display,
            element_id="cks",
        )
    else:
        seller_sign_html = '<div id="cks" class="unsigned-note">(Chưa có chữ ký số)</div>'

    buyer_sign_html = ""
    if invoice.buyer_signature.is_signed:
        buyer_sign_html = _render_signature_box(
            invoice.buyer_signature.cn,
            invoice.buyer_signature.signing_time_display,
        )

    border_css = (
        "border: 3px double rgba(145, 87, 21, 0.72);"
        if show_border
        else "border: 1px solid #d0d7de;"
    )
    body_bg_css = "background-color: #eef1f5; padding: 16px 0;" if for_preview else "background-color: #ffffff; padding: 0;"
    page_shadow_css = "box-shadow: 0 2px 12px rgba(0, 0, 0, 0.12);" if for_preview else "box-shadow: none;"

    title_text = (invoice.ten_hoa_don or "HÓA ĐƠN GIÁ TRỊ GIA TĂNG").strip().upper()
    goods_table_html = _render_goods_table(invoice.items, show_empty_columns=show_empty_fields)
    summary_html = _render_summary_section(invoice)

    doc_title = f"Hóa đơn {invoice.ky_hieu} - {invoice.so_hoa_don}".strip(" -") or "Hóa Đơn Điện Tử"

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta http-equiv="Content-Type" content="text/html; charset=UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{_esc(doc_title)}</title>
<style>
  * {{
    box-sizing: border-box;
    -moz-box-sizing: border-box;
  }}

  @page {{
    size: A4 portrait;
    margin: 10mm;
  }}

  html, body {{
    margin: 0;
    padding: 0;
    width: 100%;
    font-family: "Times New Roman", "Liberation Serif", "DejaVu Serif", serif;
    font-size: 11pt;
    line-height: 1.4;
    color: #111111;
    {body_bg_css}
  }}

  .main-page {{
    width: 190mm;
    max-width: 100%;
    margin: 0 auto;
    padding: 14px 18px 14px;
    background-color: #ffffff;
    {border_css}
    {page_shadow_css}
  }}

  .top-content {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12px;
  }}

  .qr-box {{
    width: 82px;
    min-height: 20px;
    flex-shrink: 0;
  }}

  #qrcodeTable svg {{
    display: block;
    width: 76px;
    height: 76px;
  }}

  .code-content {{
    text-align: left;
    font-size: 10.5pt;
    line-height: 1.45;
    min-width: 155px;
  }}

  .title-heading {{
    text-align: center;
    margin-top: 2px;
    margin-bottom: 8px;
  }}

  .title-heading .main-title {{
    margin: 0 0 4px 0;
    font-size: 17pt;
    font-weight: bold;
    text-transform: uppercase;
    color: #111111;
    letter-spacing: 0.2px;
  }}

  .title-heading p.day {{
    margin: 2px 0;
    font-size: 10.5pt;
    text-align: center;
  }}

  .vip-divide {{
    width: 100%;
    height: 0;
    border-bottom: 1px solid rgba(145, 87, 21, 0.72);
    margin: 6px 0;
  }}

  .content-info {{
    padding-top: 2px;
  }}

  .list-fill-out {{
    list-style: none;
    padding: 0;
    margin: 4px 0 8px 0;
  }}

  .list-fill-out li {{
    margin-bottom: 2px;
  }}

  .flex-li {{
    display: flex;
    gap: 12px;
  }}

  .data-item {{
    width: 100%;
    display: flex;
    justify-content: flex-start;
    align-items: flex-start;
    font-size: 10.8pt;
    color: #111111;
  }}

  .data-item .di-label {{
    white-space: nowrap;
    flex-shrink: 0;
    font-weight: normal;
  }}

  .data-item .di-value {{
    flex: 1;
    padding-left: 6px;
    word-break: break-word;
    font-weight: 500;
  }}

  .res-tb {{
    border-collapse: collapse;
    border-spacing: 0;
    width: 100%;
    margin: 8px 0;
    font-size: 10pt;
    table-layout: fixed;
  }}

  .res-tb thead {{
    display: table-header-group;
  }}

  .res-tb tr {{
    break-inside: avoid;
    page-break-inside: avoid;
  }}

  .res-tb thead tr th {{
    border: 1px solid #222222;
    background-color: #f8f9fa;
    vertical-align: middle;
    text-align: center;
    padding: 5px 4px;
    font-weight: bold;
    word-wrap: break-word;
    overflow-wrap: break-word;
  }}

  .res-tb tbody tr td {{
    border: 1px solid #222222;
    padding: 5px 5px;
    vertical-align: top;
    word-wrap: break-word;
    overflow-wrap: break-word;
  }}

  .tx-center {{
    text-align: center;
  }}

  .tx-left {{
    text-align: left;
  }}

  .tx-right {{
    text-align: right;
  }}

  .table-horizontal-wrapper {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 10px;
    margin-top: 4px;
    break-inside: avoid;
    page-break-inside: avoid;
  }}

  .tax-summary-col {{
    width: 40%;
    flex-shrink: 0;
  }}

  .totals-summary-col {{
    flex: 1;
    min-width: 0;
  }}

  .table-horizontal-wrapper .res-tb {{
    margin: 4px 0;
    table-layout: auto;
  }}

  .total-label-cell {{
    width: 58%;
  }}

  .total-val-cell {{
    width: 42%;
  }}

  .sub-label {{
    font-size: 9pt;
    color: #333333;
  }}

  .ft-sign {{
    padding-top: 10px;
    break-inside: avoid;
    page-break-inside: avoid;
  }}

  .sign-dx {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 16px;
  }}

  .sign-col {{
    width: 48%;
    text-align: center;
  }}

  .sign-col .sign-title {{
    margin: 0;
    font-size: 11pt;
    font-weight: bold;
    text-transform: uppercase;
  }}

  .sign-col .sign-subtitle {{
    margin: 2px 0 8px 0;
    font-size: 10pt;
    font-style: italic;
    font-weight: normal;
  }}

  .sign-box {{
    position: relative;
    width: 100%;
    max-width: 285px;
    min-height: 76px;
    margin: 6px auto 0;
    padding: 7px 9px;
    border: 2px solid #23b709;
    background-color: #ffffff;
    text-align: left;
    line-height: 1.3;
    overflow: hidden;
  }}

  .sign-check-svg {{
    position: absolute;
    right: 10px;
    bottom: 6px;
    pointer-events: none;
    z-index: 0;
  }}

  .sign-box-content {{
    position: relative;
    z-index: 1;
  }}

  .sign-valid {{
    color: #23b709;
    font-size: 10.5pt;
    font-weight: bold;
    margin-bottom: 2px;
  }}

  .sign-line {{
    color: #23b709;
    font-size: 9.8pt;
    font-weight: 500;
    word-break: break-word;
  }}

  .unsigned-note {{
    margin-top: 18px;
    font-size: 9.5pt;
    font-style: italic;
    color: #666666;
  }}

  .fd-end {{
    margin-top: 22px;
    text-align: center;
    font-size: 10pt;
  }}

  .fd-end p {{
    margin: 0;
  }}

  @media print {{
    * {{
      -webkit-print-color-adjust: exact;
      print-color-adjust: exact;
    }}
    html, body {{
      background-color: #ffffff !important;
      padding: 0 !important;
      width: auto;
      height: auto;
    }}
    .main-page {{
      width: 100%;
      margin: 0;
      padding: 12px 14px;
      box-shadow: none !important;
      background-color: #ffffff !important;
    }}
  }}
</style>
</head>
<body>
  <div class="main-page">
    <div class="heading-content">
      <div class="top-content">
        <div class="qr-box">
          {qr_block}
        </div>
        <div class="code-content">
          <div><strong>Mẫu số:</strong> {_esc(invoice.mau_so)}</div>
          <div><strong>Ký hiệu:</strong> {_esc(invoice.ky_hieu)}</div>
          <div><strong>Số:</strong> {_esc(invoice.so_hoa_don)}</div>
        </div>
      </div>

      <div class="title-heading">
        <h2 class="main-title">{_esc(title_text)}</h2>
        <p class="day">{_esc(invoice.ngay_lap_display)}</p>
        {mccqt_line}
        {currency_note}
      </div>
    </div>

    <div class="vip-divide"></div>

    <div class="content-info">
      <ul class="list-fill-out">
        {''.join(seller_rows)}
        <li><div class="vip-divide"></div></li>
        {''.join(buyer_rows)}
        {bang_ke_row}
      </ul>

      {goods_table_html}
      {summary_html}
    </div>

    <div class="vip-divide"></div>

    <div class="ft-sign">
      <div class="sign-dx">
        <div class="sign-col">
          <p class="sign-title">NGƯỜI MUA HÀNG</p>
          <p class="sign-subtitle">(Chữ ký số (nếu có))</p>
          {buyer_sign_html}
        </div>
        <div class="sign-col">
          <p class="sign-title">NGƯỜI BÁN HÀNG</p>
          <p class="sign-subtitle">(Chữ ký điện tử, chữ ký số)</p>
          {seller_sign_html}
        </div>
      </div>

      <div class="fd-end">
        <p><i>(Cần kiểm tra, đối chiếu khi lập, nhận hóa đơn)</i></p>
      </div>
    </div>
  </div>
</body>
</html>
"""
