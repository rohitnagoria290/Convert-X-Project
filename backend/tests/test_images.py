from __future__ import annotations

import io

import pytest
from PIL import Image

from tests import factories as f
from tests.conftest import download, upload

URL = "/api/convert/image"


def converted(client, name, content, **data):
    response = upload(client, URL, name, content, data=data)
    assert response.status_code == 200, response.text
    result = response.json()
    file_response = download(client, result)
    assert file_response.status_code == 200
    return result, Image.open(io.BytesIO(file_response.content))


@pytest.mark.parametrize("src_name,src_bytes,target,pil_format", [
    ("a.png", f.png_bytes(), "jpg", "JPEG"),
    ("a.jpg", f.jpeg_bytes(), "png", "PNG"),
    ("a.png", f.png_bytes(), "webp", "WEBP"),
    ("a.webp", f.webp_bytes(), "png", "PNG"),
    ("a.webp", f.webp_bytes(), "jpg", "JPEG"),
    ("a.bmp", f.bmp_bytes(), "png", "PNG"),
    ("a.bmp", f.bmp_bytes(), "jpg", "JPEG"),
])
def test_format_conversions(client, src_name, src_bytes, target, pil_format):
    result, image = converted(client, src_name, src_bytes, target_format=target)
    assert image.format == pil_format
    assert result["filename"].endswith("." + target)
    assert result["stats"]["width"] == 40 and result["stats"]["height"] == 30


def test_transparent_png_to_jpg_uses_white_by_default(client):
    _, image = converted(client, "t.png", f.transparent_png_bytes(), target_format="jpg")
    assert image.convert("RGB").getpixel((5, 5)) == (255, 255, 255)


def test_transparent_png_to_jpg_uses_chosen_background(client):
    result, image = converted(client, "t.png", f.transparent_png_bytes(), target_format="jpg", background="#ff0000")
    r, g, b = image.convert("RGB").getpixel((5, 5))
    assert r > 240 and g < 20 and b < 20
    assert any("#ff0000" in note for note in result["notes"])


def test_exif_orientation_is_applied_and_exif_is_stripped(client):
    # Orientation 6 = rotate 90 degrees: a 40x30 landscape file displays as 30x40.
    source = f.jpeg_bytes((40, 30), exif_orientation=6)
    assert b"SecretCameraMaker" in source  # the fixture really carries EXIF

    response = upload(client, URL, "r.jpg", source, data={"target_format": "jpg"})
    assert response.status_code == 200, response.text
    raw = download(client, response.json()).content

    image = Image.open(io.BytesIO(raw))
    assert image.size == (30, 40)
    assert b"SecretCameraMaker" not in raw
    assert not image.getexif().get(0x010F)


def test_resize_keeps_aspect_ratio_from_width(client):
    result, image = converted(client, "a.png", f.png_bytes((100, 50)), target_format="png", width="50")
    assert image.size == (50, 25)


def test_resize_fits_inside_box_when_both_given(client):
    _, image = converted(client, "a.png", f.png_bytes((100, 50)), target_format="png", width="40", height="40")
    assert image.size == (40, 20)


def test_resize_exact_when_aspect_not_kept(client):
    _, image = converted(client, "a.png", f.png_bytes((100, 50)), target_format="png",
                         width="40", height="40", keep_aspect="false")
    assert image.size == (40, 40)


def test_same_format_keeps_jpeg_and_saves_bmp_as_png(client):
    _, jpg = converted(client, "a.jpg", f.jpeg_bytes(), target_format="same")
    assert jpg.format == "JPEG"
    result, bmp = converted(client, "a.bmp", f.bmp_bytes(), target_format="same")
    assert bmp.format == "PNG"
    assert any("BMP" in n for n in result["notes"])


def test_lower_quality_gives_smaller_jpeg(client):
    noisy = io.BytesIO()
    import os

    Image.frombytes("RGB", (200, 200), os.urandom(200 * 200 * 3)).save(noisy, "PNG")
    high, _ = converted(client, "n.png", noisy.getvalue(), target_format="jpg", quality="95")
    low, _ = converted(client, "n.png", noisy.getvalue(), target_format="jpg", quality="20")
    assert low["size_bytes"] < high["size_bytes"]


def test_oversized_dimensions_are_rejected(client):
    response = upload(client, URL, "a.png", f.png_bytes(), data={"target_format": "png", "width": "16000",
                                                                  "height": "16000", "keep_aspect": "false"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_option"


def test_invalid_image_content_is_rejected(client):
    # Valid PNG signature, garbage after it.
    response = upload(client, URL, "bad.png", b"\x89PNG\r\n\x1a\n" + b"not really an image" * 20,
                      data={"target_format": "jpg"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_file"


def test_wrong_signature_is_rejected_early(client):
    response = upload(client, URL, "fake.png", b"MZ this is an executable pretending to be a png",
                      data={"target_format": "jpg"})
    assert response.status_code == 422
    assert "does not match" in response.json()["error"]["message"]


def test_truncated_image_is_rejected(client):
    response = upload(client, URL, "cut.png", f.png_bytes((300, 300))[:200], data={"target_format": "jpg"})
    assert response.status_code == 422


def test_decompression_bomb_style_image_is_rejected(make_client):
    client = make_client(max_image_pixels=1_000_000)
    big = f.png_bytes((1500, 1500))  # 2.25 MP of flat colour: tiny file, huge pixel count
    assert len(big) < 100_000
    response = upload(client, URL, "bomb.png", big, data={"target_format": "jpg"})
    assert response.status_code == 422
    assert "pixel" in response.json()["error"]["message"]


def test_images_to_pdf_orders_pages_and_flattens_alpha(client):
    files = [("files", ("a.png", f.png_bytes((60, 40)), "image/png")),
             ("files", ("b.jpg", f.jpeg_bytes((30, 50)), "image/jpeg")),
             ("files", ("c.png", f.transparent_png_bytes(), "image/png"))]
    response = client.post("/api/convert/image-to-pdf", files=files, data={"page_size": "a4"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["stats"]["pages"] == 3 and result["media_type"] == "application/pdf"
    import pymupdf

    pdf = pymupdf.open(stream=download(client, result).content, filetype="pdf")
    assert pdf.page_count == 3
    assert pdf[0].rect.width > pdf[0].rect.height  # 60x40 landscape image -> landscape A4 page
    assert pdf[1].rect.width < pdf[1].rect.height  # 30x50 portrait image -> portrait A4 page
    assert len(pdf[0].get_images()) == 1 and len(pdf[1].get_images()) == 1
    pdf.close()


def test_images_to_pdf_rejects_non_images(client):
    files = [("files", ("a.png", f.png_bytes(), "image/png")), ("files", ("b.pdf", f.pdf_bytes(), "application/pdf"))]
    response = client.post("/api/convert/image-to-pdf", files=files, data={})
    assert response.status_code == 415
