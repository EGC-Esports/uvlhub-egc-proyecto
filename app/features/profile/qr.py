"""Generación en memoria de códigos QR para el aprovisionamiento TOTP."""

import base64
import io

import qrcode


def generate_qr_data_uri(uri: str) -> str:
    """Codifica una URI otpauth:// como imagen PNG en base64 (data URI).

    Se genera íntegramente en memoria para no escribir secretos en disco ni
    exponer ficheros estáticos públicos. No registra la URI en logs.
    """
    if not isinstance(uri, str) or not uri.strip():
        raise ValueError("TOTP URI must be a non-empty string.")

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=6,
        border=2,
    )
    qr.add_data(uri)
    qr.make(fit=True)

    image = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"
