import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt6")

from PyQt6.QtGui import QImage, QPainter
from PyQt6.QtWidgets import QApplication

from singlayer.pipeline_strip import STAGES, PipelineStrip, stages_from_result


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_result_tiers_map_to_stage_states_without_lyrics():
    raw = {"lines": [{"text": "secret words", "start": 1, "end": 2}] * 7}
    verified = {"verification": "verified", "source": "lrclib", "clock": {"speed": 1.206, "anchors": 35},
                "segments": 2, "coverage": .997, "lines": [{"text": "secret words"}]}
    stages = stages_from_result(verified, raw)
    assert stages["hear"] == ("done", "7 frases oídas")
    assert stages["clock"][0] == "done" and "1.21×" in stages["clock"][1] and "35" in stages["clock"][1]
    assert stages["segments"] == ("done", "2 tramos · bucle o corte")
    assert stages["verdict"][0] == "done" and "100%" in stages["verdict"][1]
    assert "secret" not in " ".join(detail for _, detail in stages.values())
    approximate = {"verification": "approximate", "source": "netease", "clock": {"speed": .8032, "anchors": 0}}
    stages = stages_from_result(approximate, raw)
    assert stages["clock"] == ("warning", "0.80× · por duración") and stages["verdict"][0] == "warning"
    assert stages_from_result({"verification": "shaped", "clock": {"speed": 1.2}}, raw)["verdict"][1] == "sin palabras reconocidas"
    assert stages_from_result({"verification": "unadjusted", "clock": None}, raw)["clock"] == ("skipped", "sin reloj")
    transcript = stages_from_result({"lines": []}, raw, route="transcript")
    assert transcript["catalog"] == ("skipped", "sin catálogo") and transcript["verdict"] == ("done", "transcrito")


def test_strip_pulses_only_while_a_stage_runs_and_paints(app):
    strip = PipelineStrip()
    strip.resize(600, 46)
    assert [key for key, _ in STAGES] == ["hear", "catalog", "clock", "segments", "verdict"]
    assert not strip.pulse.isActive()
    strip.set_engine("Whisper.cpp · Vulkan", "GPU Vulkan validada")
    strip.set_stage("hear", "running", "3/8 fragmentos")
    assert strip.pulse.isActive() and strip.running() == ["hear"]
    assert "motor: Whisper.cpp · Vulkan · GPU Vulkan validada" in strip.summary()
    assert "oír: running · 3/8 fragmentos" in strip.summary()
    image = QImage(600, 46, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    strip.render(painter)
    painter.end()
    assert any(image.pixelColor(x, 12).alpha() for x in range(0, 600, 3))
    strip.set_stages(stages_from_result({"verification": "verified", "source": "lrclib", "clock": {"speed": 1.2, "anchors": 4},
                                         "segments": 1, "coverage": .9}, {"lines": []}))
    assert not strip.pulse.isActive() and strip.running() == []
    with pytest.raises(ValueError):
        strip.set_stage("hear", "flying")
    strip.reset()
    assert all(stage["state"] == "pending" for stage in strip.stages.values()) and strip.engine == ""
