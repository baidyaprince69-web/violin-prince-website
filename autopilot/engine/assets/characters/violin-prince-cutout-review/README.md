# Violin Prince - Gemini Source Cutout Review

These assets were cropped from the exact Gemini-generated source image linked in
parts_manifest.json. This is an isolated review set on a non-production branch.

- parts/ contains individual transparent PNG crops.
- transparent_source_sheet.png preserves the source layout with the detected
  checkerboard background removed or its original alpha retained.
- parts_contact_sheet.png is a labelled inspection sheet.
- parts_manifest.json records source boxes, selection seeds and estimated pivots.

Only existing source pixels were used. No character pixels were redrawn or
generatively reconstructed. Crop boundaries and component isolation need human
review. This folder is NOT approved for production rigging and does not replace
any existing character assets.
