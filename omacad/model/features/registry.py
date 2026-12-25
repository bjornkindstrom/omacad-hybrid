"""
Omacad - Feature Registry
The class of each saved step type. A new kind of step is loaded from project files once it is listed here.
"""

from omacad.model.features.boolean import CombineFeature, DeleteBodyFeature, SplitBodyFeature, SplitPinsFeature
from omacad.model.features.branch import BranchFeature
from omacad.model.features.cut_thread import CutThreadFeature
from omacad.model.features.emboss import EmbossFeature
from omacad.model.features.extrude import ExtrudeFeature
from omacad.model.features.fillet import FilletFeature
from omacad.model.features.hole import HoleFeature
from omacad.model.features.honeycomb import HoneycombFeature
from omacad.model.features.japandi import JapandiFeature
from omacad.model.features.joint import JointFeature
from omacad.model.features.knurl import KnurlFeature
from omacad.model.features.lid import LidFeature
from omacad.model.features.linked_sketch import LinkedSketchFeature
from omacad.model.features.lip_joint import LipJointFeature
from omacad.model.features.lithophane import LithophaneFeature
from omacad.model.features.offset_face import OffsetFaceFeature
from omacad.model.features.pattern import PatternFeature
from omacad.model.features.primitives import (
    BoxFeature, ConeFeature, CylinderFeature, PrismFeature, SketchFeature, SphereFeature
)
from omacad.model.features.revolve import RevolveFeature
from omacad.model.features.shell import ShellFeature
from omacad.model.features.star_bracket import StarBracketFeature
from omacad.model.features.sweep import LoftFeature, PipeFeature, SweepFeature
from omacad.model.features.thread import ThreadFeature
from omacad.model.features.transform import ImportMeshFeature, MoveFeature, ScaleFeature
from omacad.model.features.wavy_slices import WavySlicesFeature

FEATURE_CLASSES = {
    "branch": BranchFeature,
    "box": BoxFeature,
    "cylinder": CylinderFeature,
    "prism": PrismFeature,
    "cone": ConeFeature,
    "sphere": SphereFeature,
    "lithophane": LithophaneFeature,
    "star_bracket": StarBracketFeature,
    "sweep": SweepFeature,
    "pipe": PipeFeature,
    "loft": LoftFeature,
    "sketch": SketchFeature,
    "linked_sketch": LinkedSketchFeature,
    "extrude": ExtrudeFeature,
    "emboss": EmbossFeature,
    "revolve": RevolveFeature,
    "delete_body": DeleteBodyFeature,
    "hole": HoleFeature,
    "fillet": FilletFeature,
    "pattern": PatternFeature,
    "combine": CombineFeature,
    "split_body": SplitBodyFeature,
    "split_pins": SplitPinsFeature,
    "lip_joint": LipJointFeature,
    "lid": LidFeature,
    "shell": ShellFeature,
    "knurl": KnurlFeature,
    "japandi": JapandiFeature,
    "wavy_slices": WavySlicesFeature,
    "offset_face": OffsetFaceFeature,
    "honeycomb": HoneycombFeature,
    "move": MoveFeature,
    "scale": ScaleFeature,
    "import_mesh": ImportMeshFeature,
    "joint": JointFeature,
    "thread": ThreadFeature,
    "cut_thread": CutThreadFeature,
}
