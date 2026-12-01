import io

import pytest
from PIL import Image

import app as service


def png(color, size=(32, 32), mode="RGB"):
    data = io.BytesIO()
    Image.new(mode, size, color).save(data, "PNG")
    data.seek(0)
    return data


@pytest.fixture
def client():
    return service.app.test_client()


def upload(client, data):
    return client.post("/analyze", data={"image": (data, "image.png")}, content_type="multipart/form-data")


@pytest.mark.parametrize(
    "color, category, infrared",
    [
        ((0, 0, 0), "dark", True),
        ((128, 128, 128), "medium", True),
        ((255, 255, 255), "bright", True),
        ((230, 120, 40), "medium", False),
    ],
)
def test_analyze_upload(client, color, category, infrared):
    response = upload(client, png(color))
    assert response.status_code == 200
    assert response.json["category"] == category
    assert response.json["is_infrared"] is infrared


def test_analyze_url(client, monkeypatch):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def raise_for_status(self):
            pass

        def iter_content(self, _):
            yield png((255, 255, 255)).read()

    monkeypatch.setattr(service.requests, "get", lambda *a, **kw: FakeResponse())
    response = client.post("/analyze", json={"url": "http://camera.local/snapshot.jpg"})
    assert response.status_code == 200
    assert response.json["category"] == "bright"


@pytest.mark.parametrize(
    "kwargs, error",
    [
        ({"json": {}}, "Missing 'url'"),
        ({"json": {"url": "file:///etc/passwd"}}, "Only http and https URLs are supported"),
        ({"data": "x", "content_type": "text/plain"}, "Unsupported Content-Type"),
        ({"data": {}, "content_type": "multipart/form-data"}, "Missing image file"),
    ],
)
def test_bad_requests(client, kwargs, error):
    response = client.post("/analyze", **kwargs)
    assert response.status_code == 400
    assert response.json["error"] == error


def test_not_an_image(client):
    response = upload(client, io.BytesIO(b"not an image"))
    assert response.status_code == 400
    assert response.json["error"] == "Not a valid image"


def test_too_large(client):
    response = upload(client, io.BytesIO(b"0" * (service.MAX_IMAGE_BYTES + 1)))
    assert response.status_code == 413


def test_too_many_pixels(client, monkeypatch):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)
    response = upload(client, png(0, size=(64, 64), mode="L"))
    assert response.status_code == 400
    assert response.json["error"] == "Image has too many pixels"


def test_healthz(client):
    assert client.get("/healthz").json == {"status": "ok"}


def test_config_defaults_and_overrides(tmp_path):
    assert service.load_config(tmp_path / "missing.yaml") == service.DEFAULT_CONFIG
    path = tmp_path / "config.yaml"
    path.write_text("brightness_thresholds:\n  dark: 50\ninfrared_threshold: 8\n")
    assert service.load_config(path) == {"brightness_thresholds": {"dark": 50, "medium": 170}, "infrared_threshold": 8}
