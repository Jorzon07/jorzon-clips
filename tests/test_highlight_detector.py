from src.domain.services.highlight_detector import (
    AudioHighlightDetector,
    DetectorConfig,
    describe_input,
    input_role,
    multiplier_to_db,
)

STEP = 0.05  # OBS envía niveles unas 20 veces por segundo


def run(detector, segments, start=0.0):
    """segments: lista de (segundos, {fuente: dB}). Devuelve los momentos."""
    now = start
    found = []
    for seconds, levels in segments:
        end = now + seconds
        while now < end:
            highlight = detector.feed(now, levels)
            if highlight:
                found.append(highlight)
            now += STEP
    return found, now


def talking(db=-28.0):
    return {"Mic/Aux": db, "Audio del escritorio": -30.0}


def test_conversion_db():
    assert multiplier_to_db(1.0) == 0.0
    assert round(multiplier_to_db(0.1)) == -20
    assert multiplier_to_db(0) == -60.0


def test_un_grito_genera_un_momento():
    detector = AudioHighlightDetector()
    found, _ = run(detector, [
        (30, talking()),
        (2.0, talking(-10.0)),   # grito de 2 s
        (5, talking()),
    ])
    assert len(found) == 1
    assert found[0].is_mic
    assert found[0].peak_excess_db >= 15
    assert 1.5 <= found[0].ended_at - found[0].started_at <= 2.5


def test_hablar_normal_no_dispara():
    detector = AudioHighlightDetector()
    # Hablar con variaciones normales de volumen.
    segments = [(3, talking(-28.0 + (i % 4) * 2)) for i in range(40)]
    found, _ = run(detector, segments)
    assert found == []


def test_golpe_corto_no_cuenta():
    detector = AudioHighlightDetector()
    found, _ = run(detector, [
        (30, talking()),
        (0.2, talking(-5.0)),    # un golpe en la mesa
        (5, talking()),
    ])
    assert found == []


def test_antes_del_calentamiento_no_dispara():
    detector = AudioHighlightDetector()
    found, _ = run(detector, [(3, talking()), (2, talking(-8.0)), (3, talking())])
    assert found == []


def test_pausa_entre_momentos():
    detector = AudioHighlightDetector(DetectorConfig(cooldown_seconds=25))
    found, _ = run(detector, [
        (30, talking()),
        (2, talking(-10.0)),
        (5, talking()),
        (2, talking(-10.0)),     # demasiado pronto: se ignora
        (30, talking()),
        (2, talking(-10.0)),     # ya pasó la pausa
        (5, talking()),
    ])
    assert len(found) == 2


def test_juego_necesita_mas_margen():
    config = DetectorConfig(sensitivity="media")
    detector = AudioHighlightDetector(config)
    levels = {"Mic/Aux": -40.0, "Audio del escritorio": -25.0}
    loud_game = {"Mic/Aux": -40.0, "Audio del escritorio": -9.0}
    found, _ = run(detector, [(30, levels), (2, loud_game), (5, levels)])
    assert len(found) == 1
    assert not found[0].is_mic
    assert found[0].input_name == "Audio del escritorio"


def test_fuentes_ignoradas():
    detector = AudioHighlightDetector(ignored_inputs=["Alertas"])
    base = {"Mic/Aux": -28.0, "Alertas": -40.0}
    alert = {"Mic/Aux": -28.0, "Alertas": -3.0}
    found, _ = run(detector, [(30, base), (3, alert), (5, base)])
    assert found == []


def test_sensibilidad_baja_ignora_subidas_moderadas():
    moderate = [(30, talking()), (2, talking(-17.0)), (5, talking())]
    alta, _ = run(AudioHighlightDetector(DetectorConfig(sensitivity="alta")), moderate)
    baja, _ = run(AudioHighlightDetector(DetectorConfig(sensitivity="baja")), moderate)
    assert len(alta) == 1
    assert baja == []


def test_microfono_casi_siempre_en_silencio():
    # Si casi no hablas, un comentario normal no debe disparar,
    # pero un grito sí.
    detector = AudioHighlightDetector()
    quiet = {"Mic/Aux": -60.0}
    found, _ = run(detector, [(30, quiet), (2, {"Mic/Aux": -30.0}), (10, quiet)])
    assert found == []
    found, _ = run(detector, [(30, quiet), (2, {"Mic/Aux": -10.0}), (10, quiet)], start=100)
    assert len(found) == 1


def test_micro_con_poca_ganancia_tambien_dispara():
    # Hablas a -38 dBFS y gritas a -24: antes no llegaba al mínimo de -20.
    detector = AudioHighlightDetector()
    found, _ = run(detector, [
        (40, {"Mic/Aux": -38.0}),
        (2.0, {"Mic/Aux": -24.0}),
        (5, {"Mic/Aux": -38.0}),
    ])
    assert len(found) == 1 and found[0].is_mic


def test_tras_un_rato_sin_momentos_el_umbral_baja():
    detector = AudioHighlightDetector(DetectorConfig(drought_seconds=60))
    # +6 dB sobre lo habitual no basta con sensibilidad media (8 dB)…
    bump = [(2.0, talking(-22.0)), (8, talking())]
    found, now = run(detector, [(40, talking())] + bump)
    assert found == []
    # …pero tras varios minutos sin momentos, sí.
    found, now = run(detector, [(200, talking())] + bump, start=now)
    assert len(found) == 1
    assert detector.relax_db(now) == 0.0   # se reinicia tras un momento


def test_estadisticas_para_el_registro():
    detector = AudioHighlightDetector()
    run(detector, [(20, talking()), (1, talking(-12.0))])
    stats = detector.pop_stats()
    assert stats["Mic/Aux"][0] > -20 and stats["Mic/Aux"][3] > 0
    assert detector.pop_stats() == {}


def test_risas_de_discord_necesitan_mas_margen():
    def scenario(source):
        detector = AudioHighlightDetector(DetectorConfig(sensitivity="media"))
        base = {"Mic/Aux": -40.0, source: -30.0}
        laugh = {"Mic/Aux": -40.0, source: -18.0}   # +12 dB
        found, _ = run(detector, [(30, base), (2, laugh), (5, base)])
        return found

    # La misma subida cuenta en el audio del escritorio, pero no en Discord.
    assert len(scenario("Audio del escritorio")) == 1
    assert scenario("Discord") == []

    # Una carcajada de verdad en Discord sí cuenta.
    detector = AudioHighlightDetector(DetectorConfig(sensitivity="media"))
    base = {"Mic/Aux": -40.0, "Discord": -30.0}
    found, _ = run(detector, [(30, base), (2, {"Mic/Aux": -40.0, "Discord": -14.0}), (5, base)])
    assert len(found) == 1 and found[0].input_name == "Discord"


def test_roles_de_las_fuentes_de_obs():
    assert input_role("Mic/Aux") == "mic"
    assert input_role("Discord") == "friend"
    assert input_role("Audio Juegos") == "game"
    assert input_role("Captura de juego") == "game"
    assert input_role("Multichat (voz)") == "ignored"
    assert input_role("Alertas") == "ignored"
    assert input_role("Audio del escritorio") == "other"


def test_multichat_y_alertas_no_disparan():
    detector = AudioHighlightDetector()
    base = {"Mic/Aux": -40.0, "Multichat (voz)": -40.0, "Alertas": -40.0}
    loud = {"Mic/Aux": -40.0, "Multichat (voz)": -10.0, "Alertas": -5.0}
    found, _ = run(detector, [(30, base), (3, loud), (5, base)])
    assert found == []
    assert set(detector.snapshot()) == {"Mic/Aux"}


def _game(detector, mic_during):
    base = {"Mic/Aux": -40.0, "Audio Juegos": -35.0}
    boom = {"Mic/Aux": mic_during, "Audio Juegos": -21.0}   # +14 dB
    found, _ = run(detector, [(30, base), (2, boom), (5, base)])
    return found


def test_pico_del_juego_sin_reaccion_no_cuenta():
    assert _game(AudioHighlightDetector(), mic_during=-40.0) == []


def test_pico_del_juego_con_reaccion_del_micro_cuenta():
    # El micro sube 6 dB: no basta para un clip propio (pide 8),
    # pero confirma que reaccionaste al juego.
    found = _game(AudioHighlightDetector(), mic_during=-34.0)
    assert len(found) == 1
    assert found[0].input_name == "Audio Juegos"
    assert found[0].role == "game" and not found[0].is_mic


def test_pico_enorme_del_juego_cuenta_solo():
    detector = AudioHighlightDetector()
    base = {"Mic/Aux": -40.0, "Audio Juegos": -35.0}
    found, _ = run(detector, [(30, base), (2, {"Mic/Aux": -40.0, "Audio Juegos": -12.0}), (5, base)])
    assert len(found) == 1


def test_descripcion_para_gemini():
    assert describe_input("Mic/Aux", True) == "micrófono del streamer"
    assert "Discord" in describe_input("Discord")
    assert "juego" in describe_input("Audio Juegos")
