"""
Omacad - Parametric Features Package
Exports all history features, Body and base classes.
"""

from omacad.model.features.base import (
    Body,
    Feature,
    ProfileRefs,
    profile_cross_section,
    profile_signature,
    find_profile,
    region_cross_section,
    combine_with_bodies,
    _bbox_overlap,
    _profile_matches,
    _planes_coincide,
    profile_polygon_in,
)
from omacad.model.features.primitives import (
    BoxFeature,
    CylinderFeature,
    PrismFeature,
    ConeFeature,
    SphereFeature,
    SketchFeature,
)
from omacad.model.features.extrude import ExtrudeFeature
from omacad.model.features.emboss import EmbossFeature
from omacad.model.features.revolve import RevolveFeature
from omacad.model.features.fillet import FilletFeature
from omacad.model.features.hole import HoleFeature, hole_tool
from omacad.model.features.boolean import (
    DeleteBodyFeature,
    CombineFeature,
    SplitBodyFeature,
    SplitPinsFeature,
)
from omacad.model.features.lip_joint import LipJointFeature
from omacad.model.features.shell import ShellFeature
from omacad.model.features.wavy_slices import WavySlicesFeature
from omacad.model.features.knurl import KnurlFeature
from omacad.model.features.japandi import JapandiFeature
from omacad.model.features.pattern import PatternFeature, _best_pattern
from omacad.model.features.transform import (
    MoveFeature,
    ScaleFeature,
    ImportMeshFeature,
)
from omacad.model.features.thread import ThreadFeature
from omacad.model.features.cut_thread import CutThreadFeature
from omacad.model.features.offset_face import OffsetFaceFeature
from omacad.model.features.honeycomb import HoneycombFeature
from omacad.model.features.sweep import SweepFeature, LoftFeature, PipeFeature
from omacad.model.features.star_bracket import StarBracketFeature
from omacad.model.features.lithophane import LithophaneFeature
from omacad.model.features.joint import JointFeature, infer_joint_from_edge

__all__ = [
    "JointFeature",
    "infer_joint_from_edge",
    "OffsetFaceFeature",
    "HoneycombFeature",
    "Body",
    "Feature",
    "ProfileRefs",
    "profile_cross_section",
    "profile_signature",
    "find_profile",
    "region_cross_section",
    "combine_with_bodies",
    "_bbox_overlap",
    "_profile_matches",
    "_planes_coincide",
    "profile_polygon_in",
    "BoxFeature",
    "StarBracketFeature",
    "LithophaneFeature",
    "CylinderFeature",
    "PrismFeature",
    "ConeFeature",
    "SweepFeature",
    "LoftFeature",
    "PipeFeature",
    "SphereFeature",
    "SketchFeature",
    "ExtrudeFeature",
    "EmbossFeature",
    "RevolveFeature",
    "FilletFeature",
    "HoleFeature",
    "hole_tool",
    "DeleteBodyFeature",
    "CombineFeature",
    "SplitBodyFeature",
    "SplitPinsFeature",
    "LipJointFeature",
    "ShellFeature",
    "WavySlicesFeature",
    "KnurlFeature",
    "JapandiFeature",
    "PatternFeature",
    "MoveFeature",
    "ScaleFeature",
    "ImportMeshFeature",
    "ThreadFeature",
    "CutThreadFeature",
]
