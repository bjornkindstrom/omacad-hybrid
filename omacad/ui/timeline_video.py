"""Export > Timeline Video: the design being built, from its first step to its last.

Every step that changed a body is shown for a moment, drawn from the solids the rebuild already keeps for each step
(`doc.step_states`), so neither the document nor the history marker is touched."""
import math
from typing import Dict, List

import numpy as np

SPEEDS = {"Slow (2 s per step)": 2.0, "Normal (1 s per step)": 1.0, "Fast (0.4 s per step)": 0.4}
HOLD_SECONDS = 2.0          # the finished model stays in the picture this long
SECONDS_PER_TURN = 12.0     # when the model turns meanwhile
DEFAULTS = {"speed": "Normal (1 s per step)", "distance": "Medium", "turn": True}


def build_stages(doc) -> List[Dict[str, object]]:
    """[{body id: Body}] after each step that changed what there is to see. Bodies hidden or made construction bodies
    in the finished design stay out; one that a later step used up (a cutting tool) is shown until then."""
    from omacad.model.features.base import Body
    from omacad.model.kernel import CadKernel
    limit = min(doc.timeline.marker_index, len(doc.timeline.features))
    if any(i not in doc.step_states for i in range(limit + 1)):
        doc.timeline.recompute(doc)         # steps just added were run on their own: fill in the states between them
    stages, previous, meshes = [], None, {}
    for index in sorted(doc.step_states):
        solids = {}
        for body_id, solid in doc.step_states[index].items():
            final = doc.bodies.get(body_id)
            if solid is None or solid.is_empty() or (final is not None and (not final.visible or final.construction)):
                continue
            solids[body_id] = solid
        if not solids and previous is None:
            continue
        if previous is not None and solids.keys() == previous.keys() and all(solids[b] is previous[b] for b in solids):
            continue
        previous = solids
        stage = {}
        for body_id, solid in solids.items():
            if id(solid) not in meshes:
                meshes[id(solid)] = CadKernel.extract_render_mesh(solid)
            final = doc.bodies.get(body_id)
            body = Body(body_id, final.name if final else body_id, solid, meshes[id(solid)])
            body.color = list(final.color if final else doc.body_colors.get(body_id, doc.DEFAULT_BODY_COLOR))
            stage[body_id] = body
        stages.append(stage)
    return stages


def frame_count(stages: int, seconds: float, fps: int) -> int:
    return max(1, round(seconds * fps)) * max(0, stages - 1) + round((seconds + HOLD_SECONDS) * fps)


def timeline_frames(viewport, stages, seconds: float, fps: int, turn: bool, fill=None):
    """The video's images. The camera is set once for all steps, so the model grows in place; everything is put back."""
    from omacad.ui.media_export import frame_boxes, model_only
    start = viewport.azimuth, np.array(viewport.target, copy=True), viewport.distance
    per_step = max(1, round(seconds * fps))
    total = frame_count(len(stages), seconds, fps)
    with model_only(viewport):
        try:
            if fill:
                frame_boxes(viewport, fill, [b.manifold.bounding_box() for stage in stages for b in stage.values()])
            for i in range(total):
                viewport.replay_bodies = stages[min(i // per_step, len(stages) - 1)]
                if turn:
                    viewport.azimuth = (start[0] + 360.0 * i / (SECONDS_PER_TURN * fps)) % 360.0
                yield viewport.grabFramebuffer()
        finally:
            viewport.replay_bodies = None
            viewport.azimuth, viewport.target, viewport.distance = start


def ask_options(window, steps: int):
    """{speed, distance, turn} from a small dialog that also tells how long the video becomes; None = cancelled."""
    from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel
    from omacad.ui.media_export import DISTANCES
    from omacad.ui.settings import get_settings
    last = {**DEFAULTS, **(get_settings().get("timeline_video") or {})}
    dialog = QDialog(window)
    dialog.setWindowTitle("Timeline Video")
    form = QFormLayout(dialog)
    speed, distance = QComboBox(), QComboBox()
    speed.addItems(SPEEDS)
    speed.setCurrentText(last["speed"])
    distance.addItems(DISTANCES)
    distance.setCurrentText(last["distance"])
    turn = QCheckBox("Turn the model meanwhile")
    turn.setChecked(bool(last["turn"]))
    length = QLabel()

    def show_length():
        length.setText(f"{steps} steps, {math.ceil(steps * SPEEDS[speed.currentText()] + HOLD_SECONDS)} seconds")
    speed.currentTextChanged.connect(lambda *_: show_length())
    show_length()
    form.addRow("Speed:", speed)
    form.addRow("Camera distance:", distance)
    form.addRow("", turn)
    form.addRow("Length:", length)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    accepted = dialog.exec()
    dialog.deleteLater()
    if not accepted:
        return None
    options = {"speed": speed.currentText(), "distance": distance.currentText(), "turn": turn.isChecked()}
    get_settings().set("timeline_video", options)
    return options


def run(window) -> None:
    from omacad import busy
    from omacad.ui import media_export as media
    if window.doc.active_sketch:
        window.on_finish_sketch()
    stages = busy.run("Preparing the steps…", lambda: build_stages(window.doc))
    if not stages:
        window.status_label.setText("Timeline Video: the design has no step that makes a body.")
        return
    options = ask_options(window, len(stages))
    if options is None:
        return
    path = media._save_path(window, "Save Timeline Video", media.VIDEO_FILTERS, media._base_name(window) + " timeline.mp4")
    if not path:
        return
    seconds, fps = SPEEDS[options["speed"]], media.video_fps(path)

    def record(progress):
        frames = timeline_frames(window.viewport, stages, seconds, fps, options["turn"], media.DISTANCES[options["distance"]])
        return media.write_video(frames, frame_count(len(stages), seconds, fps), path, progress)
    media.record_with_progress(window, "Timeline Video", "Recording the steps…", path, record)
