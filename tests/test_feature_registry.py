"""Every kind of step loads from its saved form through FEATURE_CLASSES (Feature.from_dict)."""
import importlib
import json
import pkgutil

import pytest

import omacad.model.features as features
from omacad.model.features.base import Feature
from omacad.model.features.registry import FEATURE_CLASSES

PATH = ["sketch_2", ["line_1", "arc_2"]]
# kinds no project file in tests/data holds: saved, loaded and saved again
SAMPLES = {
    "sweep": dict(sketch_id="sketch_1", profile_idx=1, path=PATH, operation="join", twist=30.0, extra_profiles=[2]),
    "pipe": dict(path=PATH, diameter=7.0, thickness=1.5, operation="cut"),
    "linked_sketch": dict(source_sketch_id="sketch_1", target_sketch_id="sketch_2",
                          target_plane_spec={"plane_name": "XZ"}, scale=2.0),
    "wavy_slices": dict(target_body_id="body_1", waves=7, slice_height=3.0, amplitude=1.25),
    "lithophane": dict(translation=[1.0, 2.0, 3.0], width=80.0, gamma=1.3),
}


def test_every_step_class_is_registered_under_its_type():
    for module in pkgutil.iter_modules(features.__path__):
        importlib.import_module(f"omacad.model.features.{module.name}")
    found, todo = set(), [Feature]
    while todo:
        for cls in todo.pop().__subclasses__():
            todo.append(cls)
            if cls.__module__.startswith("omacad.model.features."):
                found.add(cls)
    assert found == set(FEATURE_CLASSES.values())


@pytest.mark.parametrize("kind", sorted(SAMPLES))
def test_step_survives_saving_and_loading(kind):
    step = FEATURE_CLASSES[kind]("f_1", "Step", **SAMPLES[kind])
    assert step.feature_type == kind
    saved = json.loads(json.dumps(step.to_dict()))
    loaded = FEATURE_CLASSES[kind].from_dict(saved)
    assert json.loads(json.dumps(loaded.to_dict())) == saved
    for key, value in SAMPLES[kind].items():
        assert json.loads(json.dumps(getattr(loaded, key))) == value, key


def test_older_files_get_the_values_they_were_made_with():
    link = FEATURE_CLASSES["branch"].from_dict(
        {"feature_id": "f_1", "name": "Box Branch", "source_feature_id": "f_0", "source_body_id": "body_0"})
    assert link.name == "Box Linked copy" and link.follow is None
    first, second = (FEATURE_CLASSES["shell"].from_dict({"feature_id": i, "name": i, "target_body_id": "b"}) for i in "ab")
    assert first.open_faces == [] and first.open_faces is not second.open_faces
