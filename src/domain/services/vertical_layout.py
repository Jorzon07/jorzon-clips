
"""Cálculo del formato vertical 9:16 con la cámara arriba.

A partir de la posición de la cámara dentro del vídeo 16:9 se monta
un vídeo 1080x1920: la cámara ocupa la franja superior y el juego,
recortado por el centro, la inferior. Python puro.
"""

from dataclasses import dataclass


OUT_W = 1080
OUT_H = 1920

# Filtros para que la cámara ampliada se vea menos pixelada.
CAMERA_CLEANUP = "hqdn3d=2:1.5:3:3"
CAMERA_SHARPEN = "unsharp=5:5:0.7:5:5:0"
# La cámara nunca ocupa más de este alto en el vertical.
MAX_CAMERA_H = 760
MIN_CAMERA_H = 420


def _even(value):
    return max(2, int(round(value / 2.0)) * 2)


@dataclass(frozen=True)
class Crop:
    x: int
    y: int
    w: int
    h: int

    def filter(self):
        return f"crop={self.w}:{self.h}:{self.x}:{self.y}"


@dataclass(frozen=True)
class StackedLayout:
    camera: Crop
    game: Crop
    camera_h: int
    game_h: int

    @property
    def seam_y(self):
        """Altura de la unión entre cámara y juego (para los subtítulos)."""
        return self.camera_h


def parse_rect(text):
    """'x,y,w,h' en fracciones -> tupla, o None si no es válido."""
    if not text:
        return None
    try:
        values = [float(part) for part in str(text).split(",")]
    except ValueError:
        return None
    if len(values) != 4:
        return None
    x, y, w, h = values
    if w <= 0.02 or h <= 0.02 or x < 0 or y < 0 or x + w > 1.001 or y + h > 1.001:
        return None
    return x, y, w, h


def format_rect(rect):
    return ",".join(f"{value:.4f}" for value in rect)


def stacked_layout(in_w, in_h, camera_rect):
    """Calcular los recortes para cámara arriba + juego abajo."""
    x, y, w, h = camera_rect

    cam = Crop(
        x=_even(x * in_w),
        y=_even(y * in_h),
        w=_even(w * in_w),
        h=_even(h * in_h),
    )
    cam = Crop(
        x=min(cam.x, in_w - 2), y=min(cam.y, in_h - 2),
        w=min(cam.w, in_w - min(cam.x, in_w - 2)),
        h=min(cam.h, in_h - min(cam.y, in_h - 2)),
    )

    # Alto que tendría la cámara a 1080 de ancho.
    natural_h = OUT_W * cam.h / cam.w
    camera_h = _even(min(MAX_CAMERA_H, max(MIN_CAMERA_H, natural_h)))

    # Ajustar el recorte de la cámara a la proporción de su franja,
    # quitando por los lados o por arriba/abajo, siempre centrado.
    target_ratio = OUT_W / camera_h
    if cam.w / cam.h > target_ratio:
        new_w = _even(cam.h * target_ratio)
        cam = Crop(cam.x + (cam.w - new_w) // 2 // 2 * 2, cam.y, new_w, cam.h)
    else:
        new_h = _even(cam.w / target_ratio)
        cam = Crop(cam.x, cam.y + (cam.h - new_h) // 2 // 2 * 2, cam.w, new_h)

    game_h = OUT_H - camera_h
    game_ratio = OUT_W / game_h

    # Juego: recorte central con la proporción de su franja.
    game_w = _even(in_h * game_ratio)
    if game_w <= in_w:
        game = Crop((in_w - game_w) // 2 // 2 * 2, 0, game_w, in_h - in_h % 2)
    else:
        crop_h = _even(in_w / game_ratio)
        game = Crop(0, (in_h - crop_h) // 2 // 2 * 2, in_w - in_w % 2, crop_h)

    return StackedLayout(camera=cam, game=game, camera_h=camera_h, game_h=game_h)


def stacked_filter(layout, subtitles_filter=None):
    """filter_complex de FFmpeg para el formato con cámara arriba."""
    chain = (
        "[0:v]split=2[cam_in][game_in];"
        # La cámara suele ser pequeña en la grabación y se amplía mucho:
        # quitar ruido antes de ampliar, ampliar con lanczos y enfocar un
        # poco disimula los píxeles.
        f"[cam_in]{layout.camera.filter()},{CAMERA_CLEANUP},"
        f"scale={OUT_W}:{layout.camera_h}:flags=lanczos,{CAMERA_SHARPEN},"
        "setsar=1[cam];"
        f"[game_in]{layout.game.filter()},"
        f"scale={OUT_W}:{layout.game_h}:flags=lanczos,setsar=1[game];"
        "[cam][game]vstack=inputs=2"
    )
    if subtitles_filter:
        chain += f",{subtitles_filter}"
    return chain + "[vout]"


def blurred_filter(subtitles_filter=None):
    """Vídeo completo centrado sobre un fondo desenfocado."""
    chain = (
        "[0:v]split=2[bg][fg];"
        f"[bg]scale={OUT_W}:{OUT_H}:force_original_aspect_ratio=increase,"
        f"crop={OUT_W}:{OUT_H},boxblur=20:2[blur];"
        f"[fg]scale={OUT_W}:{OUT_H}:force_original_aspect_ratio=decrease:flags=lanczos[front];"
        "[blur][front]overlay=(W-w)/2:(H-h)/2,setsar=1"
    )
    if subtitles_filter:
        chain += f",{subtitles_filter}"
    return chain + "[vout]"
