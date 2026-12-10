"""Ajustes de calidad del códec de vídeo, iguales en toda la app.

La calidad final depende sobre todo de la grabación de OBS: si se graba
a poco bitrate (p. ej. 5000 kbps en 1080p60), el vídeo ya sale con
bloques y recodificarlo no lo arregla. Estos ajustes procuran no añadir
más pérdida encima:

- NVENC en VBR con calidad constante (-cq) y sin tope bajo de bitrate.
- AQ espacial y temporal: reparte mejor los bits en zonas planas y
  oscuras (cielo, menús, sombras), donde más se notan los bloques.
- Look-ahead y B-frames como referencia: mejor calidad a igual tamaño.
"""

# Calidad constante: más bajo = mejor calidad y archivo más grande.
# "final": lo que se sube a YouTube/TikTok. "intermediate": archivos que
# se vuelven a codificar después (casi sin pérdida para no acumularla).
_NVENC_CQ = {"final": 20, "intermediate": 16}
_X264_CRF = {"final": 19, "intermediate": 15}


def video_encoder_args(encoder, quality="final", x264_preset="faster"):
    """Argumentos de FFmpeg para codificar el vídeo con ese códec."""
    if encoder == "h264_nvenc":
        return [
            "-c:v", "h264_nvenc", "-preset", "p6", "-tune", "hq",
            "-rc", "vbr", "-cq", str(_NVENC_CQ[quality]), "-b:v", "0",
            "-spatial-aq", "1", "-temporal-aq", "1",
            "-rc-lookahead", "20", "-bf", "3", "-b_ref_mode", "middle",
            "-profile:v", "high",
        ]
    return [
        "-c:v", "libx264", "-preset", x264_preset,
        "-crf", str(_X264_CRF[quality]), "-profile:v", "high",
    ]
