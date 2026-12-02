"""Recompute the lantern mask measurements from the retained PNGs."""

import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw


def read_pixels(path, size, expected_hash):
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected_hash:
        raise ValueError(f"PNG SHA-256 mismatch: {path.name}")
    with Image.open(path) as image:
        if image.format != "PNG" or image.size != size or image.mode != "RGB":
            raise ValueError(f"unexpected PNG dimensions or mode: {path.name}")
        return image.get_flattened_data()


def measurements(before, after, mask):
    changed_inside = changed_outside = 0
    source_luma = result_luma = 0.0
    weights = (0.2126, 0.7152, 0.0722)
    for original, edited, allowed in zip(before, after, mask):
        if allowed:
            changed_inside += original != edited
            source_luma += sum(channel * weight for channel, weight in zip(original, weights))
            result_luma += sum(channel * weight for channel, weight in zip(edited, weights))
        else:
            changed_outside += original != edited
    count = sum(mask)
    return {
        "changed_inside": changed_inside,
        "changed_outside": changed_outside,
        "source_mean_luma": round(source_luma / count, 4),
        "result_mean_luma": round(result_luma / count, 4),
    }


def main():
    root = Path(__file__).resolve().parent
    data = json.loads((root / "evidence.json").read_text(encoding="utf-8"))
    before = data["source"]
    size = tuple(data["image_size"])
    baseline = read_pixels(root / before["file"], size, before["sha256"])
    mask_image = Image.new("1", size)
    ImageDraw.Draw(mask_image).polygon([tuple(point) for point in data["mask_polygon"]], fill=1)
    mask = mask_image.get_flattened_data()
    if sum(mask) != data["editable_pixels"]:
        raise ValueError("editable pixel count mismatch")
    for name, record in data["runs"].items():
        result = read_pixels(root / record["file"], size, record["sha256"])
        actual = measurements(baseline, result, mask)
        if actual != record["metrics"] or actual["changed_outside"] != 0 or actual["changed_inside"] == 0:
            raise ValueError(f"{name}: measured pixels did not match evidence: {actual}")
        print(f"{name}: {json.dumps(actual)}")
    print("PASS: captured PNG hashes and mask measurements match")


if __name__ == "__main__":
    main()
