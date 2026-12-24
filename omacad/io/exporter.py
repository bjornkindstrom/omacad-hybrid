"""
Omacad - Import, Export & Project Persistence
Exports 3D solids to STL / OBJ formats and saves/loads .omacad project files.
"""

import json
import os
import zipfile
import xml.etree.ElementTree as ET
from typing import Dict, Optional, List, Tuple
import numpy as np
import trimesh
from omacad.model.document import Document, Parameter, default_origin_vis
from omacad.model.features.lip_joint import LipJointFeature
from omacad.model.timeline import (Body, SketchFeature, BoxFeature, CylinderFeature, PrismFeature, SphereFeature,
                                    ExtrudeFeature, EmbossFeature, RevolveFeature, CombineFeature, FilletFeature,
                                    PatternFeature, SplitBodyFeature, ShellFeature, MoveFeature, ImportMeshFeature, HoleFeature, DeleteBodyFeature, ThreadFeature, CutThreadFeature, OffsetFaceFeature, HoneycombFeature,
                                    ConeFeature, SweepFeature, LoftFeature, PipeFeature, WavySlicesFeature, KnurlFeature, JapandiFeature, JointFeature)
from omacad import applog
from omacad.model.sketch import Sketch
from omacad.model.timeline import ProfileRefs
from omacad.model import quality
from omacad.io.step_mesh import DECIMALS, clean_for_step, step_str
from omacad.model.svg_importer import parse_svg_to_sketch_entities


class Exporter:
    """Handles STL / OBJ export and document persistence."""

    @staticmethod
    def exact_document(doc: Document) -> Document:
        """`doc` itself, or, while "Fast view, exact export" builds the view coarser, a copy of it rebuilt from its
        history at the full curve smoothness (same rollback position, same visible bodies). For exports."""
        if not quality.fast_view_active():
            return doc
        data = Exporter.document_to_dict(doc)   # records the view's smoothness, so profile numbers resolve right
        with quality.exact():
            copy = Document(doc.name)
            Exporter.apply_dict(copy, data)
        for bid, body in copy.bodies.items():
            live = doc.bodies.get(bid)
            if live is not None:
                body.visible = live.visible
        return copy

    @staticmethod
    def exact_body(doc: Document, body_id: str) -> Optional[Body]:
        """The body `body_id` as an export should write it (see exact_document)."""
        return Exporter.exact_document(doc).bodies.get(body_id) or doc.bodies.get(body_id)

    @staticmethod
    def export_body_to_stl(body: Body, filepath: str) -> bool:
        """Exports a single solid body to an STL file."""
        if not body.render_mesh or len(body.render_mesh.vertices) == 0:
            return False

        mesh = body.manifold.to_mesh()
        tm = trimesh.Trimesh(
            vertices=mesh.vert_properties[:, :3],
            faces=mesh.tri_verts,
            process=False
        )
        tm.export(filepath, file_type="stl")
        return True

    @staticmethod
    def export_body_to_obj(body: Body, filepath: str) -> bool:
        """Exports a single solid body to an OBJ file."""
        if not body.render_mesh or len(body.render_mesh.vertices) == 0:
            return False

        mesh = body.manifold.to_mesh()
        tm = trimesh.Trimesh(
            vertices=mesh.vert_properties[:, :3],
            faces=mesh.tri_verts,
            process=False
        )
        tm.export(filepath, file_type="obj")
        return True

    @staticmethod
    def export_all_to_stl(doc: Document, filepath: str) -> bool:
        """Combines all visible bodies and exports to STL."""
        doc = Exporter.exact_document(doc)
        meshes = []
        for b in doc.bodies.values():
            if b.visible and b.render_mesh and len(b.render_mesh.vertices) > 0:
                m = b.manifold.to_mesh()
                tm = trimesh.Trimesh(
                    vertices=m.vert_properties[:, :3],
                    faces=m.tri_verts,
                    process=False
                )
                meshes.append(tm)

        if not meshes:
            return False

        combined = trimesh.util.concatenate(meshes)
        combined.export(filepath, file_type="stl")
        return True

    @staticmethod
    def print_part_family_ids(doc: Document, seed_ids) -> List[str]:
        """Expands `seed_ids` to include each body's `print_parts` root and all sibling parts attached to those roots,
        preserving `doc.bodies` order. Exporting a panel or its inlay therefore always keeps them attached together."""
        parts_of = getattr(doc, "print_parts", {}) or {}
        if not parts_of:
            return [bid for bid in doc.bodies if bid in set(seed_ids)]

        def root(bid: str) -> str:
            seen = set()
            while bid in parts_of and parts_of[bid] in doc.bodies and bid not in seen:
                seen.add(bid)
                bid = parts_of[bid]
            return bid

        wanted_roots = {root(bid) for bid in seed_ids if bid in doc.bodies}
        return [bid for bid in doc.bodies if root(bid) in wanted_roots]

    @staticmethod
    def print_objects(doc: Document, bodies) -> List[Tuple[str, list]]:
        """Groups bodies into print objects: a body listed in doc.print_parts joins its main body's object (when that
        is exported too), so e.g. a black film and its yellow inlay load as one object with two parts in a slicer."""
        by_id = {b.body_id: b for b in bodies}
        parts_of = getattr(doc, "print_parts", {}) or {}

        def root(bid):
            seen = set()
            while bid in parts_of and parts_of[bid] in by_id and bid not in seen:
                seen.add(bid)
                bid = parts_of[bid]
            return bid

        groups: Dict[str, list] = {}
        for b in bodies:
            groups.setdefault(root(b.body_id), []).append(b)
        return [(by_id[rid].name, sorted(members, key=lambda b: b.body_id != rid)) for rid, members in groups.items()]

    @staticmethod
    def export_bodies_to_3mf(doc: Document, body_ids, filepath: str, include_parts: bool = True) -> bool:
        """Exports the requested bodies (and, when `include_parts` is True, their `doc.print_parts` parents/children so
        attached parts stay fused in one multi-part 3MF object) to a 3MF package."""
        doc = Exporter.exact_document(doc)
        ids = Exporter.print_part_family_ids(doc, body_ids) if include_parts else [b for b in doc.bodies if b in set(body_ids)]
        chosen = [
            doc.bodies[bid] for bid in ids
            if bid in doc.bodies and doc.bodies[bid].render_mesh and len(doc.bodies[bid].render_mesh.vertices) > 0
        ]
        return Exporter._write_bodies_to_3mf(doc, chosen, filepath)

    @staticmethod
    def export_all_to_3mf(doc: Document, filepath: str) -> bool:
        """Exports all visible bodies as named objects in a 3MF package. A body with parts (doc.print_parts) becomes
        one object whose components are the body and its parts (Bambu Studio/PrusaSlicer: one object, several parts,
        each part on its own filament). Filament slots follow body colour: the same colour gets the same slot in every
        object, in order of first use (main body first); a part without a colour gets a slot of its own."""
        doc = Exporter.exact_document(doc)
        visible_bodies = [
            b for b in doc.bodies.values()
            if b.visible and b.render_mesh and len(b.render_mesh.vertices) > 0
        ]
        return Exporter._write_bodies_to_3mf(doc, visible_bodies, filepath)

    @staticmethod
    def _write_bodies_to_3mf(doc: Document, bodies: List[Body], filepath: str) -> bool:
        from xml.sax.saxutils import escape

        if not bodies:
            return False

        def attr(text):
            return escape(text, {'"': "&quot;"})

        parts = [
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<model unit="millimeter" xml:lang="en-US" '
            'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n'
            '  <resources>\n'
        ]
        build_items = []
        settings = []   # Bambu Studio's per-object settings: part names and filament slot per part
        slots: Dict[object, int] = {}   # colour -> filament slot, the same over all objects (main colour first)
        body_colors = getattr(doc, "body_colors", {}) or {}

        def slot(b):
            rgba = body_colors.get(b.body_id)
            key = tuple(round(float(c), 3) for c in rgba[:3]) if rgba else ("default", b.body_id)
            return slots.setdefault(key, len(slots) + 1)

        grouped = Exporter.print_objects(doc, bodies)
        has_multi_part = any(len(members) > 1 for _name, members in grouped)
        if has_multi_part:
            for _name, members in grouped:
                if len(members) > 1:
                    for b in members:
                        slot(b)
            for _name, members in grouped:
                if len(members) == 1 and members[0].body_id in body_colors:
                    slot(members[0])

        next_id = 1
        for idx, (name, members) in enumerate(grouped, start=1):
            mesh_ids = []
            for b in members:
                m = b.manifold.to_mesh()
                verts = m.vert_properties[:, :3]
                tris = m.tri_verts
                oid, next_id = next_id, next_id + 1
                mesh_ids.append(oid)
                parts.append(f'    <object id="{oid}" name="{attr(b.name or f"Body {idx}")}" type="model">\n'
                             '      <mesh>\n        <vertices>\n')
                parts.extend(f'          <vertex x="{v[0]:.6f}" y="{v[1]:.6f}" z="{v[2]:.6f}"/>\n' for v in verts)
                parts.append('        </vertices>\n        <triangles>\n')
                parts.extend(f'          <triangle v1="{int(t[0])}" v2="{int(t[1])}" v3="{int(t[2])}"/>\n' for t in tris)
                parts.append('        </triangles>\n      </mesh>\n    </object>\n')
            if len(mesh_ids) == 1:
                build_items.append(f'    <item objectid="{mesh_ids[0]}"/>\n')
                if has_multi_part and members[0].body_id in body_colors:
                    settings.append(f'  <object id="{mesh_ids[0]}">\n'
                                    f'    <metadata key="name" value="{attr(name or f"Body {idx}")}"/>\n'
                                    f'    <metadata key="extruder" value="{slot(members[0])}"/>\n  </object>\n')
                continue
            oid, next_id = next_id, next_id + 1
            settings.append(f'  <object id="{oid}">\n    <metadata key="name" value="{attr(name or f"Body {idx}")}"/>\n'
                            f'    <metadata key="extruder" value="{slot(members[0])}"/>\n')
            for mid, b in zip(mesh_ids, members):
                settings.append(f'    <part id="{mid}" subtype="normal_part">\n'
                                f'      <metadata key="name" value="{attr(b.name or f"Body {idx}")}"/>\n'
                                f'      <metadata key="extruder" value="{slot(b)}"/>\n    </part>\n')
            settings.append('  </object>\n')
            parts.append(f'    <object id="{oid}" name="{attr(name or f"Body {idx}")}" type="model">\n      <components>\n')
            parts.extend(f'        <component objectid="{mid}"/>\n' for mid in mesh_ids)
            parts.append('      </components>\n    </object>\n')
            build_items.append(f'    <item objectid="{oid}"/>\n')

        parts.append('  </resources>\n  <build>\n')
        parts.extend(build_items)
        parts.append('  </build>\n</model>\n')

        content_types = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
            '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
            '  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
            '</Types>\n'
        )
        rels = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
            '  <Relationship Target="/3D/3dmodel.model" Id="rel0" '
            'Type="http://schemas.microsoft.com/3dmanufacturing/2015/06/3dmodel"/>\n'
            '</Relationships>\n'
        )

        with zipfile.ZipFile(filepath, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", content_types)
            zf.writestr("_rels/.rels", rels)
            zf.writestr("3D/3dmodel.model", "".join(parts))
            if settings:
                zf.writestr("Metadata/model_settings.config",
                            '<?xml version="1.0" encoding="UTF-8"?>\n<config>\n' + "".join(settings) + '</config>\n')
        return True

    @staticmethod
    def _mesh_to_step(body_tuples: List[Tuple[str, np.ndarray, np.ndarray]], filepath: str, title: str = "Omacad Model") -> bool:
        """
        Exports triangle meshes as standard ISO 10303-21 AP214 STEP Faceted B-Rep solids.
        body_tuples: list of (body_name, vertices_ndarray, triangles_ndarray)
        """
        lines = []
        lines.append("ISO-10303-21;")
        lines.append("HEADER;")
        lines.append("FILE_DESCRIPTION(('Omacad STEP AP214 Export'),'2;1');")
        lines.append(f"FILE_NAME('{step_str(os.path.basename(filepath))}','2026-10-11T00:00:00',('Omacad User'),('Omacad CAD'),'Omacad','Omacad','');")
        lines.append("FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));")
        lines.append("ENDSEC;")
        lines.append("DATA;")

        idx = 1
        def nid():
            nonlocal idx
            v = idx
            idx += 1
            return v

        id_app_ctx = nid()
        lines.append(f"#{id_app_ctx}=APPLICATION_CONTEXT('core data for automotive mechanical design processes');")
        id_prod_ctx = nid()
        lines.append(f"#{id_prod_ctx}=APPLICATION_PROTOCOL_DEFINITION('draft international standard','automotive_design',1999,#{id_app_ctx});")
        id_mec_ctx = nid()
        lines.append(f"#{id_mec_ctx}=PRODUCT_CONTEXT('',#{id_app_ctx},'mechanical');")

        id_len_unit = nid()
        lines.append(f"#{id_len_unit}=(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.));")
        id_plane_angle = nid()
        lines.append(f"#{id_plane_angle}=(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.));")
        id_solid_angle = nid()
        lines.append(f"#{id_solid_angle}=(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT());")
        id_uncertainty = nid()
        lines.append(f"#{id_uncertainty}=UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-07),#{id_len_unit},'distance_accuracy_value','confusion accuracy');")
        id_geom_ctx = nid()
        lines.append(f"#{id_geom_ctx}=(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#{id_uncertainty}))GLOBAL_UNIT_ASSIGNED_CONTEXT((#{id_len_unit},#{id_plane_angle},#{id_solid_angle}))REPRESENTATION_CONTEXT('3D','Omacad Context'));")

        id_orig_pt = nid()
        lines.append(f"#{id_orig_pt}=CARTESIAN_POINT('Origin',(0.,0.,0.));")
        id_axis_z = nid()
        lines.append(f"#{id_axis_z}=DIRECTION('Z',(0.,0.,1.));")
        id_axis_x = nid()
        lines.append(f"#{id_axis_x}=DIRECTION('X',(1.,0.,0.));")
        id_world_axis = nid()
        lines.append(f"#{id_world_axis}=AXIS2_PLACEMENT_3D('World',#{id_orig_pt},#{id_axis_z},#{id_axis_x});")

        solid_brep_ids = []

        for b_name, verts, tris in body_tuples:
            verts, tris = clean_for_step(verts, tris)
            if len(verts) == 0 or len(tris) == 0:
                continue
            pt_ids = []
            for v in verts:
                pid = nid()
                lines.append(f"#{pid}=CARTESIAN_POINT('',({float(v[0]):.{DECIMALS}f},{float(v[1]):.{DECIMALS}f},{float(v[2]):.{DECIMALS}f}));")
                pt_ids.append(pid)

            face_ids = []
            for tri in tris:
                p1, p2, p3 = pt_ids[tri[0]], pt_ids[tri[1]], pt_ids[tri[2]]
                v1, v2, v3 = verts[tri[0]], verts[tri[1]], verts[tri[2]]
                e1 = v2 - v1
                e2 = v3 - v1
                norm = np.cross(e1, e2)
                nlen = np.linalg.norm(norm)
                if nlen > 1e-8:
                    norm = norm / nlen
                else:
                    norm = np.array([0.0, 0.0, 1.0])

                loop_id = nid()
                lines.append(f"#{loop_id}=POLY_LOOP('',(#{p1},#{p2},#{p3}));")
                bound_id = nid()
                lines.append(f"#{bound_id}=FACE_OUTER_BOUND('',#{loop_id},.T.);")

                dir_norm = nid()
                lines.append(f"#{dir_norm}=DIRECTION('',({float(norm[0]):.6f},{float(norm[1]):.6f},{float(norm[2]):.6f}));")
                ref_dir = np.array([1.0, 0.0, 0.0]) if abs(norm[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
                ref_dir = ref_dir - np.dot(ref_dir, norm) * norm
                rlen = np.linalg.norm(ref_dir)
                if rlen > 1e-8:
                    ref_dir = ref_dir / rlen
                dir_ref = nid()
                lines.append(f"#{dir_ref}=DIRECTION('',({float(ref_dir[0]):.6f},{float(ref_dir[1]):.6f},{float(ref_dir[2]):.6f}));")

                plane_placement = nid()
                lines.append(f"#{plane_placement}=AXIS2_PLACEMENT_3D('',#{p1},#{dir_norm},#{dir_ref});")
                plane_id = nid()
                lines.append(f"#{plane_id}=PLANE('',#{plane_placement});")

                face_id = nid()
                lines.append(f"#{face_id}=ADVANCED_FACE('',(#{bound_id}),#{plane_id},.T.);")
                face_ids.append(face_id)

            shell_id = nid()
            faces_str = ",".join(f"#{f}" for f in face_ids)
            lines.append(f"#{shell_id}=CLOSED_SHELL('',({faces_str}));")
            brep_id = nid()
            lines.append(f"#{brep_id}=MANIFOLD_SOLID_BREP('{step_str(b_name)}',#{shell_id});")
            solid_brep_ids.append(brep_id)

        if not solid_brep_ids:
            return False

        title = step_str(title)
        solids_str = ",".join(f"#{b}" for b in solid_brep_ids)
        shape_rep_id = nid()
        lines.append(f"#{shape_rep_id}=ADVANCED_BREP_SHAPE_REPRESENTATION('{title}',({solids_str},#{id_world_axis}),#{id_geom_ctx});")

        prod_id = nid()
        lines.append(f"#{prod_id}=PRODUCT('{title}','{title}','{title}',(#{id_mec_ctx}));")
        prod_def_formation = nid()
        lines.append(f"#{prod_def_formation}=PRODUCT_DEFINITION_FORMATION('','{title}',#{prod_id});")
        prod_def = nid()
        lines.append(f"#{prod_def}=PRODUCT_DEFINITION('design','{title}',#{prod_def_formation},#{id_mec_ctx});")
        prod_shape = nid()
        lines.append(f"#{prod_shape}=PRODUCT_DEFINITION_SHAPE('','{title}',#{prod_def});")
        lines.append(f"#{nid()}=SHAPE_DEFINITION_REPRESENTATION(#{prod_shape},#{shape_rep_id});")

        lines.append("ENDSEC;")
        lines.append("END-ISO-10303-21;\n")

        with open(filepath, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        return True

    @staticmethod
    def export_body_to_step(body: Body, filepath: str) -> bool:
        """Exports a single solid body to an ISO 10303-21 STEP (.step / .stp) file."""
        if not body.render_mesh or len(body.render_mesh.vertices) == 0:
            return False
        mesh = body.manifold.to_mesh()
        verts = np.asarray(mesh.vert_properties[:, :3], dtype=float)
        tris = np.asarray(mesh.tri_verts, dtype=int)
        if Exporter._exact_step([body], [(verts, tris)], filepath, body.name):
            return True
        return Exporter._mesh_to_step([(body.name, verts, tris)], filepath, title=body.name)

    @staticmethod
    def _exact_step(bodies, meshes, filepath: str, title: str) -> bool:
        """B-rep bodies among `bodies` (experimental setting): write a STEP with their exact shapes (mesh bodies
        alongside as polyhedral solids). False = nothing exact to write, or OpenCascade failed: use the mesh writer."""
        if not any(getattr(b, "brep", None) is not None for b in bodies):
            return False
        try:
            from omacad.io import step_brep
            exact = step_brep.write([(b.name, b.color, b.brep, v, t) for b, (v, t) in zip(bodies, meshes)],
                                    filepath, title=title)
            applog.log("INFO", f"STEP: {exact} exact B-rep and {len(bodies) - exact} mesh bodies -> {filepath}")
            return True
        except Exception as exc:
            applog.log("WARNING", f"exact STEP export failed ({exc!r}); writing the mesh STEP instead")
            return False

    @staticmethod
    def export_all_to_step(doc: Document, filepath: str) -> bool:
        """Combines all visible solid bodies and exports to an ISO 10303-21 STEP file."""
        doc = Exporter.exact_document(doc)
        tuples, shown = [], []
        for b in doc.bodies.values():
            if b.visible and b.render_mesh and len(b.render_mesh.vertices) > 0:
                mesh = b.manifold.to_mesh()
                verts = np.asarray(mesh.vert_properties[:, :3], dtype=float)
                tris = np.asarray(mesh.tri_verts, dtype=int)
                tuples.append((b.name, verts, tris))
                shown.append(b)

        if not tuples:
            return False
        if Exporter._exact_step(shown, [(v, t) for _, v, t in tuples], filepath, doc.name):
            return True
        return Exporter._mesh_to_step(tuples, filepath, title=doc.name)

    @staticmethod
    def import_3mf(filepath: str, doc: Document) -> List[Body]:
        """
        Parses a 3D Manufacturing Format (.3mf) package and imports its solid meshes
        into the active Document with parametric timeline history.
        """
        if not zipfile.is_zipfile(filepath):
            raise ValueError(f"File {filepath} is not a valid 3MF ZIP container.")

        with zipfile.ZipFile(filepath, "r") as zf:
            model_names = [n for n in zf.namelist() if n.lower().endswith(".model")]
            if not model_names:
                raise ValueError("No 3D model XML found in 3MF archive.")

            imported_bodies = []
            for mname in model_names:
                tree = ET.fromstring(zf.read(mname))
                ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}

                # Scale per model unit (default mm)
                unit = tree.attrib.get("unit", "millimeter").lower()
                scales = {
                    "millimeter": 1.0, "micron": 0.001, "centimeter": 10.0,
                    "meter": 1000.0, "inch": 25.4, "foot": 304.8
                }
                scale = scales.get(unit, 1.0)

                # Parse objects in resources
                objects_map = {}
                objs = tree.findall(".//m:object", ns) or tree.findall(".//object")
                for obj in objs:
                    oid = obj.attrib.get("id")
                    oname = obj.attrib.get("name") or f"3MF_Object_{oid}"
                    v_nodes = obj.findall(".//m:vertex", ns) or obj.findall(".//vertex")
                    t_nodes = obj.findall(".//m:triangle", ns) or obj.findall(".//triangle")
                    if not v_nodes or not t_nodes:
                        continue

                    verts = np.array([
                        [float(v.attrib.get("x", 0.0)) * scale,
                         float(v.attrib.get("y", 0.0)) * scale,
                         float(v.attrib.get("z", 0.0)) * scale]
                        for v in v_nodes
                    ], dtype=float)

                    tris = np.array([
                        [int(t.attrib.get("v1")), int(t.attrib.get("v2")), int(t.attrib.get("v3"))]
                        for t in t_nodes
                    ], dtype=int)

                    objects_map[oid] = (oname, verts, tris)

                # Components: an object made of other objects (e.g. a two-colour print object), with transforms
                components = {}
                for obj in objs:
                    comps = obj.findall("./m:components/m:component", ns) or obj.findall("./components/component")
                    if comps:
                        components[obj.attrib.get("id")] = [(c.attrib.get("objectid"), c.attrib.get("transform"))
                                                           for c in comps]

                def matrix(t_str, oname):
                    """3MF transform (row vectors: p' = p * M) as a 4x4 matrix; identity when missing/unreadable."""
                    m = np.eye(4)
                    if t_str:
                        try:
                            t_vals = [float(v) for v in t_str.strip().split()]
                            if len(t_vals) == 12:
                                m[:3, :3] = np.array(t_vals[:9]).reshape(3, 3)
                                m[3, :3] = np.array(t_vals[9:]) * scale
                        except ValueError as e:
                            applog.log("ERROR", f"3MF {oname}: unreadable transform {t_str!r} ({e}); imported untransformed")
                    return m

                def meshes(oid, m, depth=0):
                    """(name, verts, tris) of every mesh under object `oid`, placed with the combined transform."""
                    if oid in objects_map:
                        oname, verts, tris = objects_map[oid]
                        return [(oname, verts @ m[:3, :3] + m[3, :3], tris)]
                    out = []
                    for cid, t_str in components.get(oid, []) if depth < 16 else []:
                        out += meshes(cid, matrix(t_str, cid) @ m, depth + 1)
                    return out

                build_items = tree.findall(".//m:build/m:item", ns) or tree.findall(".//build/item")
                if build_items:
                    placed = []
                    for item in build_items:
                        oid = item.attrib.get("objectid")
                        placed += meshes(oid, matrix(item.attrib.get("transform"), oid))
                else:
                    # No build items: import all mesh objects directly
                    placed = list(objects_map.values())
                for oname, verts, tris in placed:
                    feat = doc.import_mesh(oname, verts.tolist(), tris.tolist(), source_file=filepath)
                    body = doc.bodies.get(feat.created_body_id)
                    if body:
                        imported_bodies.append(body)

            return imported_bodies

    @staticmethod
    def import_glb(filepath: str, doc: Document, unit: str = "mm") -> List[Body]:
        """Imports a GLB or glTF file as one or more mesh bodies with timeline history.

        `unit` may be ``"mm"`` (1:1) or ``"meter"`` (scales coordinates by 1000).
        """
        scales = {"mm": 1.0, "meter": 1000.0}
        if unit not in scales:
            raise ValueError(f"Unsupported GLB/glTF unit {unit!r}; expected 'mm' or 'meter'.")
        scale = scales[unit]
        from pathlib import Path
        import trimesh

        loaded = trimesh.load(filepath)
        meshes = []
        if isinstance(loaded, trimesh.Scene):
            for node_name in loaded.graph.nodes_geometry:
                transform, geom_name = loaded.graph[node_name]
                geom = loaded.geometry.get(geom_name)
                if not isinstance(geom, trimesh.Trimesh) or len(geom.vertices) == 0 or len(geom.faces) == 0:
                    continue
                verts = trimesh.transform_points(geom.vertices, transform) * scale
                tris = np.asarray(geom.faces, dtype=int)
                label = str(node_name or geom_name or Path(filepath).stem)
                if len(loaded.graph.nodes_geometry) == 1 and label.startswith("geometry_"):
                    label = Path(filepath).stem
                meshes.append((label, verts, tris))
        elif isinstance(loaded, trimesh.Trimesh):
            if len(loaded.vertices) > 0 and len(loaded.faces) > 0:
                verts = np.asarray(loaded.vertices, dtype=float) * scale
                tris = np.asarray(loaded.faces, dtype=int)
                meshes.append((Path(filepath).stem, verts, tris))

        imported_bodies = []
        for label, verts, tris in meshes:
            feat = doc.import_mesh(label, verts.tolist(), tris.tolist(), source_file=filepath)
            body = doc.bodies.get(feat.created_body_id)
            if body:
                imported_bodies.append(body)
        return imported_bodies

    @staticmethod
    def import_mesh_file(filepath: str, doc: Document, unit: str = "mm") -> List[Body]:
        """Imports a 3MF, GLB, or glTF mesh file into `doc`."""
        from pathlib import Path
        ext = Path(filepath).suffix.lower()
        if ext == ".3mf":
            return Exporter.import_3mf(filepath, doc)
        if ext in (".glb", ".gltf"):
            return Exporter.import_glb(filepath, doc, unit=unit)
        raise ValueError(f"Unsupported mesh format: {ext or filepath}")

    @staticmethod
    def import_svg_to_sketch(filepath: str, doc: Document, plane_name: str = "XY",
                             scale: float = 1.0, is_construction: bool = False) -> Optional[Sketch]:
        """
        Parses an SVG file and imports its paths/shapes into a new or active Sketch in `doc`.
        """
        if not os.path.isfile(filepath):
            raise ValueError(f"File {filepath} not found.")

        entities = parse_svg_to_sketch_entities(filepath, origin=(0.0, 0.0), scale=scale, is_construction=is_construction)
        if not entities:
            return None

        sketch = doc.active_sketch
        if sketch is None:
            sketch = doc.start_sketch(plane_name)

        before = sketch.to_dict()
        for ent in entities:
            sketch.entities.append(ent)
        sketch.solve_profiles()

        if hasattr(doc, "record_sketch_change"):
            doc.record_sketch_change(sketch, before)
        doc.notify_changed()
        return sketch

    @staticmethod
    def document_to_dict(doc: Document) -> dict:
        """The whole document as plain data (what a project file holds, plus the replay marker and the sketch being
        edited). Bodies are not part of it: they are rebuilt from the timeline."""
        return {
            "format_version": 2,
            "object_history": doc.object_history.to_dict(),
            "name": doc.name,
            "units": doc.units,
            "parameters": [{"name": q.name, "expr": q.expr, "comment": q.comment} for q in doc.parameters],
            "timeline": [dict(f.to_dict(), exprs=dict(f.exprs), target_body_ids=getattr(f, "target_body_ids", None)) for f in doc.timeline.features],
            "marker_index": doc.timeline.marker_index,
            "sketches": [s.to_dict() for s in doc.sketches.values()],
            "active_sketch": doc.active_sketch.sketch_id if doc.active_sketch is not None else None,
            "construction_planes": doc.construction_planes,
            "sections": doc.sections,
            "origin_vis": doc.origin_vis,
            "body_colors": getattr(doc, "body_colors", {}),
            "construction_bodies": sorted(getattr(doc, "construction_bodies", ())),
            "canvases": getattr(doc, "canvases", {}),
            "favorites": getattr(doc, "favorites", []),
            "object_groups": [
                {
                    **g,
                    "objects": list(g.get("objects", [])),
                    **({"params": dict(g["params"])} if isinstance(g.get("params"), dict) else {}),
                }
                for g in getattr(doc, "object_groups", [])
            ],
            "lids": sorted(getattr(doc, "lids", ())),
            **({"print_parts": dict(doc.print_parts)} if getattr(doc, "print_parts", None) else {}),
            "curve_segments": quality.circle_segments(),   # how finely circles were cut when profiles were numbered
        }

    @staticmethod
    def save_project(doc: Document, filepath: str) -> bool:
        """Saves parametric timeline and sketches to an Omacad (.omacad) JSON file."""
        data = Exporter.document_to_dict(doc)
        data.pop("marker_index", None)      # replay position and sketch mode are session state, not file content
        data.pop("active_sketch", None)
        data["object_history"]["markers"] = {}
        # write to a temp file first so an interrupted save never leaves a half-written project
        tmp = f"{filepath}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, filepath)
        return True

    @staticmethod
    def _seed_profile_refs(doc: Document, baseline: int) -> None:
        """Steps from older files point at profiles by number only. The numbers belong to the curve smoothness
        the file was made with, so remember what those profiles look like at that smoothness; they are then found
        again whatever smoothness is set now."""
        needs = [f for f in doc.timeline.features if isinstance(f, ProfileRefs) and f.profile_sigs is None]
        if not needs:
            return
        current = quality.circle_segments()
        if baseline != current:
            quality.set_circle_segments(baseline)
            for sk in doc.sketches.values():
                sk.solve_profiles()
        try:
            for f in needs:
                sketch = doc.sketches.get(f.sketch_id)
                if sketch is not None:
                    f.resolve_profile_refs(sketch)
        finally:
            if baseline != current:
                quality.set_circle_segments(current)
                for sk in doc.sketches.values():
                    sk.solve_profiles()

    @staticmethod
    def load_project(filepath: str) -> Document:
        """Loads an Omacad project from disk."""
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        doc = Document(data.get("name", "Omacad - Project"))
        Exporter.apply_dict(doc, data)
        return doc

    @staticmethod
    def apply_dict(doc: Document, data: dict, keep_steps: int = 0) -> None:
        """Replaces the content of `doc` with `data` (a project file or a snapshot), keeping the Document object and its
        listeners, then rebuilds the bodies. The first `keep_steps` steps are known to be the same in `doc` (undo):
        they stay the same objects, with their checkpoints. All others are new objects and are built again."""
        if data.get("format_version", 1) > 2:
            raise ValueError("This project requires a newer version of Omacad")
        positions = {f.get("feature_id"): i for i, f in enumerate(data.get("timeline", []))}
        if len(positions) != len(data.get("timeline", [])):
            raise ValueError("Duplicate feature identifiers in project")
        for fid, dependencies in data.get("object_history", {}).get("dependencies", {}).items():
            for dependency in dependencies:
                if fid not in positions or dependency not in positions or positions[dependency] >= positions[fid]:
                    raise ValueError("Invalid or circular object history dependency")
        doc.object_history.load(data.get("object_history", {}))
        kept, states, outputs = doc.timeline.keep_steps(keep_steps)
        doc.sketches.clear()
        doc.bodies.clear()
        doc.active_sketch = None
        doc.selected_body_ids = []
        doc.selected_profile = None
        doc.selected_extra = []
        doc.name = data.get("name", doc.name)
        doc.units = data.get("units", "mm")
        doc.parameters = [Parameter(q["name"], q["expr"], q.get("comment", "")) for q in data.get("parameters", [])]

        doc.construction_planes = dict(data.get("construction_planes", {}))
        doc.sections = dict(data.get("sections", {}))
        doc.origin_vis = default_origin_vis()
        saved_vis = data.get("origin_vis", {})
        doc.origin_vis["all"] = bool(saved_vis.get("all", True))
        for key in ("axes", "planes"):
            doc.origin_vis[key].update({k: bool(v) for k, v in saved_vis.get(key, {}).items() if k in doc.origin_vis[key]})
        doc.canvases = dict(data.get("canvases", {}))
        doc.body_colors = {k: list(v) for k, v in data.get("body_colors", {}).items()}
        doc.construction_bodies = set(data.get("construction_bodies", []))
        doc.favorites = [{"name": g["name"], "items": [list(r) for r in g.get("items", [])]}
                         for g in data.get("favorites", []) if g.get("name")]
        doc.object_groups = [
            {
                **g,
                "id": g["id"],
                "name": g["name"],
                "objects": list(g.get("objects", [])),
                "visible": g.get("visible", True),
                **({"params": dict(g["params"])} if isinstance(g.get("params"), dict) else {}),
            }
            for g in data.get("object_groups", []) if g.get("id") and g.get("name")
        ]
        doc.lids = set(data.get("lids", []))
        doc.print_parts = {str(k): str(v) for k, v in data.get("print_parts", {}).items()}

        # Load sketches
        same = {f.sketch.sketch_id: (f.sketch, f_data["sketch"]) for f, f_data in zip(kept, data.get("timeline", []))
                if f.feature_type == "sketch"}
        for s_data in data.get("sketches", []):
            sketch, kept_data = same.get(s_data["sketch_id"], (None, None))
            if sketch is None or kept_data != s_data:
                sketch = Sketch.from_dict(s_data)
            doc.sketches[sketch.sketch_id] = sketch

        # Load timeline features
        for feat in kept:
            doc.timeline.add_feature(feat)
        for f_data in data.get("timeline", [])[len(kept):]:
            ft = f_data.get("feature_type")
            fid = f_data.get("feature_id")
            fname = f_data.get("name")
            if ft == "branch":
                from omacad.model.features.branch import BranchFeature
                if fname and fname.endswith(" Branch"):          # files before 0.9.9.80.105 named links "… Branch"
                    fname = fname[:-len(" Branch")] + " Linked copy"
                feat = BranchFeature(fid, fname, f_data["source_feature_id"], f_data["source_body_id"],
                                     follow=f_data.get("follow"), beside=f_data.get("beside", False))
                doc.timeline.add_feature(feat)
            elif ft == "box":
                feat = BoxFeature(
                    fid, fname, f_data["length"], f_data["width"], f_data["height"], f_data["center"],
                    plane_origin=f_data.get("plane_origin"), plane_normal=f_data.get("plane_normal"),
                    plane_u=f_data.get("plane_u"), plane_v=f_data.get("plane_v"),
                    taper_angle=f_data.get("taper_angle", 0.0),
                    wall_thickness=f_data.get("wall_thickness", 0.0),
                    outer_round=f_data.get("outer_round", 0.0),
                    outer_round_kind=f_data.get("outer_round_kind", "fillet"),
                    inner_round=f_data.get("inner_round", 0.0),
                    inner_round_kind=f_data.get("inner_round_kind", "fillet"),
                    translation=f_data.get("translation"),
                    lip_height=f_data.get("lip_height", 0.0),
                    lip_step=f_data.get("lip_step", 0.0),
                    bottom_thickness=f_data.get("bottom_thickness", 0.0),
                    honeycomb=f_data.get("honeycomb", False),
                    honeycomb_size=f_data.get("honeycomb_size", 4.0),
                    honeycomb_wall=f_data.get("honeycomb_wall", 1.2),
                    honeycomb_margin=f_data.get("honeycomb_margin", 2.0),
                    is_lid=f_data.get("is_lid", False),
                    clearance=f_data.get("clearance", 0.2),
                    lid_top=f_data.get("lid_top", 2.0),
                    tab_size=f_data.get("tab_size", 4.0),
                    snap_size=f_data.get("snap_size", 0.6),
                    slot_length=f_data.get("slot_length", 0.0),
                    slot_width=f_data.get("slot_width", 0.0),
                )
                doc.timeline.add_feature(feat)
            elif ft == "cylinder":
                feat = CylinderFeature(
                    fid, fname, f_data["radius"], f_data["height"], f_data["center"],
                    plane_origin=f_data.get("plane_origin"), plane_normal=f_data.get("plane_normal"),
                    plane_u=f_data.get("plane_u"), plane_v=f_data.get("plane_v"),
                    taper_angle=f_data.get("taper_angle", 0.0),
                    wall_thickness=f_data.get("wall_thickness", 0.0),
                    outer_round=f_data.get("outer_round", 0.0),
                    outer_round_kind=f_data.get("outer_round_kind", "fillet"),
                    inner_round=f_data.get("inner_round", 0.0),
                    inner_round_kind=f_data.get("inner_round_kind", "fillet"),
                    translation=f_data.get("translation"),
                )
                doc.timeline.add_feature(feat)
            elif ft == "prism":
                feat = PrismFeature(
                    fid, fname, f_data["across_flats"], f_data["height"], f_data["center"], sides=f_data.get("sides", 6),
                    plane_origin=f_data.get("plane_origin"), plane_normal=f_data.get("plane_normal"),
                    plane_u=f_data.get("plane_u"), plane_v=f_data.get("plane_v"),
                    taper_angle=f_data.get("taper_angle", 0.0),
                    wall_thickness=f_data.get("wall_thickness", 0.0),
                    outer_round=f_data.get("outer_round", 0.0),
                    outer_round_kind=f_data.get("outer_round_kind", "fillet"),
                    inner_round=f_data.get("inner_round", 0.0),
                    inner_round_kind=f_data.get("inner_round_kind", "fillet"),
                    translation=f_data.get("translation"),
                )
                doc.timeline.add_feature(feat)
            elif ft == "sphere":
                feat = SphereFeature(
                    fid, fname, f_data["radius"],
                    center=f_data.get("center", "center"),
                    plane_origin=f_data.get("plane_origin"),
                    plane_normal=f_data.get("plane_normal"),
                    plane_u=f_data.get("plane_u"),
                    plane_v=f_data.get("plane_v"),
                    wall_thickness=f_data.get("wall_thickness", 0.0),
                    translation=f_data.get("translation"),
                )
                doc.timeline.add_feature(feat)
            elif ft == "lithophane":
                from omacad.model.features.lithophane import LithophaneFeature
                feat = LithophaneFeature(fid, fname, translation=f_data.get("translation"),
                                         **{k: f_data[k] for k in LithophaneFeature.PARAMS if k in f_data})
                doc.timeline.add_feature(feat)
            elif ft == "star_bracket":
                from omacad.model.features.star_bracket import StarBracketFeature
                feat = StarBracketFeature(
                    fid, fname, f_data.get("part_type", "outer"),
                    tube_size=f_data.get("tube_size", 10.0),
                    tube_length=f_data.get("tube_length", 250.0),
                    clearance=f_data.get("clearance", 0.25),
                    wall_thickness=f_data.get("wall_thickness", 2.5),
                    socket_depth=f_data.get("socket_depth", 25.0),
                    hole_diameter=f_data.get("hole_diameter", 3.5),
                    hole_offset=f_data.get("hole_offset", 12.0),
                    double_holes=f_data.get("double_holes", False),
                    hole_spacing=f_data.get("hole_spacing", 15.0),
                    reinforcement=f_data.get("reinforcement", True),
                    post=f_data.get("post", False),
                    post_height=f_data.get("post_height", 25.0),
                    second_star=f_data.get("second_star", False),
                    cross_tube_length=f_data.get("cross_tube_length", 150.0),
                    angle=f_data.get("angle", 36.0),
                    outer_angle=f_data.get("outer_angle"),
                    inner_angle=f_data.get("inner_angle"),
                    foot_width=f_data.get("foot_width", 40.0),
                    foot_length=f_data.get("foot_length", 70.0),
                    foot_thickness=f_data.get("foot_thickness", 4.0),
                    foot_tube_angle=f_data.get("foot_tube_angle", 36.0),
                    assembled=f_data.get("assembled", False),
                    translation=f_data.get("translation"),
                )
                doc.timeline.add_feature(feat)
            elif ft == "cone":
                feat = ConeFeature(fid, fname, f_data["radius"], f_data["height"], f_data.get("center", False),
                                   top_radius=f_data.get("top_radius", 0.0), wall_thickness=f_data.get("wall_thickness", 0.0),
                                   plane_origin=f_data.get("plane_origin"), plane_normal=f_data.get("plane_normal"),
                                   plane_u=f_data.get("plane_u"), plane_v=f_data.get("plane_v"),
                                   translation=f_data.get("translation"))
                doc.timeline.add_feature(feat)
            elif ft == "sweep":
                feat = SweepFeature(fid, fname, f_data["sketch_id"], f_data["profile_idx"], f_data["path"],
                                    f_data.get("operation", "new_body"), f_data.get("twist", 0.0),
                                    f_data.get("extra_profiles"))
                feat.load_profile_refs(f_data)
                doc.timeline.add_feature(feat)
            elif ft == "pipe":
                feat = PipeFeature(fid, fname, f_data["path"], f_data.get("diameter", 5.0), f_data.get("thickness", 0.0),
                                   f_data.get("operation", "new_body"))
                doc.timeline.add_feature(feat)
            elif ft == "loft":
                feat = LoftFeature(fid, fname, f_data["sections"], f_data.get("operation", "new_body"),
                                 f_data.get("twist", 0.0), smooth=f_data.get("smooth", False))
                doc.timeline.add_feature(feat)
            elif ft == "sketch":
                sk = Sketch.from_dict(f_data["sketch"])
                doc.sketches[sk.sketch_id] = sk
                feat = SketchFeature(fid, fname, sk, f_data.get("reference_bodies"))
                doc.timeline.add_feature(feat)
            elif ft == "linked_sketch":
                from omacad.model.features.linked_sketch import LinkedSketchFeature
                feat = LinkedSketchFeature(
                    fid, fname, f_data["source_sketch_id"], f_data["target_sketch_id"],
                    f_data["target_plane_spec"], f_data.get("scale", 1.0)
                )
                doc.timeline.add_feature(feat)
            elif ft == "extrude":
                feat = ExtrudeFeature(
                    fid, fname, f_data["sketch_id"], f_data["profile_idx"], f_data["distance"], f_data["operation"],
                    f_data.get("direction", "one_side"), f_data.get("distance2", 0.0),
                    extra_profiles=f_data.get("extra_profiles", []),
                    extra_refs=f_data.get("extra_refs", []), holes=f_data.get("holes", []),
                    start_offset=f_data.get("start_offset", 0.0), twist=f_data.get("twist", 0.0),
                )
                feat.load_profile_refs(f_data)
                doc.timeline.add_feature(feat)
            elif ft == "emboss":
                feat = EmbossFeature(
                    fid, fname, f_data["sketch_id"], f_data["profile_idx"], f_data.get("depth", 1.0),
                    flip=f_data.get("flip", False), dx=f_data.get("dx", 0.0), dy=f_data.get("dy", 0.0),
                    rotation=f_data.get("rotation", 0.0), wrap=f_data.get("wrap", True),
                    extra_profiles=f_data.get("extra_profiles", []),
                    extra_refs=f_data.get("extra_refs", []))
                feat.load_profile_refs(f_data)
                doc.timeline.add_feature(feat)
            elif ft == "revolve":
                feat = RevolveFeature(fid, fname, f_data["sketch_id"], f_data["profile_idx"],
                                      f_data.get("segments", 96), f_data.get("operation", "new_body"),
                                      axis=f_data.get("axis", ["v"]), angle=f_data.get("angle", 360.0),
                                      direction=f_data.get("direction", "one_side"), angle2=f_data.get("angle2", 0.0),
                                      extra_profiles=f_data.get("extra_profiles", []))
                feat.load_profile_refs(f_data)
                doc.timeline.add_feature(feat)
            elif ft == "delete_body":
                feat = DeleteBodyFeature(fid, fname, f_data["target_body_id"])
                doc.timeline.add_feature(feat)
            elif ft == "hole":
                feat = HoleFeature(fid, fname, f_data.get("points", []),
                                   **{k: f_data[k] for k in ("hole_type", "diameter", "depth", "through", "cb_diameter", "cb_depth",
                                                             "cs_diameter", "cs_angle", "tip", "tip_angle", "chamfer", "chamfer_angle",
                                                             "chamfer_depth") if k in f_data})
                doc.timeline.add_feature(feat)
            elif ft == "fillet":
                feat = FilletFeature(fid, fname, [tuple(e) if e and isinstance(e[0], str) else (e[0], e[1]) for e in f_data["edges"]],
                                     f_data["size"], f_data.get("kind", "fillet"), f_data.get("chamfer_type", "equal"),
                                     f_data.get("size2", 0.0), f_data.get("angle", 45.0), f_data.get("flip", False),
                                     edge_sizes=f_data.get("edge_sizes"))
                doc.timeline.add_feature(feat)
            elif ft == "pattern":
                feat = PatternFeature(fid, fname, f_data.get("source_ids", []), f_data.get("kind", "linear"),
                                      **{k: f_data[k] for k in ("axis1", "count1", "spacing1", "axis2", "count2", "spacing2",
                                                                 "mirror_mode", "about", "angle", "rotation_axis", "axis_origin", "axis_direction") if k in f_data})
                doc.timeline.add_feature(feat)
            elif ft == "combine":
                feat = CombineFeature(fid, fname, f_data["target_body_id"], f_data["tool_body_id"],
                                      f_data.get("operation", "join"), keep_tool=f_data.get("keep_tool", False))
                doc.timeline.add_feature(feat)
            elif ft == "split_body":
                feat = SplitBodyFeature(
                    fid, fname, f_data["target_body_id"], f_data["plane_id"],
                    plane_origin=f_data.get("plane_origin"),
                    plane_normal=f_data.get("plane_normal"),
                    new_body_name=f_data.get("new_body_name"),
                    frozen_source=f_data.get("frozen_source"),
                    keep=f_data.get("keep", "both"),
                    other_body_id=f_data.get("other_body_id"),
                )
                doc.timeline.add_feature(feat)
            elif ft == "lip_joint":
                feat = LipJointFeature(
                    fid, fname, f_data["target_body_id"], f_data.get("role", "lip"),
                    f_data["plane_id"],
                    plane_origin=f_data.get("plane_origin"),
                    plane_normal=f_data.get("plane_normal"),
                    height=f_data.get("height", 5.0),
                    width=f_data.get("width", 0.0),
                    clearance=f_data.get("clearance", 0.2),
                    style=f_data.get("style", "inner"),
                    snap_fit=f_data.get("snap_fit", False),
                )
                doc.timeline.add_feature(feat)
            elif ft == "lid":
                from omacad.model.features.lid import LidFeature
                feat = LidFeature(fid, fname, f_data["target_body_id"],
                                  **{k: f_data[k] for k in LidFeature.PARAMS if k in f_data})
                doc.timeline.add_feature(feat)
            elif ft == "shell":
                feat = ShellFeature(
                    fid, fname, f_data["target_body_id"], f_data.get("thickness", 2.0),
                    open_faces=f_data.get("open_faces", []),
                    direction=f_data.get("direction", "inside"), thickness2=f_data.get("thickness2", 2.0),
                )
                doc.timeline.add_feature(feat)
            elif ft == "knurl":
                feat = KnurlFeature(fid, fname, f_data["target_body_id"], f_data.get("faces", []),
                                    **{k: f_data[k] for k in KnurlFeature.PARAMS if k in f_data})
                doc.timeline.add_feature(feat)
            elif ft == "japandi":
                feat = JapandiFeature(fid, fname, f_data["target_body_id"], f_data.get("faces", []),
                                      **{k: f_data[k] for k in JapandiFeature.PARAMS if k in f_data})
                doc.timeline.add_feature(feat)
            elif ft == "wavy_slices":
                feat = WavySlicesFeature(fid, fname, f_data["target_body_id"],
                                         **{k: f_data[k] for k in WavySlicesFeature.PARAMS if k in f_data})
                doc.timeline.add_feature(feat)
            elif ft == "offset_face":
                feat = OffsetFaceFeature(fid, fname, f_data["target_body_id"], f_data.get("faces", []), f_data.get("distance", 0.2))
                doc.timeline.add_feature(feat)
            elif ft == "honeycomb":
                feat = HoneycombFeature(fid, fname, f_data["target_body_id"], f_data.get("faces", []),
                                        **{k: f_data[k] for k in HoneycombFeature.PARAMS if k in f_data})
                doc.timeline.add_feature(feat)
            elif ft == "move":
                feat = MoveFeature(
                    fid, fname, f_data["target_body_id"],
                    dx=f_data.get("dx", 0.0), dy=f_data.get("dy", 0.0), dz=f_data.get("dz", 0.0),
                    rx=f_data.get("rx", 0.0), ry=f_data.get("ry", 0.0), rz=f_data.get("rz", 0.0),
                    pivot=f_data.get("pivot", "center"),
                    from_point=f_data.get("from_point"), to_point=f_data.get("to_point"),
                    copy_body=f_data.get("copy_body", False),
                )
                doc.timeline.add_feature(feat)
            elif ft == "import_mesh":
                feat = ImportMeshFeature(
                    fid, fname, f_data.get("vertices", []), f_data.get("triangles", []),
                    source_file=f_data.get("source_file", ""),
                    created_body_id=f_data.get("created_body_id"),
                )
                doc.timeline.add_feature(feat)
            elif ft == "joint":
                feat = JointFeature(
                    fid, fname, f_data["target_body_id"],
                    ref_body_id=f_data.get("ref_body_id"),
                    joint_type=f_data.get("joint_type", "revolute"),
                    origin=f_data.get("origin", (0.0, 0.0, 0.0)),
                    axis=f_data.get("axis", (0.0, 0.0, 1.0)),
                    value=f_data.get("value", 0.0),
                    limits_enabled=f_data.get("limits_enabled", True),
                    min_limit=f_data.get("min_limit", 0.0),
                    max_limit=f_data.get("max_limit", 90.0),
                    smart_ref=f_data.get("smart_ref"),
                )
                doc.timeline.add_feature(feat)
            elif ft == "thread":
                feat = ThreadFeature.from_dict(f_data)
                doc.timeline.add_feature(feat)
            elif ft == "cut_thread":
                feat = CutThreadFeature.from_dict(f_data)
                doc.timeline.add_feature(feat)
            else:
                continue
            feat.suppressed = f_data.get("suppressed", False)
            feat.exprs = dict(f_data.get("exprs", {}))
            if f_data.get("target_body_ids") is not None:
                feat.target_body_ids = list(f_data["target_body_ids"])

        doc.timeline.take_back(states, outputs)
        Exporter._seed_profile_refs(doc, int(data.get("curve_segments", 48)))   # files from before this was saved used 48
        if "marker_index" in data:
            doc.timeline.marker_index = max(0, min(int(data["marker_index"]), len(doc.timeline.features)))
        active = data.get("active_sketch")
        if active and active in doc.sketches:
            doc.active_sketch = doc.sketches[active]
        doc.timeline.recompute(doc)
        doc.notify_changed()
