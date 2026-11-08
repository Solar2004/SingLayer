"""A small strip of the lyric pipeline: which stage runs, with what, and why.

Five nodes (hear, catalog, clock, segments, verdict) joined by a line. Each
node shows a state and a short detail; the running node breathes. Nothing
here is invented: states come from worker events and the result document,
and the pulse stops the moment no stage is running.
"""

import math

from PyQt6.QtCore import QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget

STAGES = (("hear", "oír"), ("catalog", "catálogo"), ("clock", "reloj"), ("segments", "tramos"), ("verdict", "veredicto"))
STATES = ("pending", "running", "done", "skipped", "warning", "error")
GLYPH = {"done": "✓", "skipped": "·", "warning": "!", "error": "✗"}


def stages_from_result(document, raw_document=None, route="alignment"):
    """Node states for a finished whole-track result; counts only, never lyrics."""
    heard = len((raw_document or {}).get("lines") or [])
    stages = {"hear": ("done", f"{heard} frases oídas")}
    if route == "transcript" or not document or document.get("verification") is None:
        stages.update(catalog=("skipped", "sin catálogo"), clock=("skipped", "tiempos del motor"),
                      segments=("skipped", ""), verdict=("done", "transcrito"))
        return stages
    verification = document["verification"]
    clock = document.get("clock") or {}
    speed = f"{clock['speed']:.2f}×" if clock else ""
    stages["catalog"] = ("done", document.get("source") or "catálogo")
    if verification == "verified":
        stages["clock"] = ("done", f"{speed} · {clock.get('anchors', 0)} referencias")
        count = document.get("segments") or 1
        stages["segments"] = ("done", "1 tramo" if count == 1 else f"{count} tramos · bucle o corte")
        stages["verdict"] = ("done", f"verificado · {document.get('coverage', 0):.0%} de la voz")
    elif verification == "estimated":
        stages["clock"] = ("done", f"{speed} · {clock.get('anchors', 0)} referencias")
        stages["segments"] = ("skipped", "un solo reloj")
        stages["verdict"] = ("warning", f"estimado · {document.get('coverage', 0):.0%} de la voz")
    elif verification == "shaped":
        stages["clock"] = ("done", f"{speed} · por la forma de la voz")
        stages["segments"] = ("skipped", "un solo reloj")
        stages["verdict"] = ("warning", "sin palabras reconocidas")
    elif verification == "approximate":
        stages["clock"] = ("warning", f"{speed} · por duración")
        stages["segments"] = ("skipped", "")
        stages["verdict"] = ("warning", "aproximado")
    else:
        stages["clock"] = ("skipped", "sin reloj")
        stages["segments"] = ("skipped", "")
        stages["verdict"] = ("warning", "catálogo sin ajustar")
    return stages


class PipelineStrip(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(58)
        self.setMaximumHeight(58)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("Etapas de la letra")
        self.engine = ""
        self.engine_reason = ""
        self.phase = 0.0
        self.pulse = QTimer(self)
        self.pulse.setInterval(90)
        self.pulse.timeout.connect(self._tick)
        self.reset()

    def reset(self):
        self.stages = {key: {"state": "pending", "detail": ""} for key, _ in STAGES}
        self.engine = self.engine_reason = ""
        self._refresh()

    def set_engine(self, label, reason=""):
        self.engine, self.engine_reason = label, reason
        self._refresh()

    def set_stage(self, key, state, detail=""):
        if key not in self.stages or state not in STATES:
            raise ValueError(f"etapa o estado desconocido: {key} {state}")
        self.stages[key] = {"state": state, "detail": detail}
        self._refresh()

    def set_stages(self, stages):
        for key, (state, detail) in stages.items():
            self.set_stage(key, state, detail)

    def running(self):
        return [key for key, stage in self.stages.items() if stage["state"] == "running"]

    def _refresh(self):
        if self.running():
            if not self.pulse.isActive():
                self.pulse.start()
        else:
            self.pulse.stop()
            self.phase = 0.0
        self.setToolTip(self.summary())
        self.update()

    def summary(self):
        lines = [f"{title}: {stage['state']}" + (f" · {stage['detail']}" if stage["detail"] else "")
                 for (key, title), stage in zip(STAGES, self.stages.values())]
        if self.engine:
            lines.insert(0, f"motor: {self.engine}" + (f" · {self.engine_reason}" if self.engine_reason else ""))
        return "\n".join(lines)

    def _tick(self):
        self.phase = (self.phase + 0.18) % (2 * math.pi)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()
        count = len(STAGES)
        margin = 10
        span = max(1, width - 2 * margin)
        radius = 5
        top, y = 12, 26
        xs = [margin + span * i / (count - 1) for i in range(count)]
        small = QFont(painter.font())
        small.setPointSize(8)
        painter.setFont(small)
        if self.engine:
            painter.setPen(QPen(QColor("#aaaaaa"), 1))
            text = "motor: " + self.engine + (f" · {self.engine_reason}" if self.engine_reason else "")
            painter.drawText(QRectF(0, 0, width, top), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                             painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, width))
        painter.setPen(QPen(QColor("#535354"), 1.5))
        painter.drawLine(int(xs[0]), y, int(xs[-1]), y)
        glow = 0.5 + 0.5 * math.sin(self.phase)
        slot = span / (count - 1)
        for i, (x, (key, title)) in enumerate(zip(xs, STAGES)):
            stage = self.stages[key]
            state = stage["state"]
            color = {"pending": QColor("#535354"), "running": QColor("#eeeeee"), "done": QColor("#dddddd"),
                     "skipped": QColor("#777777"), "warning": QColor("#cfcfcf"), "error": QColor("#eeeeee")}[state]
            if state == "running":
                halo = QColor(color)
                halo.setAlphaF(0.15 + 0.35 * glow)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(halo)
                painter.drawEllipse(QRectF(x - radius - 4, y - radius - 4, 2 * (radius + 4), 2 * (radius + 4)))
            painter.setPen(QPen(color, 1.5))
            painter.setBrush(color if state in {"done", "running"} else QColor("#1a1a1c"))
            painter.drawEllipse(QRectF(x - radius, y - radius, 2 * radius, 2 * radius))
            if state in GLYPH:
                painter.setPen(QPen(QColor("#1a1a1c") if state == "done" else color, 1))
                painter.drawText(QRectF(x - radius, y - radius - 1, 2 * radius, 2 * radius), Qt.AlignmentFlag.AlignCenter, GLYPH[state])
            painter.setPen(QPen(QColor("#aaaaaa") if state != "pending" else QColor("#666666"), 1))
            text = title if not stage["detail"] else f"{title} · {stage['detail']}"
            # Edge labels hug their edge so nothing is drawn outside the widget.
            if i == 0:
                box, align = QRectF(0, y + radius + 3, x + slot / 2 - 3, height - y - radius - 3), Qt.AlignmentFlag.AlignLeft
            elif i == count - 1:
                left = x - slot / 2 + 3
                box, align = QRectF(left, y + radius + 3, width - left, height - y - radius - 3), Qt.AlignmentFlag.AlignRight
            else:
                box, align = QRectF(x - slot / 2, y + radius + 3, slot, height - y - radius - 3), Qt.AlignmentFlag.AlignHCenter
            painter.drawText(box, align | Qt.AlignmentFlag.AlignTop,
                             painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(box.width()) - 4))
        painter.end()
