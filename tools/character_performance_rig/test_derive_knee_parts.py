import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image, ImageDraw

from derive_knee_parts import derive, KneeDerivationError


class KneePartDerivationTests(unittest.TestCase):
    def test_derives_four_segments_with_exact_shared_overlap(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            cutouts=root/"parts"
            out=root/"derived"
            cutouts.mkdir()
            for name,size in [("left_leg.png",(100,200)),("right_leg.png",(100,200))]:
                image=Image.new("RGBA",size,(20,20,20,255))
                ImageDraw.Draw(image).line((0,100,99,100),fill=(255,0,0,255),width=2)
                image.save(cutouts/name)
            report={
                "layers":[
                    {"id":"left_leg","actual_composited_box":[10,20,100,200]},
                    {"id":"right_leg","actual_composited_box":[110,20,100,200]}
                ]
            }
            report_path=root/"assembly-report.json"
            report_path.write_text(json.dumps(report),encoding="utf-8")
            result=derive(
                cutout_root=cutouts,
                assembly_report_path=report_path,
                output_dir=out,
                split_fraction=0.5,
                overlap_pixels=30
            )
            self.assertEqual(len(result["parts"]),4)
            self.assertTrue(result["source_cutouts_unchanged"])
            with Image.open(out/"left_thigh.png") as thigh, Image.open(out/"left_shin.png") as shin:
                self.assertEqual(thigh.size,(100,115))
                self.assertEqual(shin.size,(100,115))
                # The shared 30 rows are pixel-identical from the same resized leg source.
                self.assertEqual(list(thigh.crop((0,85,100,115)).getdata()),
                                 list(shin.crop((0,0,100,30)).getdata()))
            manifest=json.loads((out/"knee-derived-manifest.json").read_text())
            self.assertFalse(manifest["production_approved"])


    def test_removes_a_disconnected_hand_fragment_before_knee_split(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            cutouts=root/"parts"
            cutouts.mkdir()
            for name in ("left_leg.png","right_leg.png"):
                image=Image.new("RGBA",(100,200),(0,0,0,0))
                draw=ImageDraw.Draw(image)
                draw.rectangle((20,5,80,195),fill=(20,20,20,255))
                draw.rectangle((0,0,5,5),fill=(220,160,120,255))
                image.save(cutouts/name)
            report={"layers":[
                {"id":"left_leg","actual_composited_box":[10,20,100,200]},
                {"id":"right_leg","actual_composited_box":[110,20,100,200]}
            ]}
            report_path=root/"assembly-report.json"
            report_path.write_text(json.dumps(report),encoding="utf-8")
            result=derive(
                cutout_root=cutouts,
                assembly_report_path=report_path,
                output_dir=root/"derived",
                split_fraction=0.5,
                overlap_pixels=30
            )
            self.assertGreater(result["parts"][0]["discarded_disconnected_pixels"],0)
            with Image.open(root/"derived"/"left_thigh.png") as thigh:
                alpha=thigh.getchannel("A")
                # The isolated fragment was at the crop's far upper-left edge.
                self.assertEqual(alpha.getpixel((0,0)),0)

    def test_rejects_unsafe_overlap_and_split_ranges(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            cutouts=root/"parts"
            cutouts.mkdir()
            for name in ("left_leg.png","right_leg.png"):
                Image.new("RGBA",(50,100),(0,0,0,255)).save(cutouts/name)
            report_path=root/"report.json"
            report_path.write_text(json.dumps({"layers":[
                {"id":"left_leg","actual_composited_box":[0,0,50,100]},
                {"id":"right_leg","actual_composited_box":[50,0,50,100]}
            ]}),encoding="utf-8")
            with self.assertRaises(KneeDerivationError):
                derive(cutout_root=cutouts,assembly_report_path=report_path,
                       output_dir=root/"out",overlap_pixels=2)
            with self.assertRaises(KneeDerivationError):
                derive(cutout_root=cutouts,assembly_report_path=report_path,
                       output_dir=root/"out",split_fraction=0.9)


if __name__=="__main__":
    unittest.main()
