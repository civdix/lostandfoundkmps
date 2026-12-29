import io
import qrcode

from app.core.config import settings


def generate_qr_png_bytes(target_path: str, base_url: str | None = None) -> bytes:
    """Generate a PNG QR code pointing to a relative application path."""
    root = (base_url or settings.BASE_URL).rstrip("/")
    full_url = f"{root}{target_path}" if target_path.startswith("/") else f"{root}/{target_path}"

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(full_url)
    qr.make(fit=True)

    img = qr.make_image(fill_color="#102a43", back_color="white")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    return buffer.getvalue()
