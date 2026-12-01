# 🌓 is-it-dark

A small API that looks at an image (an upload or a URL) and tells:

- **Brightness**: the average brightness (0–255) and a category: `dark`, `medium` or `bright`.
- **Infrared**: whether the image is likely an infrared (grayscale) camera image.

Handy for home automation, for example to check a camera snapshot before switching on a light.

## Running it

### Container

```bash
podman run -p 5000:5000 ghcr.io/x-real-ip/is-it-dark:latest
```

Images are tagged `latest`, the commit sha and, for a release, its version (`v0.3.0` → `0.3.0`).
The container runs as a non-root user and serves the app with gunicorn.

With your own thresholds:

```bash
podman run -p 5000:5000 -v ./config.yaml:/app/config.yaml:ro ghcr.io/x-real-ip/is-it-dark:latest
```

Compose:

```yaml
services:
  is-it-dark:
    image: ghcr.io/x-real-ip/is-it-dark:latest
    ports:
      - "5000:5000"
    volumes:
      - ./config.yaml:/app/config.yaml:ro # optional
    restart: unless-stopped
```

### Kubernetes

An example deployment is in [x-real-ip/gitops](https://github.com/x-real-ip/gitops/tree/main/manifests/is-it-dark).
Use `GET /healthz` for the liveness and readiness probes.

### Locally

Python 3.15:

```bash
pip install -r requirements-dev.txt
python src/app.py   # development server on port 5000
pytest              # tests
ruff check . && ruff format --check src tests
```

## Configuration

The config file is optional. Without it these defaults are used:

```yaml
brightness_thresholds:
  dark: 85 # below this: dark
  medium: 170 # below this: medium, else bright

# Below this average saturation (0-100) the image counts as infrared.
infrared_threshold: 10
```

The file is read from `/app/config.yaml` in the container (next to `app.py` when running locally), or from the
path in `CONFIG_PATH`. Values you leave out keep their default.

## API

### `POST /analyze`

Send the image as a multipart upload in the field `image`:

```bash
curl -F "image=@snapshot.jpg" http://localhost:5000/analyze
```

or a JSON body with an http(s) URL to download it from (5 s timeout):

```bash
curl -H "Content-Type: application/json" -d '{"url": "http://camera.local/snapshot.jpg"}' \
  http://localhost:5000/analyze
```

Response:

```json
{
  "brightness": 75.4,
  "category": "dark",
  "is_infrared": false
}
```

- `brightness`: average brightness of the grayscale image, 0 (black) to 255 (white).
- `category`: `dark`, `medium` or `bright`, from the thresholds above.
- `is_infrared`: `true` when the average saturation is below `infrared_threshold`.

Errors come back as `{"error": "..."}`:

| Status | When |
| ------ | ---- |
| 400 | No image or URL, an unsupported content type or URL, not an image, or too many pixels (over 100 million) |
| 413 | The image is larger than 10 MB |
| 502 | The URL could not be downloaded |
| 500 | Anything else (logged) |

### `GET /healthz`

Returns `{"status": "ok"}`.
