import unittest
import numpy as np
from PIL import Image
from character_autorig import ManualReviewRequired

from create_full_body_performance_preview import (
    _build_preview_music_sync,
    _build_head_expression_sequence,
)
from full_body_performance_rig import (
    _authored_performance_layers,
    _build_segmented_source_base,
    _reconstruct_violin_fingerboard_backplate,
    _foot_mask,
    _leg_layers,
    _skin_material_mask,
    _decontaminate_edge_matte_rgb,
    _remove_embedded_props_from_static_layers,
    _extend_torso_layer_with_violin_backplate,
    _restore_bow_hair_in_prop_asset,
    _prepare_fingers,
    _largest_component,
    _canvas_alpha_mask_for_layer,
    _canvas_alpha_mask_for_layers,
    _restore_torso_hidden_overlap_from_reference,
    _extract_source_aligned_joint_surfaces,
    _extract_source_alpha_intersection_arm_surfaces,
    _validate_artist_joint_polygon,
    _configure_continuous_body_meshes,
    _partition_torso_and_joint_surfaces_from_base,
    _build_source_motion_backplate,
    _build_premium_character_quality_gate,
)


class FullBodyPerformanceRigTests(unittest.TestCase):
    def test_artist_joint_polygon_validator_normalizes_closed_source_pixel_path(self):
        normalized = _validate_artist_joint_polygon(
            "left_knee",
            [[20.2, 20.1], [80, 20], [80, 80], [20, 80], [20.2, 20.1]],
            canvas_width=100,
            canvas_height=100,
            anchor_x=50,
            anchor_y=50,
        )
        self.assertEqual(normalized, [[20.0, 20.0], [80.0, 20.0], [80.0, 80.0], [20.0, 80.0]])

    def test_artist_joint_polygon_validator_rejects_self_intersection(self):
        with self.assertRaisesRegex(ManualReviewRequired, "self-intersects"):
            _validate_artist_joint_polygon(
                "left_knee",
                [[20, 20], [80, 80], [20, 80], [80, 20]],
                canvas_width=100,
                canvas_height=100,
                anchor_x=50,
                anchor_y=50,
            )

    def test_artist_joint_polygon_validator_rejects_degenerate_area(self):
        with self.assertRaisesRegex(ManualReviewRequired, "degenerate"):
            _validate_artist_joint_polygon(
                "left_ankle",
                [[20, 20], [30, 30], [40, 40]],
                canvas_width=100,
                canvas_height=100,
                anchor_x=30,
                anchor_y=30,
            )

    def test_artist_joint_polygon_validator_requires_joint_pivot_inside_surface(self):
        with self.assertRaisesRegex(ManualReviewRequired, "does not contain its mapped joint pivot"):
            _validate_artist_joint_polygon(
                "right_hip",
                [[10, 10], [30, 10], [30, 30], [10, 30]],
                canvas_width=100,
                canvas_height=100,
                anchor_x=50,
                anchor_y=50,
            )

    def test_artist_joint_polygon_validator_rejects_out_of_bounds_and_duplicate_vertices(self):
        common = {
            "canvas_width": 100,
            "canvas_height": 100,
            "anchor_x": 50,
            "anchor_y": 50,
        }
        with self.assertRaisesRegex(ManualReviewRequired, "outside the source canvas"):
            _validate_artist_joint_polygon(
                "right_knee", [[-1, 20], [80, 20], [80, 80]], **common
            )
        with self.assertRaisesRegex(ManualReviewRequired, "repeats a non-closing vertex"):
            _validate_artist_joint_polygon(
                "right_knee",
                [[20, 20], [80, 20], [80, 80], [20, 80], [80, 20]],
                **common,
            )

    def test_adds_jacket_underlay_only_under_authored_moving_and_hidden_regions(self):
        import json
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            torso = Image.new("RGBA", (30, 30), (20, 40, 60, 255))
            torso.putpixel((5, 5), (20, 40, 60, 0))
            # Leave an opaque-reference-covered hole beneath the moving arm
            # region so the test proves that the new underlay alpha is added.
            for y in range(4, 20):
                for x in range(12, 20):
                    torso.putpixel((x, y), (20, 40, 60, 0))
            torso.save(root / "torso.png")
            hand_bytes = b"hand-animation-asset-must-remain-untouched"
            (root / "left_hand.png").write_bytes(hand_bytes)

            reference = Image.new("RGBA", (8, 8), (210, 30, 45, 255))
            for y in range(4):
                for x in range(4):
                    reference.putpixel((x, y), (0, 0, 0, 0))
            reference.save(root / "reference-part-003.png")

            hidden = np.zeros((40, 40), dtype=np.uint8)
            hidden[8:24, 8:24] = 255
            Image.fromarray(hidden, mode="L").save(
                root / "torso-hidden-overlap-mask.png"
            )
            moving = np.zeros((40, 40), dtype=np.uint8)
            moving[4:36, 4:36] = 255
            Image.fromarray(moving, mode="L").save(
                root / "full-body-moving-mask.png"
            )

            prop = Image.new("RGBA", (4, 4), (90, 90, 90, 255))
            prop.save(root / "prop-violin.png")
            character = {
                "canvas": {"width": 40, "height": 40},
                "layers": [
                    {
                        "id": "torso", "role": "torso", "src": "torso.png",
                        "x": 4, "y": 4, "width": 30, "height": 30,
                    },
                    {
                        "id": "left_hand", "role": "left_hand", "src": "left_hand.png",
                        "x": 4, "y": 4, "width": 30, "height": 30,
                    },
                ],
                "props": {
                    "violin": {
                        "src": "prop-violin.png", "x": 14, "y": 14,
                        "width": 4, "height": 4,
                    },
                },
            }

            before = np.asarray(Image.open(root / "torso.png").convert("RGBA"))
            result = _restore_torso_hidden_overlap_from_reference(
                root, character, reference_transform=(8, 8, 16, 16)
            )
            after = np.asarray(Image.open(root / "torso.png").convert("RGBA"))
            restoration_mask = np.asarray(
                Image.open(root / "torso-reference-restoration-mask.png").convert("L")
            ) > 0
            local_mask = restoration_mask[4:34, 4:34]

            self.assertGreater(result["pixels_restored"], 100)
            self.assertGreater(result["underlay_pixels_added"], 100)
            self.assertEqual(
                result["underlay_pixels_added"],
                int(np.count_nonzero((before[:, :, 3] <= 12) & (after[:, :, 3] >= 240))),
            )
            self.assertEqual(result["hand_forearm_assets_modified"], 0)
            self.assertFalse(result["hand_animation_data_modified"])
            self.assertTrue(result["existing_torso_alpha_preserved"])
            self.assertTrue(result["layer_alpha_preserved_outside_underlay_mask"])
            self.assertTrue(result["new_underlay_limited_to_restoration_mask"])
            self.assertTrue(result["source_pixels_outside_restoration_mask_preserved"])
            self.assertFalse(np.array_equal(after[:, :, 3], before[:, :, 3]))
            self.assertTrue(np.array_equal(after[:, :, 3][~local_mask], before[:, :, 3][~local_mask]))
            self.assertGreater(int(np.count_nonzero(after[local_mask, 0] == 210)), 100)
            # A reference patch may never replace the violin footprint.
            self.assertTrue(np.array_equal(after[10:14, 10:14], before[10:14, 10:14]))
            self.assertEqual((root / "left_hand.png").read_bytes(), hand_bytes)
            self.assertEqual(result["prop_pixels_excluded"], 16)

    def test_arm_joint_bridges_transfer_only_exact_shared_source_alpha_pixels(self):
        import tempfile
        from pathlib import Path

        size = 100
        source_pixels = np.full((size, size, 4), (86, 54, 38, 255), dtype=np.uint8)
        source = Image.fromarray(source_pixels, mode="RGBA")

        masks = {}
        masks["left_upper_arm"] = np.zeros((size, size), dtype=bool)
        masks["left_upper_arm"][10:35, 10:35] = True
        masks["left_forearm"] = np.zeros((size, size), dtype=bool)
        masks["left_forearm"][22:47, 22:47] = True
        masks["left_forearm"][60:85, 10:35] = True
        masks["left_hand"] = np.zeros((size, size), dtype=bool)
        masks["left_hand"][72:97, 22:47] = True

        masks["right_upper_arm"] = np.zeros((size, size), dtype=bool)
        masks["right_upper_arm"][10:35, 60:85] = True
        masks["right_forearm"] = np.zeros((size, size), dtype=bool)
        masks["right_forearm"][22:47, 72:97] = True
        masks["right_forearm"][60:85, 60:85] = True
        masks["right_hand"] = np.zeros((size, size), dtype=bool)
        masks["right_hand"][72:97, 72:97] = True

        roles = [
            ("left_upper_arm", 20), ("left_forearm", 30), ("left_hand", 40),
            ("right_upper_arm", 21), ("right_forearm", 31), ("right_hand", 42),
        ]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            layers = []
            for role, z_index in roles:
                pixels = source_pixels.copy()
                pixels[~masks[role], 3] = 0
                asset = role + ".png"
                Image.fromarray(pixels, mode="RGBA").save(root / asset)
                layers.append({
                    "id": role, "role": role, "src": asset,
                    "x": 0, "y": 0, "width": size, "height": size,
                    "z_index": z_index,
                })

            prop = np.zeros((size, size), dtype=np.uint8)
            prop[23:25, 23:25] = 255  # Four prop pixels inside the left-elbow overlap.
            character = {
                "canvas": {"width": size, "height": size},
                "joints": {
                    "left_shoulder": {"x": 0.27, "y": 0.07},
                    "right_shoulder": {"x": 0.77, "y": 0.07},
                    "left_elbow": {"x": 0.27, "y": 0.27},
                    "right_elbow": {"x": 0.77, "y": 0.27},
                    "left_wrist": {"x": 0.27, "y": 0.77},
                    "right_wrist": {"x": 0.77, "y": 0.77},
                },
                "layers": layers,
            }
            bridge_layers, moving, report = _extract_source_alpha_intersection_arm_surfaces(
                source, root, character=character, prop_masks={"violin": prop},
            )

            expected_regions = {"left_elbow", "right_elbow", "left_wrist", "right_wrist"}
            self.assertEqual(
                {item["joint_surface"]["joint"] for item in bridge_layers},
                expected_regions,
            )
            self.assertEqual(report["method"], "exact_parent_child_source_alpha_intersection_no_synthetic_caps")
            self.assertEqual(report["joint_surface_layer_count"], 4)
            self.assertEqual(report["regions"]["left_elbow"]["source_overlap_pixels"], 165)
            self.assertEqual(report["prop_pixels_excluded"], 4)
            self.assertEqual(report["source_pixels_created_outside_intersection"], 0)
            self.assertFalse(report["source_rgb_modified"])
            self.assertEqual(report["hand_assets_modified"], 2)
            self.assertGreater(report["hand_alpha_pixels_removed"], 0)
            self.assertFalse(report["hand_animation_data_modified"])
            self.assertEqual(int(moving.sum()), 165 + 169 * 3)

            source_array = np.asarray(source, dtype=np.uint8)
            for layer in bridge_layers:
                joint_name = layer["joint_surface"]["joint"]
                region = report["regions"][joint_name]
                self.assertGreaterEqual(region["source_overlap_pixels"], 120)
                self.assertLessEqual(region["source_overlap_pixels"], 900)
                self.assertGreater(region["parent_alpha_pixels_removed"], 0)
                self.assertGreater(region["child_alpha_pixels_removed"], 0)
                self.assertEqual(region["source_pixels_created_outside_intersection"], 0)
                self.assertEqual(layer["joint_surface"]["blend_weight"], 0.5)
                axis_start = layer["joint_surface"]["blend_axis_start"]
                axis_end = layer["joint_surface"]["blend_axis_end"]
                self.assertEqual(len(axis_start), 2)
                self.assertEqual(len(axis_end), 2)
                self.assertTrue(all(0.0 <= value <= 1.0 for value in axis_start + axis_end))
                self.assertGreaterEqual(
                    float(np.hypot(axis_end[0] - axis_start[0], axis_end[1] - axis_start[1])),
                    0.03,
                )
                self.assertEqual(layer["joint_surface"]["synthetic_geometry_added"], False)

                patch_mask = _canvas_alpha_mask_for_layer(
                    root, layer, canvas_width=size, canvas_height=size
                )
                # Feathering is inward-only: every nontransparent patch pixel
                # must already belong to the exact original parent/child mask intersection.
                parent_role = layer["joint_surface"]["parent_role"]
                child_role = layer["joint_surface"]["child_role"]
                original_intersection = masks[parent_role] & masks[child_role]
                if joint_name == "left_elbow":
                    original_intersection &= ~(prop > 12)
                self.assertFalse(np.any(patch_mask & ~original_intersection))

                with Image.open(root / layer["src"]) as opened:
                    patch = np.asarray(opened.convert("RGBA"), dtype=np.uint8)
                x, y = int(layer["x"]), int(layer["y"])
                yy, xx = np.where(patch[:, :, 3] > 0)
                self.assertTrue(np.array_equal(
                    patch[yy, xx, :3],
                    source_array[y + yy, x + xx, :3],
                ), "Bridge RGB must be copied unchanged from the preserved source.")

            # Transfer is surgical: every segment keeps its other source pixels.
            for role, _z in roles:
                after = _canvas_alpha_mask_for_layer(
                    root,
                    next(layer for layer in layers if layer["role"] == role),
                    canvas_width=size,
                    canvas_height=size,
                )
                self.assertLess(int(after.sum()), int(masks[role].sum()))
                self.assertGreater(int(after.sum()), 0)

    def test_joint_surface_caps_are_deferred_and_original_source_pixels_stay_on_body_layers(self):
        import json
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source_pixels = np.zeros((100, 100, 4), dtype=np.uint8)
            source_pixels[20:70, 20:70] = (86, 54, 38, 255)
            source = Image.fromarray(source_pixels, mode="RGBA")
            Image.new("RGBA", (28, 28), (86, 54, 38, 255)).save(root / "left_thigh.png")
            Image.new("RGBA", (28, 28), (86, 54, 38, 255)).save(root / "left_calf.png")
            parent_before = (root / "left_thigh.png").read_bytes()
            child_before = (root / "left_calf.png").read_bytes()
            hand_bytes = b"protected-hand-asset-bytes"
            (root / "left_hand.png").write_bytes(hand_bytes)
            character = {
                "canvas": {"width": 100, "height": 100},
                "joints": {"elbow": {"x": 0.45, "y": 0.45}},
                "layers": [
                    {"role": "left_thigh", "src": "left_thigh.png", "x": 30, "y": 30, "width": 28, "height": 28},
                    {"role": "left_calf", "src": "left_calf.png", "x": 40, "y": 30, "width": 28, "height": 28},
                    {"role": "left_hand", "src": "left_hand.png", "x": 40, "y": 38, "width": 12, "height": 12},
                ],
            }
            manifest = {
                "schema_version": 1,
                "canvas": {"width": 100, "height": 100},
                "joint_surfaces": {
                    "schema_version": 1,
                    "regions": {
                        "left_elbow": {
                            "anchor": "elbow",
                            "parent_role": "left_thigh",
                            "child_role": "left_calf",
                            "outline": {
                                "profile": "tapered_source_capsule",
                                "half_length_px": 18,
                                "half_width_px": 12,
                                "minimum_pixels": 40,
                            },
                        }
                    },
                },
            }
            manifest_path = root / "regions.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            prop = np.zeros((100, 100), dtype=np.uint8)
            prop[42:47, 42:47] = 255
            layers, moving, report = _extract_source_aligned_joint_surfaces(
                source, root, regions_manifest_path=manifest_path,
                character=character, prop_masks={"violin": prop},
            )

            self.assertEqual(layers, [])
            self.assertFalse(moving.any())
            self.assertEqual(report["method"], "artist_approved_absolute_source_polygon_joint_surfaces_only")
            self.assertEqual(report["joint_surface_layer_count"], 0)
            self.assertEqual(report["source_pixels_transferred"], 0)
            self.assertEqual(report["parent_child_alpha_pixels_removed"], 0)
            self.assertEqual(
                report["regions"]["left_elbow"]["reason"],
                "protected_upper_body_joint_asset_out_of_scope",
            )
            self.assertEqual((root / "left_thigh.png").read_bytes(), parent_before)
            self.assertEqual((root / "left_calf.png").read_bytes(), child_before)
            self.assertEqual((root / "left_hand.png").read_bytes(), hand_bytes)
            self.assertFalse((root / "joint_surface_left_elbow.png").exists())


    def test_artist_approved_source_polygon_extracts_only_original_lower_body_pixels(self):
        import json
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source_pixels = np.zeros((100, 100, 4), dtype=np.uint8)
            source_pixels[20:80, 20:80] = (86, 54, 38, 255)
            source = Image.fromarray(source_pixels, mode="RGBA")
            Image.new("RGBA", (60, 60), (86, 54, 38, 255)).save(root / "left_thigh.png")
            Image.new("RGBA", (60, 60), (86, 54, 38, 255)).save(root / "left_calf.png")
            hand_bytes = b"protected-hand-asset-bytes"
            (root / "left_hand.png").write_bytes(hand_bytes)
            parent_before = np.asarray(Image.open(root / "left_thigh.png").convert("RGBA")).copy()
            child_before = np.asarray(Image.open(root / "left_calf.png").convert("RGBA")).copy()
            character = {
                "canvas": {"width": 100, "height": 100},
                "joints": {
                    "elbow": {"x": 0.50, "y": 0.50},
                    "proximal": {"x": 0.30, "y": 0.50},
                    "distal": {"x": 0.70, "y": 0.50},
                },
                "layers": [
                    {"role": "left_thigh", "src": "left_thigh.png", "x": 20, "y": 20, "width": 60, "height": 60},
                    {"role": "left_calf", "src": "left_calf.png", "x": 20, "y": 20, "width": 60, "height": 60},
                    {"role": "left_hand", "src": "left_hand.png", "x": 20, "y": 20, "width": 12, "height": 12},
                ],
            }
            polygon = [[40, 40], [60, 40], [60, 60], [40, 60]]
            manifest = {
                "schema_version": 1,
                "canvas": {"width": 100, "height": 100},
                "joint_surfaces": {
                    "schema_version": 1,
                    "regions": {
                        "left_knee": {
                            "anchor": "elbow",
                            "parent_role": "left_thigh",
                            "child_role": "left_calf",
                            "blend_axis_joints": ["proximal", "distal"],
                            "minimum_pixels": 40,
                            "edge_feather_px": 0.5,
                            "artist_source_polygon": polygon,
                            "artwork_status": "artist_approved",
                        },
                        "left_elbow": {
                            "anchor": "elbow",
                            "parent_role": "left_thigh",
                            "child_role": "left_calf",
                            "artist_source_polygon": polygon,
                            "artwork_status": "artist_approved",
                        },
                    },
                },
            }
            manifest_path = root / "regions.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            prop = np.zeros((100, 100), dtype=np.uint8)
            prop[45:48, 45:48] = 255

            layers, moving, report = _extract_source_aligned_joint_surfaces(
                source, root, regions_manifest_path=manifest_path,
                character=character, prop_masks={"violin": prop},
            )

            self.assertEqual(len(layers), 1)
            self.assertEqual(layers[0]["joint_surface"]["surface_outline_profile"], "artist_source_polygon")
            self.assertEqual(layers[0]["joint_surface"]["artist_artwork_status"], "artist_approved")
            self.assertEqual(layers[0]["mesh_deformation"], {
                "profile": "joint_surface", "columns": 3, "rows": 3
            })
            self.assertEqual(report["joint_surface_mesh_layer_count"], 1)
            self.assertEqual(layers[0]["joint_surface"]["edge_feather_px"], 0.5)
            knee_report = report["regions"]["left_knee"]
            self.assertEqual(knee_report["edge_feather_px"], 0.5)
            self.assertGreaterEqual(
                knee_report["opaque_core_source_pixels"] / knee_report["source_pixels"],
                0.70,
                "the moving joint patch must keep a substantial opaque source-pixel core",
            )
            self.assertTrue(moving.any())
            self.assertEqual(report["regions"]["left_elbow"]["reason"], "protected_upper_body_joint_asset_out_of_scope")
            self.assertGreater(report["prop_pixels_excluded"], 0)
            self.assertEqual((root / "left_hand.png").read_bytes(), hand_bytes)
            after_parent = np.asarray(Image.open(root / "left_thigh.png").convert("RGBA"))
            after_child = np.asarray(Image.open(root / "left_calf.png").convert("RGBA"))
            patch_alpha = np.asarray(
                Image.open(root / "joint_surface_left_knee.png").convert("RGBA").getchannel("A")
            )
            patch_meta = layers[0]
            patch_x, patch_y = int(patch_meta["x"]), int(patch_meta["y"])
            patch_h, patch_w = patch_alpha.shape
            patch_alpha_canvas = np.zeros((100, 100), dtype=np.uint8)
            patch_alpha_canvas[
                patch_y:patch_y + patch_h, patch_x:patch_x + patch_w
            ] = patch_alpha
            core_canvas = moving & (patch_alpha_canvas >= 254)
            feather_canvas = moving & (patch_alpha_canvas > 12) & (patch_alpha_canvas < 254)
            self.assertGreater(int(feather_canvas.sum()), 0,
                "the source patch must have a soft alpha band inside its approved polygon")
            self.assertGreater(int(core_canvas.sum()), 0,
                "the patch must retain an opaque source-pixel core")
            self.assertEqual(
                report["regions"]["left_knee"]["feathered_boundary_source_pixels"],
                int((moving & ~core_canvas).sum()),
            )
            removed_local = core_canvas[20:80, 20:80]
            retained_underlap_local = feather_canvas[20:80, 20:80]
            self.assertTrue(np.all(after_parent[:, :, 3][removed_local] == 0))
            self.assertTrue(np.all(after_child[:, :, 3][removed_local] == 0))
            self.assertTrue(np.all(after_parent[:, :, 3][retained_underlap_local] > 12))
            self.assertTrue(np.all(after_child[:, :, 3][retained_underlap_local] > 12))
            self.assertTrue(np.array_equal(
                parent_before[:, :, 3][~removed_local],
                after_parent[:, :, 3][~removed_local],
            ))
            self.assertTrue(np.array_equal(
                child_before[:, :, 3][~removed_local],
                after_child[:, :, 3][~removed_local],
            ))
            self.assertTrue(np.array_equal(parent_before[:, :, :3], after_parent[:, :, :3]))
            self.assertTrue(np.array_equal(child_before[:, :, :3], after_child[:, :, :3]))
            patch_alpha = np.asarray(
                Image.open(root / "joint_surface_left_knee.png").convert("RGBA").getchannel("A")
            )
            self.assertEqual(int(np.count_nonzero(patch_alpha)), int(moving.sum()))
            self.assertTrue(np.any((patch_alpha > 12) & (patch_alpha < 254)))
            patch_pixels = np.asarray(
                Image.open(root / "joint_surface_left_knee.png").convert("RGBA")
            )
            patch_visible = patch_pixels[:, :, 3] > 12
            self.assertTrue(np.all(patch_pixels[patch_visible, :3] == np.array([86, 54, 38])))
            self.assertFalse(moving[45:48, 45:48].any(),
                "original violin/prop pixels must never be transferred into a joint patch")

    def test_joint_preflight_rejects_later_invalid_polygon_before_any_source_layer_is_changed(self):
        import json
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source_pixels = np.zeros((100, 100, 4), dtype=np.uint8)
            source_pixels[10:90, 10:90] = (86, 54, 38, 255)
            source = Image.fromarray(source_pixels, mode="RGBA")
            roles = ("left_thigh", "left_calf", "right_thigh", "right_calf")
            original_bytes = {}
            layers = []
            for role in roles:
                asset = root / (role + ".png")
                Image.new("RGBA", (80, 80), (86, 54, 38, 255)).save(asset)
                original_bytes[role] = asset.read_bytes()
                layers.append({
                    "role": role, "src": asset.name,
                    "x": 10, "y": 10, "width": 80, "height": 80,
                })
            character = {
                "canvas": {"width": 100, "height": 100},
                "joints": {
                    "left_knee": {"x": 0.50, "y": 0.50},
                    "right_knee": {"x": 0.50, "y": 0.50},
                    "left_hip": {"x": 0.30, "y": 0.50},
                    "left_ankle": {"x": 0.70, "y": 0.50},
                    "right_hip": {"x": 0.30, "y": 0.50},
                    "right_ankle": {"x": 0.70, "y": 0.50},
                },
                "layers": layers,
            }
            manifest = {
                "schema_version": 1,
                "canvas": {"width": 100, "height": 100},
                "joint_surfaces": {
                    "schema_version": 1,
                    "regions": {
                        "left_knee": {
                            "anchor": "left_knee",
                            "parent_role": "left_thigh",
                            "child_role": "left_calf",
                            "blend_axis_joints": ["left_hip", "left_ankle"],
                            "artist_source_polygon": [[30, 30], [70, 30], [70, 70], [30, 70]],
                            "artwork_status": "artist_approved",
                            "minimum_pixels": 40,
                        },
                        "right_knee": {
                            "anchor": "right_knee",
                            "parent_role": "right_thigh",
                            "child_role": "right_calf",
                            "blend_axis_joints": ["right_hip", "right_ankle"],
                            "artist_source_polygon": [[30, 30], [70, 70], [30, 70], [70, 30]],
                            "artwork_status": "artist_approved",
                            "minimum_pixels": 40,
                        },
                    },
                },
            }
            manifest_path = root / "regions.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            with self.assertRaisesRegex(ManualReviewRequired, "self-intersects"):
                _extract_source_aligned_joint_surfaces(
                    source, root, regions_manifest_path=manifest_path,
                    character=character, prop_masks={},
                )

            for role in roles:
                self.assertEqual((root / (role + ".png")).read_bytes(), original_bytes[role])
            self.assertFalse((root / "joint_surface_left_knee.png").exists())
            self.assertFalse((root / "joint-surface-moving-mask.png").exists())

    def test_premium_quality_gate_reports_source_sprite_methods_and_visual_blockers(self):
        report = _build_premium_character_quality_gate(
            composite_base={
                "underpaint_quality": "source_aligned_static_remainder_transparent_moving_head_bow_cutouts",
                "inpaint": "none_alpha_cutout_only",
                "source_alpha_preserved": True,
            },
            continuous_body_deformation={
                "method": "hierarchical_rigid_source_sprite_articulation",
                "deformable_roles": [],
                "deformable_layer_count": 0,
            },
            approved_joint_count=6,
            arm_bridge_count=4,
            joint_surface_count=10,
            finger_digit_count=4,
            finger_segment_count=12,
        )

        self.assertEqual(report["status"], "blocked_pending_visual_character_qa")
        self.assertEqual(
            report["underpaint"],
            "source_aligned_static_remainder_transparent_moving_head_bow_cutouts",
        )
        self.assertEqual(report["underpaint_policy"],
            "source_alpha_preserving_cutout_only_no_generated_inpaint")
        self.assertEqual(report["inpaint_method"], "none_alpha_cutout_only")
        self.assertTrue(report["source_alpha_preserved"])
        self.assertIn("hierarchical_rigid_source_sprite_articulation", report["body"])
        self.assertIn("0 deformable mesh roles", report["body"])
        self.assertIn("blended rigid source-sprite transforms", report["joint_surfaces"])
        self.assertEqual(report["joint_surface_layer_count"], 10)
        self.assertEqual(report["approved_lower_body_joint_count"], 6)
        self.assertEqual(report["upper_body_arm_bridge_count"], 4)
        self.assertIn("4 finger chains use 12", report["hands"])
        self.assertIn("palm mesh deformation is disabled", report["hand_surface_motion"])
        self.assertTrue(any("no re-tracing or re-approval" in item
                            for item in report["release_blockers"]))
        self.assertTrue(any("bow-stick and bow-hair alignment" in item
                            for item in report["release_blockers"]))
        self.assertTrue(all("mesh deformation" not in item
                            for item in report["release_blockers"]))


    def test_all_body_and_joint_surfaces_remain_source_faithful_rigid_image_sprites(self):
        roles = [
            "torso",
            "left_upper_arm", "left_forearm", "right_upper_arm", "right_forearm",
            "left_thigh", "left_calf", "right_thigh", "right_calf",
            "left_hand", "right_hand", "finger_index", "left_foot", "right_foot",
        ]
        layers = [
            {
                "role": role, "id": role, "src": role + ".png",
                "x": 10, "y": 10, "width": 80, "height": 120,
                "mesh_deformation": {"profile": "legacy_test_mesh"},
            }
            for role in roles
        ]
        layers.append({
            "role": "joint_surface_left_knee",
            "id": "joint_surface_left_knee",
            "src": "joint_surface_left_knee.png",
            "x": 10, "y": 90, "width": 24, "height": 24,
            "mesh_deformation": {"profile": "joint_surface", "columns": 3, "rows": 3},
            "joint_surface": {"parent_role": "left_thigh", "child_role": "left_calf"},
        })
        character = {"canvas": {"width": 100, "height": 140}, "layers": layers}

        report = _configure_continuous_body_meshes(character)
        by_role = {layer["role"]: layer for layer in character["layers"]}
        expected_rigid_roles = {
            "torso", "left_upper_arm", "left_forearm", "right_upper_arm", "right_forearm",
            "left_thigh", "left_calf", "right_thigh", "right_calf",
            "left_hand", "right_hand",
        }
        self.assertEqual(report["method"], "hierarchical_rigid_source_sprite_articulation")
        self.assertEqual(report["deformable_layer_count"], 0)
        self.assertEqual(report["deformable_roles"], [])
        self.assertEqual(set(report["rigid_articulation_roles"]), expected_rigid_roles)
        self.assertEqual(report["rigid_joint_surface_roles"], ["joint_surface_left_knee"])
        self.assertEqual(report["joint_surface_motion_policy"],
            "parent_child_blended_rigid_source_sprite_transform")
        self.assertEqual(report["lower_body_render_policy"],
            "source_faithful_img_sprites_with_hierarchical_hip_knee_ankle_transforms")
        self.assertEqual(report["surface_render_policy"],
            "all_character_surfaces_render_as_source_faithful_img_sprites_with_rigid_hierarchical_transforms")
        self.assertEqual(report["hand_surface_mesh_deformation_count"], 0)
        self.assertEqual(len(report["mesh_roles_removed"]), len(layers))
        self.assertTrue(all("mesh_deformation" not in layer for layer in by_role.values()))
        self.assertEqual(report["hand_assets_modified"], 0)
        self.assertFalse(report["hand_animation_data_modified"])


    def test_torso_and_joint_surface_alpha_is_partitioned_from_full_body_underpaint(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            base = Image.new("RGBA", (40, 40), (45, 52, 61, 255))
            torso = Image.new("RGBA", (20, 20), (120, 76, 48, 255))
            base.save(root / "base.png")
            torso.save(root / "torso.png")
            character = {
                "canvas": {"width": 40, "height": 40},
                "layers": [{
                    "role": "torso", "src": "torso.png", "x": 10, "y": 10,
                    "width": 20, "height": 20,
                }],
            }
            joint = np.zeros((40, 40), dtype=bool)
            joint[28:32, 28:32] = True
            before = np.asarray(base.convert("RGBA"))
            report = _partition_torso_and_joint_surfaces_from_base(
                root, character,
                {"src": "base.png"},
                joint,
            )
            with Image.open(root / "base.png") as opened:
                after = np.asarray(opened.convert("RGBA"))
            self.assertEqual(report["method"], "source_alpha_partitioned_into_static_torso_and_joint_surfaces")
            self.assertTrue(report["base_alpha_unchanged_outside_transfer_mask"])
            self.assertTrue(report["composition_source_alpha_reconstituted_by_surface_layers"])
            self.assertTrue(np.all(after[10:30, 10:30, 3] == 0))
            self.assertTrue(np.all(after[28:32, 28:32, 3] == 0))
            self.assertEqual(int(after[5, 5, 3]), int(before[5, 5, 3]))
            self.assertEqual(report["hand_assets_modified"], 0)
            self.assertFalse(report["hand_animation_data_modified"])

    def test_torso_only_partition_uses_explicit_live_torso_transfer_method(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            Image.new("RGBA", (40, 40), (45, 52, 61, 255)).save(root / "base.png")
            Image.new("RGBA", (20, 20), (120, 76, 48, 255)).save(root / "torso.png")
            character = {
                "canvas": {"width": 40, "height": 40},
                "layers": [{
                    "role": "torso", "src": "torso.png", "x": 10, "y": 10,
                    "width": 20, "height": 20,
                }],
            }
            empty_joint_mask = np.zeros((40, 40), dtype=bool)
            report = _partition_torso_and_joint_surfaces_from_base(
                root, character, {"src": "base.png"}, empty_joint_mask
            )
            with Image.open(root / "base.png") as opened:
                after = np.asarray(opened.convert("RGBA"))
            self.assertEqual(report["method"], "source_alpha_partitioned_into_live_torso_surface")
            self.assertEqual(report["joint_surface_source_pixels_transferred"], 0)
            self.assertEqual(report["transfer_mask_asset"], "torso-live-surface-transfer-mask.png")
            self.assertTrue(report["base_alpha_unchanged_outside_transfer_mask"])
            self.assertTrue(report["composition_source_alpha_reconstituted_by_surface_layers"])
            self.assertTrue(np.all(after[10:30, 10:30, 3] == 0))
            self.assertEqual(int(after[5, 5, 3]), 255)

    def test_largest_component_removes_detached_alpha_specks(self):
        mask = np.zeros((32, 32), dtype=np.uint8)
        mask[6:25, 6:25] = 1
        mask[1, 1] = 1
        mask[29, 2] = 1
        mask[26:28, 26:28] = 1

        cleaned = _largest_component(mask)

        self.assertEqual(int(np.count_nonzero(cleaned)), 19 * 19)
        self.assertTrue(cleaned[10, 10])
        self.assertFalse(cleaned[1, 1])
        self.assertFalse(cleaned[29, 2])
        self.assertFalse(cleaned[26, 26])

    def test_preserved_composite_keeps_body_and_cuts_only_bow_and_finger_regions(self):
        import json
        import tempfile
        from pathlib import Path
        from PIL import ImageDraw

        from full_body_performance_rig import _build_preserved_composite_base

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = Image.new("RGBA", (64, 64), (42, 48, 55, 255))
            draw = ImageDraw.Draw(source)
            draw.rectangle((8, 24, 22, 40), fill=(185, 122, 86, 255))
            # A white bow-hair stroke passes through the hand region; it must
            # be removed from the hand overlay and restored only by the bow prop.
            draw.line((26, 22, 21, 42), fill=(245, 238, 225, 255), width=3)
            original_hand_pixel = source.getpixel((14, 30))
            bow_alpha = np.zeros((64, 64), dtype=np.uint8)
            bow_alpha[6:58, 29:34] = 255
            bow_line = Image.new("L", (64, 64), 0)
            ImageDraw.Draw(bow_line).line((26, 22, 21, 42), fill=255, width=3)
            bow_alpha = np.maximum(bow_alpha, np.asarray(bow_line, dtype=np.uint8))
            source.crop((8, 20, 26, 42)).save(root / "left_hand.png")

            finger_manifest = root / "fingers.json"
            finger_manifest.write_text(json.dumps({
                "schema_version": 1,
                "canvas": {"width": 64, "height": 64},
                "fingers": {
                    "index": {
                        "polygon": [[9, 9], [16, 9], [16, 19], [9, 19]],
                        "pivot": [13, 18]
                    }
                }
            }), encoding="utf-8")

            character = {
                "layers": [{
                    "id": "left_hand", "role": "left_hand", "src": "left_hand.png",
                    "x": 8, "y": 20, "width": 18, "height": 22, "z_index": 40,
                }],
                "joints": {"left_wrist": {"x": 0.25, "y": 0.55}},
            }
            result = _build_preserved_composite_base(
                source,
                root,
                bow_canvas_alpha=bow_alpha,
                finger_manifest_path=finger_manifest,
                character=character,
            )
            with Image.open(root / result["src"]) as opened:
                composite = opened.convert("RGBA")
            pixels = np.asarray(composite)
            self.assertEqual(composite.size, (64, 64))
            self.assertEqual(tuple(pixels[30, 14]), original_hand_pixel)
            self.assertEqual(int(pixels[12, 12, 3]), 0)
            self.assertEqual(int(pixels[30, 31, 3]), 255)
            self.assertLess(int(pixels[30, 31, :3].max()), 245)
            self.assertEqual(result["mode"], "intact_full_body_with_bow_and_finger_cutouts")
            self.assertTrue(result["preserves_original_arms_hands_legs_and_head"])
            self.assertGreater(result["bow_pixels_reconstructed"], 0)
            self.assertGreater(result["finger_pixels_separated"], 0)
            self.assertTrue(result["bow_grip_hand"]["excludes_original_bow_pixels"])
            hand_layer = next(layer for layer in character["layers"] if layer["role"] == "left_hand")
            self.assertEqual(hand_layer["src"], "bow-grip-hand.png")
            with Image.open(root / hand_layer["src"]) as hand_asset:
                hand_rgba = hand_asset.convert("RGBA")
                x0, y0, _x1, _y1 = result["bow_grip_hand"]["bbox"]
                self.assertEqual(hand_rgba.getpixel((26 - x0, 29 - y0))[3], 0,
                    "the bright bow hair must not be baked into the hand overlay")



    def test_recovers_source_bow_hair_into_the_same_animated_prop(self):
        import tempfile
        from pathlib import Path
        from PIL import ImageDraw

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
            draw = ImageDraw.Draw(source)
            # A dark bow shaft already exists in the extracted prop.
            draw.line((34, 230, 214, 20), fill=(92, 52, 30, 255), width=4)
            # The pale hair strand is source-baked and runs parallel, 5 px away.
            draw.line((39, 230, 219, 20), fill=(224, 224, 220, 255), width=2)
            # A separate bright spot near the bow corridor must not be selected.
            draw.rectangle((70, 130, 72, 132), fill=(230, 230, 230, 255))

            x, y, width, height = 28, 10, 195, 235
            prop = source.crop((x, y, x + width, y + height))
            prop_pixels = np.asarray(prop, dtype=np.uint8).copy()
            # Keep only the dark shaft in the currently extracted sprite.
            shaft = (
                (prop_pixels[:, :, 3] > 12)
                & (prop_pixels[:, :, 0] < 150)
                & (prop_pixels[:, :, 1] < 130)
            )
            prop_pixels[~shaft, 3] = 0
            Image.fromarray(prop_pixels, mode="RGBA").save(root / "prop-bow.webp", format="WEBP", quality=98)

            bow_mask = np.zeros((256, 256), dtype=np.uint8)
            bow_mask[y:y + height, x:x + width] = np.asarray(
                Image.open(root / "prop-bow.webp").convert("RGBA").getchannel("A"),
                dtype=np.uint8,
            )
            report, updated_mask = _restore_bow_hair_in_prop_asset(
                source,
                root,
                {"src": "prop-bow.webp", "x": x, "y": y},
                bow_mask,
            )

            with Image.open(root / report["src"]) as opened:
                result = np.asarray(opened.convert("RGBA"), dtype=np.uint8)
            hair_added = int(np.count_nonzero(
                (result[:, :, 3] > 12) & (prop_pixels[:, :, 3] <= 12)
            ))
            self.assertEqual(report["method"], "largest_neutral_source_component_recovered_into_animated_bow")
            self.assertGreater(report["pixels_added"], 250)
            self.assertEqual(report["selected_component_count"], 1)
            self.assertTrue(report["shared_bow_transform"])
            self.assertGreater(hair_added, 250)
            self.assertGreater(int((updated_mask > 12).sum()), int((bow_mask > 12).sum()))


    def test_canvas_head_mask_combines_source_aligned_head_and_face_alpha(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            head = np.zeros((40, 40, 4), dtype=np.uint8)
            head[2:27, 2:27] = (30, 40, 50, 255)
            face = np.zeros((30, 30, 4), dtype=np.uint8)
            face[5:20, 5:20] = (180, 120, 90, 255)
            Image.fromarray(head, mode="RGBA").save(root / "head.png")
            Image.fromarray(face, mode="RGBA").save(root / "face.png")

            mask = _canvas_alpha_mask_for_layers(
                root,
                [
                    {"role": "head", "src": "head.png", "x": 4, "y": 3},
                    {"role": "face", "src": "face.png", "x": 28, "y": 28},
                    {"role": "torso", "src": "head.png", "x": 0, "y": 0},
                ],
                canvas_width=72,
                canvas_height=72,
                roles=("head", "face"),
            )

            self.assertEqual(mask.shape, (72, 72))
            self.assertTrue(mask[5, 6])
            self.assertTrue(mask[34, 34])
            self.assertFalse(mask[2, 2])
            self.assertFalse(mask[60, 60])
            self.assertEqual(int(np.count_nonzero(mask)), 850)

    def test_finger_sprites_are_clipped_to_the_source_aligned_skin_hand(self):
        import json
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pixels = np.zeros((64, 64, 4), dtype=np.uint8)
            pixels[15:25, 15:25] = (190, 128, 91, 255)
            # A bright prop/edge fragment intrudes into the authored finger polygon.
            pixels[15:25, 25:28] = (225, 35, 40, 255)
            source = Image.fromarray(pixels, mode="RGBA")

            hand_image = source.crop((10, 10, 30, 30)).convert("RGBA")
            hand_alpha = np.zeros((20, 20), dtype=np.uint8)
            hand_alpha[5:15, 5:15] = 255
            hand_image.putalpha(Image.fromarray(hand_alpha, mode="L"))
            hand_image.save(root / "right-hand.png")

            manifest = {
                "schema_version": 1,
                "canvas": {"width": 64, "height": 64},
                "side": "right",
                "fingers": {
                    "index": {
                        "polygon": [[14, 14], [28, 14], [28, 27], [14, 27]],
                        "pivot": [24, 24],
                        "joints": {
                            "pip": [21, 20],
                            "dip": [19, 17],
                            "tip": [18, 14]
                        }
                    }
                }
            }
            manifest_path = root / "finger-regions.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            character = {
                "layers": [{
                    "id": "right_hand", "role": "right_hand", "src": "right-hand.png",
                    "x": 10, "y": 10, "width": 20, "height": 20,
                    "pivot_x": .5, "pivot_y": .5
                }]
            }

            layers, joints, areas, quality = _prepare_fingers(
                source, root, character, manifest_path
            )
            self.assertEqual(
                {layer["role"] for layer in layers},
                {"finger_index", "finger_index_middle", "finger_index_tip"},
            )
            for joint in ("right_index_base", "right_index_pip", "right_index_dip"):
                self.assertIn(joint, joints)
            self.assertEqual(areas["finger_index"], 100)
            self.assertGreaterEqual(quality["minimum_segment_pixels"], 12)
            self.assertGreaterEqual(quality["minimum_joint_overlap_pixels"], 12)
            self.assertEqual(quality["segments_per_chain"], {"index": 3})
            self.assertLessEqual(quality["palm_components_after_cleanup"], 1)
            total_segments = 0
            for layer in layers:
                with Image.open(root / layer["src"]) as opened:
                    finger = np.asarray(opened.convert("RGBA"), dtype=np.uint8)
                    # The red prop pixels inside the polygon are never part of a phalanx.
                    self.assertEqual(int(finger[:, :, 3][finger[:, :, 0] > 210].sum()), 0)
                    self.assertGreater(int(np.count_nonzero(finger[:, :, 3])), 12)
                    total_segments += int(np.count_nonzero(finger[:, :, 3]))
            self.assertGreaterEqual(
                total_segments, 100,
                "overlapping phalanx seams must preserve the full source finger silhouette",
            )

            with Image.open(root / "right-hand.png") as opened:
                palm_alpha = np.asarray(opened.convert("RGBA").getchannel("A"), dtype=np.uint8)
                self.assertEqual(int(palm_alpha[5, 5]), 0,
                    "only parent-hand pixels assigned to the finger are removed from the palm")

    def test_torso_backplate_expands_to_full_violin_mask_and_preserves_pivot(self):
        import tempfile
        from pathlib import Path

        source_pixels = np.full((80, 100, 4), (42, 58, 71, 255), dtype=np.uint8)
        source_pixels[18:42, 28:78, :3] = (160, 92, 48)
        source = Image.fromarray(source_pixels, mode="RGBA")

        torso_pixels = source.crop((10, 10, 30, 30)).convert("RGBA")
        torso_pixels.putalpha(Image.new("L", torso_pixels.size, 255))
        character = {"layers": [{
            "id": "torso", "role": "torso", "src": "torso.png",
            "x": 10, "y": 10, "width": 20, "height": 20,
            "pivot_x": 0.5, "pivot_y": 0.5, "z_index": 10,
        }]}
        violin = np.zeros((80, 100), dtype=np.uint8)
        violin[18:42, 28:78] = 255
        violin[24, 46] = 0  # one-pixel source-alpha pinhole to be closed
        bow = np.zeros_like(violin)
        bow[18:42, 50:52] = 255
        moving = np.zeros((80, 100), dtype=bool)
        moving[18:42, 56:59] = True

        with tempfile.TemporaryDirectory() as folder:
            torso_pixels.save(Path(folder) / "torso.png")
            report = _extend_torso_layer_with_violin_backplate(
                source,
                Path(folder),
                character,
                {"violin": violin, "bow": bow},
                moving_mask=moving,
            )
            layer = character["layers"][0]
            with Image.open(Path(folder) / layer["src"]) as opened:
                extended = np.asarray(opened.convert("RGBA"), dtype=np.uint8)

        self.assertEqual(report["method"], "source_aligned_full_violin_underlay_in_extended_torso_plate")
        self.assertGreater(report["pixels_added"], 400)
        self.assertGreater(report["violin_backplate_pixels"], 400)
        self.assertGreater(report["bow_pixels_excluded"], 0)
        self.assertGreater(report["moving_part_pixels_excluded"], 0)
        self.assertEqual(report["alpha_pinholes_closed"], 1)
        self.assertTrue(report["torso_pivot_preserved"])
        self.assertEqual(layer["x"], 10)
        self.assertEqual(layer["y"], 10)
        self.assertGreater(layer["width"], 20)
        self.assertEqual(int(extended[15, 15, 3]), 255,
            "the original torso plate must remain intact")
        # Source violin pixels are added in the extended crop; bow and moving
        # pixels are excluded so the backplate cannot create stationary ghosts.
        self.assertEqual(tuple(extended[15, 35, :3]), (160, 92, 48))
        self.assertEqual(int(extended[15, 40, 3]), 0)
        self.assertEqual(int(extended[15, 46, 3]), 0)

    def test_removes_embedded_violin_and_bow_from_static_torso_and_head_plates(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source_size = (64, 64)
            torso = np.full((32, 36, 4), (34, 42, 48, 255), dtype=np.uint8)
            head = np.full((24, 24, 4), (170, 120, 92, 255), dtype=np.uint8)
            Image.fromarray(torso, mode="RGBA").save(root / "torso.png")
            Image.fromarray(head, mode="RGBA").save(root / "head.png")

            character = {
                "layers": [
                    {"role": "torso", "src": "torso.png", "x": 10, "y": 20},
                    {"role": "head", "src": "head.png", "x": 30, "y": 0},
                ]
            }
            violin = np.zeros(source_size, dtype=bool)
            bow = np.zeros(source_size, dtype=bool)
            violin[26:36, 20:34] = True
            bow[8:32, 25:28] = True
            bow[8:32, 37:40] = True

            report = _remove_embedded_props_from_static_layers(
                root,
                character,
                {"violin": violin, "bow": bow},
            )

            with Image.open(root / "torso.png") as opened:
                torso_after = np.asarray(opened.convert("RGBA"), dtype=np.uint8)
            with Image.open(root / "head.png") as opened:
                head_after = np.asarray(opened.convert("RGBA"), dtype=np.uint8)

            self.assertEqual(report["layers"]["torso"]["violin_pixels_removed"], 0)
            self.assertGreater(
                report["layers"]["torso"]["violin_backplate_pixels_preserved"], 50
            )
            self.assertGreater(report["layers"]["torso"]["bow_pixels_removed"], 10)
            self.assertGreater(report["layers"]["head"]["bow_pixels_removed"], 10)
            self.assertGreater(report["total_pixels_removed"], 50)
            self.assertEqual(int(torso_after[5, 5, 3]), 255,
                "unrelated torso pixels must remain opaque")
            self.assertEqual(int(head_after[2, 2, 3]), 255,
                "unrelated head pixels must remain opaque")
            self.assertEqual(int(torso_after[8, 12, 3]), 255,
                "source violin pixels must remain as the clean torso-mounted backplate")
            self.assertEqual(int(torso_after[12, 16, 3]), 0,
                "source bow pixels must be cleared from the static torso plate")
            self.assertEqual(int(head_after[12, 8, 3]), 0,
                "source bow pixels must be cleared from the static head plate")

    def test_integrated_torso_backplate_clears_bow_shaft_and_hair_from_static_layer(self):
        import cv2
        import tempfile
        from pathlib import Path

        # Model the wooden stick and the pale horsehair as two parallel parts
        # of one prop mask. Both must be removed from the torso underlay after
        # the violin backplate has been extended.
        source_pixels = np.full((100, 120, 4), (42, 58, 71, 255), dtype=np.uint8)
        bow = np.zeros((100, 120), dtype=np.uint8)
        cv2.line(bow, (14, 86), (92, 14), 255, 3)  # wooden shaft
        cv2.line(bow, (18, 89), (96, 17), 255, 2)  # horsehair strand
        violin = np.zeros_like(bow)
        violin[20:76, 20:108] = 255
        moving = np.zeros_like(bow, dtype=bool)
        source = Image.fromarray(source_pixels, mode="RGBA")
        torso = source.crop((10, 10, 90, 90))

        character = {"layers": [{
            "id": "torso", "role": "torso", "src": "torso.png",
            "x": 10, "y": 10, "width": 80, "height": 80,
            "pivot_x": 0.5, "pivot_y": 0.5, "z_index": 10,
        }]}

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            torso.save(root / "torso.png")
            extension = _extend_torso_layer_with_violin_backplate(
                source,
                root,
                character,
                {"violin": violin, "bow": bow},
                moving_mask=moving,
            )
            cleanup = _remove_embedded_props_from_static_layers(
                root,
                character,
                {"violin": violin, "bow": bow},
            )

            layer = character["layers"][0]
            with Image.open(root / layer["src"]) as opened:
                local_alpha = np.asarray(
                    opened.convert("RGBA").getchannel("A"), dtype=np.uint8
                )
            full_alpha = np.zeros((100, 120), dtype=np.uint8)
            x, y = int(layer["x"]), int(layer["y"])
            height, width = local_alpha.shape
            full_alpha[y:y + height, x:x + width] = local_alpha

        expanded_bow = cv2.dilate(
            bow,
            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)),
            iterations=1,
        ) > 0
        self.assertGreater(extension["violin_backplate_pixels"], 1000)
        self.assertGreater(cleanup["layers"]["torso"]["bow_pixels_removed"], 0)
        self.assertEqual(
            int(np.count_nonzero(full_alpha[expanded_bow])),
            0,
            "neither the bow shaft nor its hair may remain in the static torso underlay",
        )
        self.assertGreater(
            int(np.count_nonzero(full_alpha)),
            1000,
            "the cleanup must preserve the torso and source-faithful violin underlay",
        )

    def test_source_aligned_manifest_extracts_twelve_independent_limb_layers(self):
        import json
        import tempfile
        from pathlib import Path

        asset_root = (
            Path(__file__).resolve().parents[1]
            / "assets" / "characters" / "violin-prince-performance"
        )
        source_path = asset_root / "master-character-performance.webp"
        manifest_path = asset_root / "performance-regions.json"
        prop_manifest = json.loads(
            (asset_root / "instrument-props.json").read_text(encoding="utf-8")
        )
        with Image.open(source_path) as opened:
            source = opened.convert("RGBA")

        prop_masks = {}
        for name, specification in prop_manifest["props"].items():
            with Image.open(asset_root / specification["src"]) as opened:
                prop_alpha = np.asarray(opened.convert("RGBA").getchannel("A"), dtype=np.uint8)
            canvas = np.zeros((source.height, source.width), dtype=np.uint8)
            x, y = int(specification["x"]), int(specification["y"])
            canvas[y:y + prop_alpha.shape[0], x:x + prop_alpha.shape[1]] = prop_alpha
            prop_masks[name] = canvas

        with tempfile.TemporaryDirectory() as folder:
            layers, joints, report, moving = _authored_performance_layers(
                source,
                Path(folder),
                regions_manifest_path=manifest_path,
                prop_masks=prop_masks,
            )
            self.assertEqual(len(layers), 12)
            self.assertEqual(report["independent_layer_count"], 12)
            self.assertEqual(set(report["parts"]), {
                "left_upper_arm", "left_forearm", "left_hand",
                "right_upper_arm", "right_forearm", "right_hand",
                "left_thigh", "left_calf", "left_foot",
                "right_thigh", "right_calf", "right_foot",
            })
            self.assertEqual(len(joints), 12)
            self.assertGreater(int(moving.sum()), 30000)
            # The original left sleeve has a source-faithful lower cuff beneath
            # the old polygon boundary. Those pixels must belong to the moving
            # forearm, not remain as a stationary ghost in the segmented base.
            self.assertTrue(moving[280, 50], "left forearm must own the lower sleeve cuff")
            self.assertTrue(moving[285, 90], "left forearm must own the feathered cuff edge")
            _build_segmented_source_base(
                source,
                Path(folder),
                bow_canvas_alpha=prop_masks["bow"],
                violin_canvas_alpha=prop_masks["violin"],
                moving_mask=moving,
            )
            with Image.open(Path(folder) / "performance-segmented-base.png") as base_image:
                base_alpha = np.asarray(base_image.convert("RGBA").getchannel("A"), dtype=np.uint8)
            self.assertEqual(int(base_alpha[280, 50]), 0,
                "the original lower cuff must not remain beneath the moving forearm")
            self.assertEqual(int(base_alpha[285, 90]), 0,
                "the semi-transparent sleeve edge must not remain as a duplicate")
            self.assertLessEqual(max(report["joint_overlap_pixels"].values()), 900)
            # Arm joints need enough shared source pixels to remain sealed during articulation,
            # while the global ceiling prevents oversized duplicated limb fragments.
            self.assertGreaterEqual(report["joint_overlap_pixels"]["left_elbow"], 650)
            self.assertGreaterEqual(report["joint_overlap_pixels"]["right_elbow"], 150)
            self.assertGreaterEqual(report["joint_overlap_pixels"]["left_wrist"], 200)
            self.assertGreaterEqual(report["joint_overlap_pixels"]["right_wrist"], 230)
            self.assertGreaterEqual(report["joint_overlap_pixels"]["right_knee"], 700)
            self.assertLessEqual(report["joint_overlap_pixels"]["left_ankle"], 200)
            self.assertLessEqual(report["joint_overlap_pixels"]["right_ankle"], 200)
            self.assertGreater(report["parts"]["left_hand"]["pixel_area"], 500)
            self.assertGreater(report["parts"]["right_hand"]["pixel_area"], 700)
            self.assertTrue(all((Path(folder) / layer["src"]).is_file() for layer in layers))

    def test_skin_mask_rejects_violin_wood_inside_hand_region(self):
        pixels = np.full((40, 60, 4), (30, 30, 30, 255), dtype=np.uint8)
        pixels[8:25, 5:22, :3] = (173, 121, 88)   # illustrated hand skin
        pixels[8:25, 34:51, :3] = (182, 98, 38)   # warm violin varnish
        image = Image.fromarray(pixels, mode="RGBA")
        allowed = np.zeros((40, 60), dtype=bool)
        allowed[2:31, 2:55] = True
        mask = _skin_material_mask(
            image,
            allowed,
            thresholds={
                "red_min": 120, "red_max": 240, "green_min": 70, "blue_min": 55,
                "red_minus_green_min": 20, "green_minus_blue_min": 10,
                "red_minus_blue_min": 35,
            },
        )
        self.assertTrue(mask[15, 14], "skin pixels must remain in the source-derived hand")
        self.assertFalse(mask[15, 43], "low-blue violin wood must not be classified as a finger")

    def test_restores_missing_fingerboard_alpha_under_fretting_hand(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            canvas = Image.new("RGBA", (64, 48), (32, 42, 50, 0))
            canvas_pixels = np.asarray(canvas, dtype=np.uint8).copy()
            # A source-aligned fingerboard strip with the original hand drawn
            # over it. The violin prop below deliberately has an alpha hole
            # at that same location, reproducing the preview defect.
            canvas_pixels[15:23, 17:38] = (112, 62, 34, 255)
            canvas_pixels[18:23, 22:34] = (188, 126, 91, 255)
            canvas = Image.fromarray(canvas_pixels, mode="RGBA")
            hand = Image.new("RGBA", (15, 15), (188, 126, 91, 0))
            hand_pixels = np.asarray(hand, dtype=np.uint8).copy()
            hand_pixels[0:8, 0:12, 3] = 255
            hand = Image.fromarray(hand_pixels, mode="RGBA")
            hand.save(root / "right_hand.png")

            prop = canvas.crop((12, 10, 42, 30)).convert("RGBA")
            prop_pixels = np.asarray(prop, dtype=np.uint8).copy()
            original_alpha = prop_pixels[:, :, 3].copy()
            prop_pixels[8:13, 10:22, 3] = 0
            prop = Image.fromarray(prop_pixels, mode="RGBA")
            prop.save(root / "prop-violin.webp", format="WEBP", lossless=True)

            violin_canvas_alpha = np.zeros((48, 64), dtype=np.uint8)
            violin_canvas_alpha[10:30, 12:42] = np.asarray(
                prop.getchannel("A"), dtype=np.uint8
            )
            report = _reconstruct_violin_fingerboard_backplate(
                canvas,
                root,
                violin_specification={
                    "src": "violin-prop.webp", "x": 12, "y": 10,
                    "hand_backplate_polygon": [
                        [5, 5], [25, 7], [27, 14], [5, 12]
                    ],
                },
                hand_layer={
                    "src": "right_hand.png",
                    "x": 22, "y": 18,
                    "width": 15, "height": 15,
                },
                violin_canvas_alpha=violin_canvas_alpha,
                dilation_radius=0,
                inpaint_radius=6,
            )
            with Image.open(root / "prop-violin.webp") as opened:
                result = np.asarray(opened.convert("RGBA"), dtype=np.uint8)

            self.assertEqual(
                report["method"],
                "source_aligned_fingerboard_backplate_rgb_reconstruction",
            )
            self.assertGreater(report["backplate_pixels_added"], 40)
            self.assertGreater(report["hand_hole_pixels_filled"], 20)
            self.assertTrue(report["prop_alpha_extended"])
            self.assertTrue(report["parent_prop_mask_updated"])
            self.assertGreater(int(result[10, 15, 3]), 12,
                "the missing fingerboard plate must become opaque beneath the fretting hand")
            self.assertLess(int(result[10, 15, 0]), 170,
                "source skin colour must be reconstructed as adjacent instrument texture")
            self.assertGreater(
                int(violin_canvas_alpha[20, 27]), 12,
                "the parent cut mask must include the restored fingerboard pixels",
            )

    def test_edge_matte_rgb_repair_preserves_alpha_and_protected_props(self):
        pixels = np.zeros((32, 32, 4), dtype=np.uint8)
        pixels[:, :, :3] = (232, 234, 236)  # transparent pixels retain a pale source matte
        pixels[8:25, 8:25] = (34, 40, 43, 255)

        # Matte-contaminated edge pixels: fully opaque and partially antialiased.
        pixels[14, 7] = (184, 184, 182, 255)
        pixels[15, 7] = (162, 163, 161, 153)
        # A genuine warm skin edge and a protected pale prop edge must remain unchanged.
        pixels[16, 7] = (190, 126, 91, 255)
        pixels[22, 7] = (238, 232, 218, 255)

        source = Image.fromarray(pixels, mode="RGBA")
        protected = np.zeros((32, 32), dtype=bool)
        protected[22, 7] = True
        cleaned, report = _decontaminate_edge_matte_rgb(
            source,
            protected_masks=(protected,),
        )
        result = np.asarray(cleaned, dtype=np.uint8)

        self.assertEqual(report["method"], "distance_aware_neutral_matte_decontamination")
        self.assertGreater(report["pixels_recoloured"], 0)
        self.assertLess(int(result[14, 7, :3].mean()), 100,
            "neutral matte colour should be replaced by adjacent interior colour")
        self.assertLess(int(result[15, 7, :3].mean()), 100,
            "semi-transparent fringe RGB should also be decontaminated")
        self.assertEqual(tuple(result[16, 7]), (190, 126, 91, 255),
            "warm skin edge colour must not be changed")
        self.assertEqual(tuple(result[22, 7]), (238, 232, 218, 255),
            "known prop highlight must remain unchanged")
        np.testing.assert_array_equal(result[:, :, 3], pixels[:, :, 3])
        self.assertTrue(report["source_alpha_preserved"])
        self.assertTrue(report["source_silhouette_geometry_preserved"])


    def test_removes_multi_pixel_neutral_halo_without_erasing_interior_highlights(self):
        pixels = np.zeros((40, 40, 4), dtype=np.uint8)
        pixels[:, :, :3] = (232, 234, 236)
        pixels[8:32, 8:32] = (34, 40, 43, 255)

        # A three-pixel pale fringe runs along the top silhouette boundary.
        pixels[8:11, 13:27] = (190, 190, 190, 255)
        # This genuine bright detail is well inside the silhouette.
        pixels[17, 17] = (248, 248, 248, 255)
        # A known prop highlight on the boundary must remain untouched.
        pixels[8, 20] = (238, 232, 218, 255)

        source = Image.fromarray(pixels, mode="RGBA")
        protected = np.zeros((40, 40), dtype=bool)
        protected[8, 20] = True
        cleaned, report = _decontaminate_edge_matte_rgb(
            source,
            protected_masks=(protected,),
        )
        result = np.asarray(cleaned, dtype=np.uint8)

        self.assertEqual(report["method"], "distance_aware_neutral_matte_decontamination")
        self.assertGreater(report["pixels_recoloured"], 10)
        self.assertLess(int(result[8, 16, :3].mean()), 90)
        self.assertLess(int(result[9, 16, :3].mean()), 90)
        self.assertLess(int(result[10, 16, :3].mean()), 90)
        self.assertEqual(tuple(result[17, 17]), (248, 248, 248, 255))
        self.assertEqual(tuple(result[8, 20]), (238, 232, 218, 255))
        np.testing.assert_array_equal(result[:, :, 3], pixels[:, :, 3])
        self.assertTrue(report["source_alpha_preserved"])
        self.assertTrue(report["source_silhouette_geometry_preserved"])
        self.assertTrue(report["interior_highlights_preserved"])



    def test_head_expression_sequence_stays_calm_with_only_an_occasional_blink(self):
        expected = ["speaking_closed", "speaking_closed", "blink_closed", "speaking_closed"]
        self.assertEqual(
            _build_head_expression_sequence({
                "note_events": [
                    {"time": 0.0, "note": 60, "velocity": 72, "duration_seconds": 0.3},
                    {"time": 0.7, "note": 61, "velocity": 55, "duration_seconds": 0.25},
                    {"time": 1.5, "note": 72, "velocity": 90, "duration_seconds": 0.3},
                    {"time": 2.2, "note": 74, "velocity": 80, "duration_seconds": 1.0},
                ]
            }),
            expected,
        )
        self.assertEqual(
            _build_head_expression_sequence({"note_events": []}),
            expected,
        )
        self.assertEqual(
            _build_head_expression_sequence({
                "note_events": [
                    {"time": 0.0, "note": 64, "velocity": 110, "duration_seconds": 0.2},
                    {"time": 0.5, "note": 65, "velocity": 100, "duration_seconds": 0.2},
                ]
            }),
            expected,
        )

    def test_preview_music_sync_uses_explicit_tempo_grid_when_no_audio_is_attached(self):
        timing = _build_preview_music_sync(8, bpm=100)
        self.assertEqual(timing["status"], "preview_grid")
        self.assertEqual(timing["source"], "preview_tempo_grid_no_audio_asset")
        self.assertFalse(timing["audio_attached"])
        self.assertEqual(timing["bpm"], 100)
        self.assertAlmostEqual(timing["beat_times"][0], 0.0)
        self.assertAlmostEqual(timing["beat_times"][1], 0.6)
        self.assertEqual(timing["downbeats"], timing["beat_times"][::4])
        self.assertGreater(len(timing["onsets"]), 0)

    def test_preview_music_sync_validates_sampled_violin_audio_against_note_event_map(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as folder:
            audio_path = Path(folder) / "sampled-violin.wav"
            audio_path.write_bytes(b"mock audio payload")
            music_map = {
                "audio_source": "sampled_violin_cc0",
                "license": "CC0-1.0",
                "attribution": "Versilian Studios",
                "duration_seconds": 24.0,
                "bpm": 80.0,
                "beat_times": [round(index * 0.75, 4) for index in range(32)],
                "downbeats": [round(index * 0.75, 4) for index in range(0, 32, 4)],
                "onsets": [0.0, 1.5, 3.0, 4.5, 6.0, 7.5, 9.0],
                "note_events": [
                    {"time": 0.0, "note": 62, "velocity": 60, "duration_seconds": 1.5},
                    {"time": 1.5, "note": 65, "velocity": 58, "duration_seconds": 0.75},
                    {"time": 3.0, "note": 67, "velocity": 64, "duration_seconds": 0.75},
                    {"time": 4.5, "note": 69, "velocity": 72, "duration_seconds": 1.5},
                    {"time": 6.0, "note": 72, "velocity": 78, "duration_seconds": 0.75},
                    {"time": 7.5, "note": 70, "velocity": 66, "duration_seconds": 0.75},
                    {"time": 9.0, "note": 69, "velocity": 70, "duration_seconds": 1.5},
                ],
            }
            verified_analysis = {
                "status": "metadata_verified",
                "source": "declared_bpm_and_arrangement_event_map",
                "decode_backend": "soundfile",
                "duration_seconds": 24.0,
                "bpm": 80.0,
                "confidence": 1.0,
                "beat_times": music_map["beat_times"],
                "downbeats": music_map["downbeats"],
                "onsets": music_map["onsets"],
            }
            with patch("audio_analysis.analyse_audio_file", return_value=verified_analysis) as analyse:
                timing = _build_preview_music_sync(
                    8, audio_path=audio_path, music_map=music_map
                )

            analyse.assert_called_once_with(
                audio_path,
                known_bpm=80.0,
                known_beat_times=music_map["beat_times"],
                known_downbeats=music_map["downbeats"],
                known_onsets=music_map["onsets"],
            )
            self.assertEqual(timing["status"], "metadata_verified")
            self.assertEqual(timing["source"], "sampled_violin_cc0")
            self.assertTrue(timing["audio_attached"])
            self.assertEqual(timing["audio_license"], "CC0-1.0")
            self.assertEqual(timing["event_map_source"], "sampled_violin_arrangement_note_events")
            self.assertEqual(timing["bpm"], 80.0)
            self.assertEqual(timing["beat_times"], music_map["beat_times"][:11])
            self.assertEqual(timing["downbeats"], [0.0, 3.0, 6.0])
            self.assertEqual(timing["onsets"], music_map["onsets"][:6])
            self.assertEqual(timing["decode_backend"], "soundfile")
            self.assertEqual(len(timing["note_events"]), 6)
            self.assertEqual(timing["note_events"][0]["note"], 62)
            self.assertEqual(timing["note_events"][-1]["time"], 7.5)

    def test_source_motion_backplate_preserves_joint_seams_without_limb_corridors(self):
        import tempfile
        from pathlib import Path
        from PIL import ImageDraw

        source = Image.new("RGBA", (120, 180), (0, 0, 0, 0))
        draw = ImageDraw.Draw(source)
        for start, end in [
            ((60, 34), (34, 66)), ((34, 66), (25, 88)),
            ((60, 34), (86, 66)), ((86, 66), (96, 88)),
            ((47, 100), (43, 137)), ((43, 137), (39, 164)),
            ((73, 100), (77, 137)), ((77, 137), (82, 164)),
            ((47, 100), (73, 100)),
        ]:
            draw.line((start, end), fill=(24, 30, 38, 255), width=22)
        # The source contains a solid torso. It belongs to the animated torso
        # sprite and must never be copied into the static seam-support plate.
        draw.rectangle((40, 94, 80, 118), fill=(24, 30, 38, 255))
        draw.ellipse((108, 4, 112, 8), fill=(200, 20, 20, 255))
        joints = {
            "neck": {"x": 0.5, "y": 0.18},
            "left_shoulder": {"x": 0.5, "y": 0.19},
            "left_elbow": {"x": 0.2833, "y": 0.3667},
            "left_wrist": {"x": 0.2083, "y": 0.4889},
            "right_shoulder": {"x": 0.5, "y": 0.19},
            "right_elbow": {"x": 0.7167, "y": 0.3667},
            "right_wrist": {"x": 0.8, "y": 0.4889},
            "left_hip": {"x": 0.3917, "y": 0.5556},
            "left_knee": {"x": 0.3583, "y": 0.7611},
            "left_ankle": {"x": 0.325, "y": 0.9111},
            "right_hip": {"x": 0.6083, "y": 0.5556},
            "right_knee": {"x": 0.6417, "y": 0.7611},
            "right_ankle": {"x": 0.6833, "y": 0.9111},
        }
        with tempfile.TemporaryDirectory() as folder:
            layer, report = _build_source_motion_backplate(source, Path(folder), joints)
            with Image.open(Path(folder) / layer["src"]) as opened:
                underlay = np.asarray(opened.convert("RGBA"), dtype=np.uint8)

        original = np.asarray(source, dtype=np.uint8)
        visible = underlay[:, :, 3] > 0
        self.assertEqual(layer["role"], "source_motion_backplate")
        self.assertEqual(layer["z_index"], 2)
        self.assertEqual(report["bone_corridor_count"], 0)
        self.assertTrue(report["limb_corridors_excluded"])
        self.assertEqual(report["joint_coverage_count"], 12)
        self.assertGreater(report["source_pixels_preserved"], 300)
        # Small source-pixel islands remain at real anatomical pivots.
        self.assertTrue(bool(visible[66, 34]))
        self.assertTrue(bool(visible[137, 43]))
        self.assertFalse(bool(visible[110, 60]), "The torso must not be duplicated in the static backplate.")
        self.assertFalse(bool(visible[105, 60]), "The static backplate must contain no second torso.")
        # Mid-sections of the original limbs must not survive under the rig.
        for y, x in [
            (50, 47), (77, 29), (50, 73), (77, 91),
            (118, 45), (150, 41), (118, 75), (150, 79),
        ]:
            self.assertFalse(bool(visible[y, x]), f"Unexpected static limb overlay at {(x, y)}")
        self.assertFalse(bool(visible[6, 110]))
        np.testing.assert_array_equal(underlay[visible, :3], original[visible, :3])
        self.assertTrue(np.all(underlay[:, :, 3] <= original[:, :, 3]))

    def test_source_motion_backplate_excludes_moving_pixels_and_animated_bow(self):
        import tempfile
        from pathlib import Path

        source = Image.new("RGBA", (80, 100), (35, 40, 48, 255))
        joints = {
            "neck": {"x": 0.5, "y": 0.18},
            "left_shoulder": {"x": 0.4, "y": 0.25},
            "left_elbow": {"x": 0.3, "y": 0.4},
            "left_wrist": {"x": 0.2, "y": 0.5},
            "right_shoulder": {"x": 0.6, "y": 0.25},
            "right_elbow": {"x": 0.7, "y": 0.4},
            "right_wrist": {"x": 0.8, "y": 0.5},
            "left_hip": {"x": 0.4, "y": 0.6},
            "left_knee": {"x": 0.38, "y": 0.78},
            "left_ankle": {"x": 0.35, "y": 0.92},
            "right_hip": {"x": 0.6, "y": 0.6},
            "right_knee": {"x": 0.62, "y": 0.78},
            "right_ankle": {"x": 0.65, "y": 0.92},
        }
        moving = np.zeros((100, 80), dtype=bool)
        moving[35:48, 20:34] = True
        bow = np.zeros((100, 80), dtype=np.uint8)
        bow[15:70, 48:51] = 255

        with tempfile.TemporaryDirectory() as folder:
            layer, report = _build_source_motion_backplate(
                source, Path(folder), joints,
                moving_mask=moving,
                excluded_canvas_alpha=bow,
            )
            with Image.open(Path(folder) / layer["src"]) as opened:
                underlay = np.asarray(opened.convert("RGBA"), dtype=np.uint8)

        visible = underlay[:, :, 3] > 0
        self.assertFalse(bool(visible[moving].any()))
        self.assertFalse(bool(visible[bow > 12].any()))
        self.assertEqual(report["moving_source_pixels_excluded"], int(moving.sum()))
        self.assertEqual(report["prop_source_pixels_excluded"], int((bow > 12).sum()))

    def test_segmented_source_base_cuts_moving_head_and_bow_source_pixels(self):
        import tempfile
        from pathlib import Path

        source = Image.new("RGBA", (80, 80), (42, 48, 55, 255))
        pixels = np.asarray(source, dtype=np.uint8).copy()
        pixels[12:68, 12:68, :3] = (30, 35, 40)
        pixels[12:68, 12:68, 3] = 255
        pixels[10:24, 10:24, :3] = (214, 168, 132)
        source = Image.fromarray(pixels, mode="RGBA")
        original = np.asarray(source, dtype=np.uint8)
        moving = np.zeros((80, 80), dtype=bool)
        moving[22:62, 20:40] = True
        head = np.zeros((80, 80), dtype=np.uint8)
        head[10:24, 10:24] = 255
        bow = np.zeros((80, 80), dtype=np.uint8)
        bow[18:58, 38:41] = 255
        violin = np.zeros((80, 80), dtype=np.uint8)
        violin[28:50, 48:63] = 255

        with tempfile.TemporaryDirectory() as folder:
            report = _build_segmented_source_base(
                source,
                Path(folder),
                bow_canvas_alpha=bow,
                violin_canvas_alpha=violin,
                moving_mask=moving,
                head_canvas_alpha=head,
            )
            with Image.open(Path(folder) / report["src"]) as opened:
                output = np.asarray(opened.convert("RGBA"), dtype=np.uint8)

        cut = (moving | (bow > 12) | (head > 12)) & (original[:, :, 3] > 12)
        self.assertEqual(report["mode"], "segmented_source_body")
        self.assertLess(report["z_index"], 4)
        self.assertGreaterEqual(report["pixels_cut_from_source"], 500)
        self.assertTrue(np.all(output[cut, 3] == 0),
            "Moving body, head and bow source pixels must be completely erased from the underlay.")
        np.testing.assert_array_equal(output[~cut], original[~cut])
        safe_violin = (violin > 12) & ~cut & (original[:, :, 3] > 12)
        np.testing.assert_array_equal(output[safe_violin], original[safe_violin])
        self.assertEqual(report["violin_pixels_reconstructed"], 0)
        self.assertTrue(report["violin_source_underlay_preserved"])
        self.assertGreater(report["violin_source_pixels_preserved"], 100)
        self.assertEqual(report["bow_pixels_reconstructed"], 0)
        self.assertEqual(report["head_pixels_reconstructed"], 0)
        self.assertEqual(report["head_backplate_pixels_preserved"], 0)
        self.assertFalse(report["head_source_backplate_preserved"])
        self.assertTrue(report["head_plate_replacement_enabled"])
        self.assertEqual(report["head_cutout_method"], "source_aligned_head_cutout_no_original_underlay")
        self.assertEqual(report["cutout_mask_dilation_px"], 0)
        self.assertEqual(report["cutout_boundary_method"], "exact_source_aligned_alpha_union")
        self.assertGreater(report["expanded_halo_pixels_excluded"], 0)
        self.assertEqual(report["inpaint"], "none_alpha_cutout_only")
        self.assertEqual(
            report["underpaint_quality"],
            "source_aligned_static_remainder_transparent_moving_head_bow_cutouts",
        )
        self.assertTrue(report["source_alpha_preserved"])
        self.assertTrue(report["source_pixels_outside_cut_mask_preserved"])

    def test_segmented_source_base_never_reconstructs_moving_cutouts_from_transparent_matte(self):
        import tempfile
        from pathlib import Path

        pixels = np.full((64, 64, 4), (246, 246, 246, 0), dtype=np.uint8)
        yy, xx = np.mgrid[:64, :64]
        visible = (xx >= 4) & (xx < 60) & (yy >= 4) & (yy < 60)
        shade = (30 + ((xx + yy) % 18)).astype(np.uint8)
        pixels[visible, 0] = shade[visible]
        pixels[visible, 1] = shade[visible] + 5
        pixels[visible, 2] = shade[visible] + 9
        pixels[visible, 3] = 255
        source = Image.fromarray(pixels, mode="RGBA")
        bow = np.zeros((64, 64), dtype=np.uint8)
        bow[8:56, 4:27] = 255
        violin = np.zeros((64, 64), dtype=np.uint8)
        moving = np.zeros((64, 64), dtype=bool)

        with tempfile.TemporaryDirectory() as folder:
            report = _build_segmented_source_base(
                source,
                Path(folder),
                bow_canvas_alpha=bow,
                violin_canvas_alpha=violin,
                moving_mask=moving,
            )
            with Image.open(Path(folder) / report["src"]) as opened:
                result = np.asarray(opened.convert("RGBA"), dtype=np.uint8)

        original = np.asarray(source, dtype=np.uint8)
        cut = (bow > 12) & (original[:, :, 3] > 12)
        self.assertGreater(int(cut.sum()), 100)
        self.assertTrue(np.all(result[cut, 3] == 0))
        np.testing.assert_array_equal(result[~cut], original[~cut])
        self.assertTrue(report["transparent_rgb_excluded_from_reconstruction"])
        self.assertEqual(report["inpaint"], "none_alpha_cutout_only")
        self.assertGreater(report["transparent_source_pixels_excluded_from_inpaint"], 500)


    def test_shoe_mask_isolated_from_trouser_and_connected_to_bottom(self):
        width, height, split_x = 100, 120, 50
        rgb = np.full((height, width, 3), 220, dtype=np.uint8)
        alpha = np.zeros((height, width), dtype=np.uint8)
        # Lower trouser leg ends just above the shoe band.
        rgb[82:112, 18:39] = 32
        alpha[82:112, 18:39] = 255
        # Shoe is a distinct dark connected foreground component at the bottom.
        rgb[111:120, 12:43] = 28
        alpha[111:120, 12:43] = 255
        mask = _foot_mask(rgb, alpha, side="left", split_x=split_x)
        self.assertGreater(int(mask.sum()), 100)
        self.assertTrue(mask[116, 25])
        self.assertFalse(mask[90, 25])

    def test_leg_layers_create_hip_knee_ankle_anchors_for_both_sides(self):
        width, height = 240, 300
        pixels = np.zeros((height, width, 4), dtype=np.uint8)
        labels = np.zeros((height, width), dtype=np.uint8)
        # A torso with two distinct leg columns and a gap between the shoes.
        pixels[48:126, 92:148] = (30, 31, 34, 255)
        labels[48:126, 92:148] = 2
        pixels[120:186, 88:116] = (35, 35, 38, 255)
        pixels[120:186, 126:154] = (35, 35, 38, 255)
        labels[120:186, 88:116] = 5
        labels[120:186, 126:154] = 5
        pixels[180:270, 88:112] = (32, 33, 35, 255)
        pixels[180:270, 132:156] = (32, 33, 35, 255)
        labels[180:270, 88:112] = 6
        labels[180:270, 132:156] = 6
        pixels[267:299, 72:115] = (18, 18, 20, 255)
        pixels[267:299, 130:173] = (18, 18, 20, 255)
        source = Image.fromarray(pixels, mode="RGBA")
        character = {"layers":[{"role":"torso","x":92,"y":48,"width":56,"height":78}]}

        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            layers, joints, report = _leg_layers(source, labels, character, Path(folder))
            self.assertEqual(len(layers), 6)
            for side in ("left", "right"):
                for joint in ("hip", "knee", "ankle"):
                    self.assertIn(side + "_" + joint, joints)
                    self.assertGreaterEqual(joints[side + "_" + joint]["x"], 0)
                    self.assertLessEqual(joints[side + "_" + joint]["x"], 1)
            self.assertTrue(report["review_required"])
            z_by_role = {layer["role"]: layer["z_index"] for layer in layers}
            for side in ("left", "right"):
                self.assertLess(z_by_role[side + "_thigh"], z_by_role[side + "_calf"])
                self.assertLess(z_by_role[side + "_calf"], z_by_role[side + "_foot"])
            self.assertTrue(all((Path(folder) / layer["src"]).is_file() for layer in layers))


if __name__ == "__main__":
    unittest.main()
