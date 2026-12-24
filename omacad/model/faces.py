"""Compatibility exports for CAD mesh surface and edge analysis."""

from omacad.model.faces_types import PlanarFace, PlanarEdge, CircularEdge, LoopEdge
from omacad.model.faces_edges import tangent_chain, compute_planar_edges
from omacad.model.faces_refs import match_edge, edge_from_ref, fuzzy_edge_from_ref
from omacad.model.faces_hit_tests import (
    ray_hit_face, ray_hit_faces, in_plane_edges, ray_mesh_hit, smooth_patch_vertices, detect_cylinder_surface,
)
from omacad.model.faces_surfaces import compute_planar_faces, clear_topology_cache, compute_planar_faces_and_edges

__all__ = [
    "PlanarFace", "PlanarEdge", "CircularEdge", "LoopEdge",
    "compute_planar_faces", "compute_planar_faces_and_edges", "clear_topology_cache",
    "compute_planar_edges", "match_edge", "edge_from_ref", "fuzzy_edge_from_ref",
    "ray_hit_face", "ray_hit_faces", "in_plane_edges", "tangent_chain",
    "ray_mesh_hit", "smooth_patch_vertices", "detect_cylinder_surface",
]
