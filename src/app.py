import colorsys
import io
import logging
import os
from pathlib import Path

import requests
import yaml
from flask import Flask, jsonify, request
from PIL import Image, UnidentifiedImageError
from werkzeug.exceptions import HTTPException

DEFAULT_CONFIG = {
    "brightness_thresholds": {"dark": 85, "medium": 170},
    "infrared_threshold": 10,
}

MAX_IMAGE_BYTES = 10 * 1024 * 1024
DOWNLOAD_TIMEOUT = 5

# Pillow raises DecompressionBombError above twice this many pixels.
Image.MAX_IMAGE_PIXELS = 50_000_000

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("is-it-dark")


def load_config(path):
    """The defaults, overridden by the values in the config file when there is one."""
    config = {
        "brightness_thresholds": dict(DEFAULT_CONFIG["brightness_thresholds"]),
        "infrared_threshold": DEFAULT_CONFIG["infrared_threshold"],
    }
    path = Path(path)
    if not path.is_file():
        log.info("No config file at %s, using the defaults", path)
        return config
    with path.open() as f:
        loaded = yaml.safe_load(f) or {}
    config["brightness_thresholds"].update(loaded.get("brightness_thresholds") or {})
    if "infrared_threshold" in loaded:
        config["infrared_threshold"] = loaded["infrared_threshold"]
    return config


CONFIG = load_config(os.environ.get("CONFIG_PATH", Path(__file__).with_name("config.yaml")))

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_IMAGE_BYTES


def analyze_image_brightness(image):
    histogram = image.convert("L").histogram()
    pixels = sum(histogram)
    if pixels == 0:
        raise ValueError("Empty image")

    brightness = sum(i * count for i, count in enumerate(histogram)) / pixels

    thresholds = CONFIG["brightness_thresholds"]
    if brightness < thresholds["dark"]:
        category = "dark"
    elif brightness < thresholds["medium"]:
        category = "medium"
    else:
        category = "bright"

    return {"brightness": round(brightness, 2), "category": category}


def is_infrared_image(image):
    """An image is likely infrared when its average saturation (HSV) is below the threshold."""
    pixels = image.convert("RGB").resize((64, 64)).get_flattened_data()
    saturations = [colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)[1] * 100 for r, g, b in pixels]
    return sum(saturations) / len(saturations) < CONFIG["infrared_threshold"]


def download(url):
    if not url.startswith(("http://", "https://")):
        raise ValueError("Only http and https URLs are supported")
    with requests.get(url, timeout=DOWNLOAD_TIMEOUT, stream=True) as response:
        response.raise_for_status()
        data = io.BytesIO()
        for chunk in response.iter_content(64 * 1024):
            data.write(chunk)
            if data.tell() > MAX_IMAGE_BYTES:
                raise ValueError("Image is too large")
    data.seek(0)
    return data


def load_image_from_request(req):
    if req.content_type and req.content_type.startswith("multipart/form-data"):
        if "image" not in req.files:
            raise ValueError("Missing image file")
        source = req.files["image"].stream
    elif req.is_json:
        data = req.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get("url"), str):
            raise ValueError("Missing 'url'")
        source = download(data["url"])
    else:
        raise ValueError("Unsupported Content-Type")

    try:
        image = Image.open(source)
        image.load()
    except (UnidentifiedImageError, OSError) as e:
        raise ValueError("Not a valid image") from e
    except Image.DecompressionBombError as e:
        raise ValueError("Image has too many pixels") from e
    return image


@app.route("/healthz")
def healthz():
    return jsonify({"status": "ok"})


@app.route("/analyze", methods=["POST"])
def analyze():
    try:
        image = load_image_from_request(request)
        return jsonify({**analyze_image_brightness(image), "is_infrared": is_infrared_image(image)})
    except HTTPException:
        raise
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except requests.RequestException as e:
        log.warning("Failed to download image: %s", e)
        return jsonify({"error": f"Failed to download image: {e}"}), 502
    except Exception:
        log.exception("Failed to analyze image")
        return jsonify({"error": "Failed to analyze image"}), 500


@app.errorhandler(413)
def too_large(_):
    return jsonify({"error": "Image is too large"}), 413


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
