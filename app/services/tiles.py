from datetime import UTC, datetime, timedelta
from io import BytesIO
from typing import List

from PIL import Image

from app.models import RadarFrame


def generate_tile_png(product: str, timestamp: str, z: int, x: int, y: int) -> bytes:
    """
    Placeholder tile rendering.
    Replace with real Py-ART gridded radar raster sampling.
    """
    img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    pixels = img.load()
    for py in range(256):
        for px in range(256):
            val = (px + py + x * 3 + y * 5 + z * 9) % 255
            if product == "reflectivity":
                pixels[px, py] = (val // 2, val, max(0, 255 - val), 170)
            else:
                toward = min(255, val * 2)
                away = min(255, (255 - val) * 2)
                pixels[px, py] = (away, toward, 0, 150)

    output = BytesIO()
    img.save(output, format="PNG")
    return output.getvalue()


def build_recent_frames(product: str, count: int = 8) -> List[RadarFrame]:
    now = datetime.now(tz=UTC).replace(second=0, microsecond=0)
    frames: List[RadarFrame] = []
    for idx in range(count):
        ts = now - timedelta(minutes=idx * 5)
        ts_str = ts.isoformat()
        frames.append(
            RadarFrame(
                product=product,
                timestamp=ts_str,
                tile_url_template=f"/tiles/{product}/{ts_str}/{{z}}/{{x}}/{{y}}.png",
            )
        )
    return list(reversed(frames))
