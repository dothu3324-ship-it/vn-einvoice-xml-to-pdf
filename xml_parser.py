"""Trình phân tích cú pháp XML hóa đơn điện tử Việt Nam (chuẩn Thông tư 78 / Nghị định 123).

Hỗ trợ an toàn các trường hợp thiếu thẻ, rỗng giá trị, XML namespace chữ ký số,
và định dạng số/ngày theo quy chuẩn Việt Nam.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Iterable

TCHAT_LABELS: dict[str, str] = {
    "1": "Hàng hóa, dịch vụ",
    "2": "Khuyến mãi",
    "3": "Chiết khấu thương mại",
    "4": "Ghi chú, diễn giải",
}


@dataclass
class InvoiceItem:
    """Thông tin một dòng hàng hóa, dịch vụ trong `<DSHHDVu>/<HHDVu>`."""

    stt: str = ""
    tinh_chat_ma: str = ""
    tinh_chat: str = ""
    loai_hang_hoa: str = ""
    ten_hh_dv: str = ""
    dvt: str = ""
    so_luong: str = ""
    don_gia: str = ""
    ty_le_ck: str = ""
    so_tien_ck: str = ""
    thanh_tien: str = ""
    thue_suat: str = ""


@dataclass
class TaxSummaryRow:
    """Một dòng tổng hợp theo thuế suất trong `<THTTLTSuat>/<LTSuat>`."""

    thue_suat: str = ""
    tong_tien_chua_thue: str = ""
    tong_tien_thue: str = ""


@dataclass
class DigitalSignature:
    """Thông tin chữ ký số của một chủ thể (Người bán / Người mua / CQT)."""

    subject_name: str = ""
    cn: str = ""
    signing_time_raw: str = ""
    signing_time_display: str = ""

    @property
    def is_signed(self) -> bool:
        return bool(self.subject_name or self.cn or self.signing_time_raw)


@dataclass
class InvoiceData:
    """Dữ liệu chuẩn hóa của một hóa đơn điện tử để hiển thị và kết xuất bản in."""

    source_filename: str = ""
    # Thông tin chung (<TTChung>)
    phien_ban: str = ""
    ten_hoa_don: str = "HÓA ĐƠN GIÁ TRỊ GIA TĂNG"
    mau_so: str = ""
    ky_hieu: str = ""
    so_hoa_don: str = ""
    ngay_lap_raw: str = ""
    ngay_lap_display: str = ""
    don_vi_tien_te: str = "VND"
    ty_gia: str = "1"
    hinh_thuc_tt: str = ""
    so_bang_ke: str = ""
    ngay_bang_ke_raw: str = ""
    ngay_bang_ke_display: str = ""

    # Mã CQT & QR
    mccqt: str = ""
    qr_content: str = ""

    # Người bán (<NBan>)
    nb_ten: str = ""
    nb_mst: str = ""
    nb_ma_cua_hang: str = ""
    nb_ten_cua_hang: str = ""
    nb_dia_chi: str = ""
    nb_dien_thoai: str = ""
    nb_so_tai_khoan: str = ""
    nb_ngan_hang: str = ""

    # Người mua (<NMua>)
    nm_ten: str = ""
    nm_ho_ten: str = ""
    nm_mst: str = ""
    nm_ma_dvqhns: str = ""
    nm_cccd: str = ""
    nm_so_ho_chieu: str = ""
    nm_dia_chi: str = ""
    nm_so_tai_khoan: str = ""
    nm_ngan_hang: str = ""

    # Chi tiết hàng hóa & thuế suất
    items: list[InvoiceItem] = field(default_factory=list)
    tax_rows: list[TaxSummaryRow] = field(default_factory=list)

    # Tổng hợp thanh toán (<TToan>)
    tong_tien_chua_thue: str = ""
    tong_tien_thue: str = ""
    tong_tien_phi: str = ""
    tong_tien_ck_thuong_mai: str = ""
    tong_tien_bang_so: str = ""
    tong_tien_bang_chu: str = ""

    # Giá trị số gốc dùng để thống kê trên bảng tóm tắt
    tong_chua_thue_num: float = 0.0
    tong_thue_num: float = 0.0
    tong_thanh_toan_num: float = 0.0

    # Chữ ký số (<DSCKS>)
    seller_signature: DigitalSignature = field(default_factory=DigitalSignature)
    buyer_signature: DigitalSignature = field(default_factory=DigitalSignature)
    cqt_signature: DigitalSignature = field(default_factory=DigitalSignature)


def _local_name(tag: str) -> str:
    """Lấy tên thẻ bỏ qua phần `{namespace}`."""
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _find_child(parent: ET.Element | None, *tag_names: str) -> ET.Element | None:
    """Tìm phần tử con trực tiếp đầu tiên khớp một trong các tên thẻ (bỏ qua namespace)."""
    if parent is None:
        return None
    target_set = set(tag_names)
    for child in parent:
        if _local_name(child.tag) in target_set:
            return child
    return None


def _findall_children(parent: ET.Element | None, tag_name: str) -> list[ET.Element]:
    """Lấy tất cả phần tử con trực tiếp có tên thẻ khớp (bỏ qua namespace)."""
    if parent is None:
        return []
    return [child for child in parent if _local_name(child.tag) == tag_name]


def _find_descendant(root: ET.Element | None, *tag_names: str) -> ET.Element | None:
    """Tìm phần tử con cháu đầu tiên khớp tên thẻ (bỏ qua namespace)."""
    if root is None:
        return None
    target_set = set(tag_names)
    for elem in root.iter():
        if _local_name(elem.tag) in target_set:
            return elem
    return None


def _get_text(parent: ET.Element | None, *tag_names: str, default: str = "") -> str:
    """Trích xuất chuỗi text đã strip của thẻ con đầu tiên tìm thấy."""
    child = _find_child(parent, *tag_names)
    if child is None or child.text is None:
        return default
    return child.text.strip()


def _parse_decimal(raw: str | None) -> Decimal | None:
    """Chuyển chuỗi số XML sang Decimal một cách an toàn."""
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    # Loại bỏ khoảng trắng và xử lý trường hợp hiếm gặp có dấu phẩy thập phân
    cleaned = cleaned.replace(" ", "")
    if "," in cleaned and "." not in cleaned:
        cleaned = cleaned.replace(",", ".")
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _to_float(raw: str | None) -> float:
    """Chuyển chuỗi số sang float phục vụ cộng tổng thống kê."""
    dec = _parse_decimal(raw)
    return float(dec) if dec is not None else 0.0


def format_vn_number(value: str | Decimal | int | float | None, empty_default: str = "") -> str:
    """Định dạng số theo chuẩn Việt Nam: `.` phân tách hàng nghìn, `,` phân tách thập phân.

    Ví dụ:
        - `46000` -> `46.000`
        - `12.50` -> `12,5`
        - `12.000` -> `12`
        - `-552000` -> `-552.000`
        - `0` -> `0`
        - `""` -> `empty_default`
    """
    if value is None:
        return empty_default
    if isinstance(value, Decimal):
        dec = value
    else:
        raw_str = str(value).strip()
        if not raw_str:
            return empty_default
        dec = _parse_decimal(raw_str)
        if dec is None:
            return raw_str

    sign = "-" if dec < 0 else ""
    dec = abs(dec)

    # Chuẩn hóa bỏ số 0 thập phân dư thừa nhưng giữ nguyên số nguyên lớn
    normalized = dec.normalize()
    text = format(normalized, "f")
    if "." in text:
        int_part, frac_part = text.split(".", 1)
        frac_part = frac_part.rstrip("0")
    else:
        int_part, frac_part = text, ""

    # Định dạng phần nguyên với dấu chấm phân tách hàng nghìn
    int_formatted = f"{int(int_part):,}".replace(",", ".")

    if frac_part:
        return f"{sign}{int_formatted},{frac_part}"
    return f"{sign}{int_formatted}"


def format_vn_date(iso_date: str | None) -> str:
    """Chuyển ngày `YYYY-MM-DD` (hoặc ISO datetime) sang `Ngày dd tháng mm năm yyyy`."""
    if not iso_date:
        return ""
    raw = iso_date.strip()
    date_part = raw[:10]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            dt = datetime.strptime(date_part, fmt)
            return f"Ngày {dt.day:02d} tháng {dt.month:02d} năm {dt.year:04d}"
        except ValueError:
            continue
    return raw


def format_short_date(iso_date: str | None) -> str:
    """Chuyển ngày `YYYY-MM-DD` sang `dd/mm/yyyy`."""
    if not iso_date:
        return ""
    raw = iso_date.strip()
    date_part = raw[:10]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            dt = datetime.strptime(date_part, fmt)
            return dt.strftime("%d/%m/%Y")
        except ValueError:
            continue
    return raw


def format_signing_time(iso_ts: str | None) -> str:
    """Chuyển thời gian ký ISO (`2026-09-25T09:43:57`) sang `25/09/2026 09:43:57`."""
    if not iso_ts:
        return ""
    raw = iso_ts.strip()
    # Bỏ múi giờ hoặc mili-giây nếu có để định dạng nhất quán theo giờ ký trên chứng từ
    cleaned = re.sub(r"(\.\d+)?([Zz]|[+-]\d{2}:?\d{2})?$", "", raw)
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(cleaned, fmt)
            if fmt == "%Y-%m-%d":
                return dt.strftime("%d/%m/%Y")
            return dt.strftime("%d/%m/%Y %H:%M:%S")
        except ValueError:
            continue
    return raw


def _split_dn_fields(subject: str) -> list[tuple[str, str]]:
    """Tách các cặp `KEY=VALUE` trong X509SubjectName, xử lý an toàn dấu phẩy trong ngoặc kép hoặc dấu phẩy chưa escape."""
    # Tách theo ranh giới `, KEY=` (trong DN chuẩn thường gồm UID, CN, O, OU, L, ST, C, SERIALNUMBER, EMAILADDRESS...)
    pattern = re.compile(r"(?:^|,\s*)([A-Za-z0-9_.]+)\s*=")
    matches = list(pattern.finditer(subject))
    if not matches:
        return []

    fields: list[tuple[str, str]] = []
    for idx, match in enumerate(matches):
        key = match.group(1).strip().upper()
        val_start = match.end()
        val_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(subject)
        val = subject[val_start:val_end].strip().rstrip(",").strip()
        if len(val) >= 2 and val.startswith('"') and val.endswith('"'):
            val = val[1:-1].replace('\\"', '"')
        val = val.replace("\\,", ",")
        fields.append((key, val))
    return fields


def extract_cn_from_subject(subject: str | None) -> str:
    """Trích xuất giá trị `CN` từ `X509SubjectName`, fallback sang `O` hoặc chuỗi gốc."""
    if not subject:
        return ""
    raw = subject.strip()
    if not raw:
        return ""
    fields = _split_dn_fields(raw)
    for key, val in fields:
        if key == "CN" and val:
            return val
    for key, val in fields:
        if key == "O" and val:
            return val
    return raw


def _parse_signature_block(container: ET.Element | None) -> DigitalSignature:
    """Trích xuất chữ ký số từ thẻ `<NBan>`, `<NMua>`, hoặc `<CQT>` bên trong `<DSCKS>`."""
    if container is None:
        return DigitalSignature()
    subject_elem = _find_descendant(container, "X509SubjectName")
    signing_time_elem = _find_descendant(container, "SigningTime")

    subject_name = subject_elem.text.strip() if (subject_elem is not None and subject_elem.text) else ""
    signing_raw = signing_time_elem.text.strip() if (signing_time_elem is not None and signing_time_elem.text) else ""

    return DigitalSignature(
        subject_name=subject_name,
        cn=extract_cn_from_subject(subject_name),
        signing_time_raw=signing_raw,
        signing_time_display=format_signing_time(signing_raw),
    )


def _decode_xml_bytes(xml_bytes: bytes) -> str:
    """Giải mã bytes XML sang chuỗi UTF-8 (có hỗ trợ BOM và fallback)."""
    for encoding in ("utf-8-sig", "utf-8", "utf-16", "cp1258", "latin-1"):
        try:
            return xml_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    return xml_bytes.decode("utf-8", errors="replace")


def _locate_hdon_root(root: ET.Element) -> ET.Element:
    """Tìm thẻ `<HDon>` gốc (hỗ trợ cả `<HDon>` trực tiếp và `<TDiep><DLieu><HDon>`)."""
    if _local_name(root.tag) == "HDon":
        return root
    hdon = _find_descendant(root, "HDon")
    if hdon is not None:
        return hdon
    # Một số file đặc biệt có thể bắt đầu trực tiếp từ <DLHDon>
    if _local_name(root.tag) == "DLHDon":
        return root
    raise ValueError("Không tìm thấy thẻ <HDon> hoặc <DLHDon> hợp lệ trong file XML.")


def _join_bank_info(account: str, bank_name: str) -> str:
    """Ghép số tài khoản và tên ngân hàng nếu có."""
    parts = [p for p in (account.strip(), bank_name.strip()) if p]
    return " - ".join(parts)


def _extract_total_fee(ttoan_elem: ET.Element | None) -> str:
    """Lấy tổng tiền phí từ `<DSLPhi>` hoặc thẻ `<TPhi>` nếu có."""
    if ttoan_elem is None:
        return ""
    direct_fee = _get_text(ttoan_elem, "TgTPhi", "TPhi")
    if direct_fee:
        return direct_fee

    dslphi = _find_child(ttoan_elem, "DSLPhi")
    if dslphi is None:
        return ""
    total = Decimal("0")
    has_fee = False
    for lphi in _findall_children(dslphi, "LPhi"):
        val = _parse_decimal(_get_text(lphi, "TPhi"))
        if val is not None:
            total += val
            has_fee = True
    return str(total) if has_fee else ""


def _extract_qr_content(hdon_root: ET.Element, dlhdon: ET.Element | None) -> str:
    """Tìm nội dung QR code nếu có trong XML hóa đơn."""
    for candidate_parent in (dlhdon, hdon_root):
        qr = _get_text(candidate_parent, "QRCode", "MaQR", "TTKhacQR")
        if qr:
            return qr
    qr_elem = _find_descendant(hdon_root, "QRCode", "MaQR")
    if qr_elem is not None and qr_elem.text:
        return qr_elem.text.strip()
    return ""


def parse_invoice_xml(xml_bytes: bytes, source_filename: str = "") -> InvoiceData:
    """Phân tích dữ liệu từ bytes file XML hóa đơn điện tử sang `InvoiceData`.

    Args:
        xml_bytes: Nội dung nhị phân của file `.xml`.
        source_filename: Tên file gốc để hiển thị và tham chiếu.

    Returns:
        Đối tượng `InvoiceData` đã chuẩn hóa dữ liệu.

    Raises:
        ValueError: Nếu nội dung XML không hợp lệ hoặc không đúng cấu trúc hóa đơn.
    """
    if not xml_bytes or not xml_bytes.strip():
        raise ValueError("File XML rỗng.")

    xml_text = _decode_xml_bytes(xml_bytes).lstrip("\ufeff \t\r\n")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError(f"Lỗi cú pháp XML: {exc}") from exc

    hdon_root = _locate_hdon_root(root)
    dlhdon = hdon_root if _local_name(hdon_root.tag) == "DLHDon" else _find_child(hdon_root, "DLHDon")
    if dlhdon is None:
        dlhdon = _find_descendant(hdon_root, "DLHDon")

    ttchung = _find_child(dlhdon, "TTChung")
    ndhdon = _find_child(dlhdon, "NDHDon")
    nban = _find_child(ndhdon, "NBan")
    nmua = _find_child(ndhdon, "NMua")
    dshhdvu = _find_child(ndhdon, "DSHHDVu")
    ttoan = _find_child(ndhdon, "TToan")
    dscks = _find_child(hdon_root, "DSCKS") or _find_descendant(root, "DSCKS")

    ngay_lap_raw = _get_text(ttchung, "NLap")
    ngay_bang_ke_raw = _get_text(ttchung, "NBKe")

    # Danh sách hàng hóa, dịch vụ
    items: list[InvoiceItem] = []
    for idx, hhdvu in enumerate(_findall_children(dshhdvu, "HHDVu"), start=1):
        tchat_ma = _get_text(hhdvu, "TChat")
        tchat_label = TCHAT_LABELS.get(tchat_ma, tchat_ma)
        so_luong_raw = _get_text(hhdvu, "SLuong")
        don_gia_raw = _get_text(hhdvu, "DGia")
        ty_le_ck_raw = _get_text(hhdvu, "TLCKhau")
        so_tien_ck_raw = _get_text(hhdvu, "STCKhau")
        thanh_tien_raw = _get_text(hhdvu, "ThTien")

        items.append(
            InvoiceItem(
                stt=_get_text(hhdvu, "STT", default=str(idx)),
                tinh_chat_ma=tchat_ma,
                tinh_chat=tchat_label,
                loai_hang_hoa=_get_text(hhdvu, "LHHoa"),
                ten_hh_dv=_get_text(hhdvu, "THHDVu"),
                dvt=_get_text(hhdvu, "DVTinh"),
                so_luong=format_vn_number(so_luong_raw),
                don_gia=format_vn_number(don_gia_raw),
                ty_le_ck=format_vn_number(ty_le_ck_raw),
                so_tien_ck=format_vn_number(so_tien_ck_raw, empty_default="0" if so_tien_ck_raw == "0" else ""),
                thanh_tien=format_vn_number(thanh_tien_raw),
                thue_suat=_get_text(hhdvu, "TSuat"),
            )
        )

    # Bảng tổng hợp theo thuế suất
    tax_rows: list[TaxSummaryRow] = []
    thttltsuat = _find_child(ttoan, "THTTLTSuat")
    for ltsuat in _findall_children(thttltsuat, "LTSuat"):
        tax_rows.append(
            TaxSummaryRow(
                thue_suat=_get_text(ltsuat, "TSuat"),
                tong_tien_chua_thue=format_vn_number(_get_text(ltsuat, "ThTien")),
                tong_tien_thue=format_vn_number(_get_text(ltsuat, "TThue")),
            )
        )

    # Tổng tiền thanh toán
    tong_chua_thue_raw = _get_text(ttoan, "TgTCThue")
    tong_thue_raw = _get_text(ttoan, "TgTThue")
    tong_phi_raw = _extract_total_fee(ttoan)
    tong_ck_raw = _get_text(ttoan, "TTCKTMai")
    tong_tt_so_raw = _get_text(ttoan, "TgTTTBSo")

    # MCCQT có thể nằm trực tiếp dưới <HDon> hoặc ở cấp <TDiep>
    mccqt_elem = _find_child(hdon_root, "MCCQT") or _find_descendant(root, "MCCQT")
    mccqt_text = mccqt_elem.text.strip() if (mccqt_elem is not None and mccqt_elem.text) else ""

    nb_stk = _get_text(nban, "STKNHang")
    nb_nh = _get_text(nban, "TNHang")
    nm_stk = _get_text(nmua, "STKNHang")
    nm_nh = _get_text(nmua, "TNHang")

    return InvoiceData(
        source_filename=source_filename,
        phien_ban=_get_text(ttchung, "PBan"),
        ten_hoa_don=_get_text(ttchung, "THDon", default="HÓA ĐƠN GIÁ TRỊ GIA TĂNG"),
        mau_so=_get_text(ttchung, "KHMSHDon"),
        ky_hieu=_get_text(ttchung, "KHHDon"),
        so_hoa_don=_get_text(ttchung, "SHDon"),
        ngay_lap_raw=ngay_lap_raw,
        ngay_lap_display=format_vn_date(ngay_lap_raw),
        don_vi_tien_te=_get_text(ttchung, "DVTTe", default="VND"),
        ty_gia=format_vn_number(_get_text(ttchung, "TGia", default="1"), empty_default="1"),
        hinh_thuc_tt=_get_text(ttchung, "HTTToan"),
        so_bang_ke=_get_text(ttchung, "SBKe"),
        ngay_bang_ke_raw=ngay_bang_ke_raw,
        ngay_bang_ke_display=format_short_date(ngay_bang_ke_raw),
        mccqt=mccqt_text,
        qr_content=_extract_qr_content(hdon_root, dlhdon),
        nb_ten=_get_text(nban, "Ten"),
        nb_mst=_get_text(nban, "MST"),
        nb_ma_cua_hang=_get_text(nban, "MCHang", "MSoCHang"),
        nb_ten_cua_hang=_get_text(nban, "TCHang", "TenCHang"),
        nb_dia_chi=_get_text(nban, "DChi"),
        nb_dien_thoai=_get_text(nban, "SDThoai"),
        nb_so_tai_khoan=_join_bank_info(nb_stk, nb_nh),
        nb_ngan_hang=nb_nh,
        nm_ten=_get_text(nmua, "Ten"),
        nm_ho_ten=_get_text(nmua, "HVTNMHang"),
        nm_mst=_get_text(nmua, "MST"),
        nm_ma_dvqhns=_get_text(nmua, "MDVQHNSach"),
        nm_cccd=_get_text(nmua, "CCCDan"),
        nm_so_ho_chieu=_get_text(nmua, "SHChieu"),
        nm_dia_chi=_get_text(nmua, "DChi"),
        nm_so_tai_khoan=_join_bank_info(nm_stk, nm_nh),
        nm_ngan_hang=nm_nh,
        items=items,
        tax_rows=tax_rows,
        tong_tien_chua_thue=format_vn_number(tong_chua_thue_raw, empty_default="0"),
        tong_tien_thue=format_vn_number(tong_thue_raw, empty_default="0"),
        tong_tien_phi=format_vn_number(tong_phi_raw, empty_default="0"),
        tong_tien_ck_thuong_mai=format_vn_number(tong_ck_raw, empty_default="0"),
        tong_tien_bang_so=format_vn_number(tong_tt_so_raw, empty_default="0"),
        tong_tien_bang_chu=_get_text(ttoan, "TgTTTBChu"),
        tong_chua_thue_num=_to_float(tong_chua_thue_raw),
        tong_thue_num=_to_float(tong_thue_raw),
        tong_thanh_toan_num=_to_float(tong_tt_so_raw),
        seller_signature=_parse_signature_block(_find_child(dscks, "NBan")),
        buyer_signature=_parse_signature_block(_find_child(dscks, "NMua")),
        cqt_signature=_parse_signature_block(_find_child(dscks, "CQT")),
    )


def _sanitize_filename_part(value: str) -> str:
    """Làm sạch ký tự không hợp lệ cho tên file trên Windows/Linux."""
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", value.strip())
    return cleaned.strip("._")


def build_safe_pdf_filename(
    invoice: InvoiceData,
    naming_mode: str = "invoice_info",
    existing_names: Iterable[str] | None = None,
) -> str:
    """Tạo tên file `.pdf` an toàn, tránh trùng lặp.

    Args:
        invoice: Dữ liệu hóa đơn đã parse.
        naming_mode: `"invoice_info"` (`{KHHDon}_{SHDon}_{MST_NBan}.pdf`)
            hoặc `"source_filename"` (giữ tên gốc của file XML).
        existing_names: Tập hợp tên file đã tồn tại để tự đánh hậu tố nếu trùng.
    """
    if naming_mode == "source_filename" and invoice.source_filename:
        stem = _sanitize_filename_part(Path(invoice.source_filename).stem)
    else:
        parts = [
            _sanitize_filename_part(invoice.ky_hieu),
            _sanitize_filename_part(invoice.so_hoa_don),
            _sanitize_filename_part(invoice.nb_mst),
        ]
        stem = "_".join(p for p in parts if p)
        if not stem and invoice.source_filename:
            stem = _sanitize_filename_part(Path(invoice.source_filename).stem)

    if not stem:
        stem = "hoa_don"

    candidate = f"{stem}.pdf"
    if not existing_names:
        return candidate

    used = {name.lower() for name in existing_names}
    if candidate.lower() not in used:
        return candidate

    counter = 2
    while f"{stem}_{counter}.pdf".lower() in used:
        counter += 1
    return f"{stem}_{counter}.pdf"
