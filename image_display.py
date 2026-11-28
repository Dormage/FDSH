"""Explicit, recorded display conversion for scientific image evidence.

Pillow is needed only when preparing views. The original image is never changed.
Automatic binary-mask display recognises only 0/1 and 0/255 encodings; other
numeric labels require an explicit palette so no biological class is invented.
"""


class DisplayError(ValueError):
    pass


def _palette(mapping):
    if not isinstance(mapping, dict) or not mapping:
        raise DisplayError("mask_values must be a nonempty label-to-RGB object")
    result = {}
    for key, color in mapping.items():
        if type(key) is int:
            label = key
        elif isinstance(key, str) and key.isdigit():
            label = int(key)
        else:
            raise DisplayError("mask labels must be integer values from 0 to 255")
        if not 0 <= label <= 255 or label in result:
            raise DisplayError("duplicate or out-of-range mask label")
        if (not isinstance(color, (list, tuple)) or len(color) != 3
                or any(type(channel) is not int or not 0 <= channel <= 255 for channel in color)):
            raise DisplayError("mask colors must be three integer channels from 0 to 255")
        result[label] = list(color)
    return result


def prepare_display(image, kind, mask_values=None):
    """Return (new RGB image, JSON-safe conversion metadata).

    Supported source modes are 1, L, P, RGB, and fully opaque LA/RGBA. High-bit
    and floating-point images require an explicitly prepared, documented display
    derivative upstream; they are rejected rather than silently clipped to 8 bit.
    Transparent overlays must be composited onto the registered raw image upstream.
    `mask_values` maps numeric label values to RGB colors, not to invented classes.
    """
    from PIL import Image, ImageChops

    if kind not in ("raw", "mask", "overlay"):
        raise DisplayError("kind must be raw, mask, or overlay")
    if image.width < 1 or image.height < 1:
        raise DisplayError("an empty image cannot be evidence")
    if image.mode not in ("1", "L", "P", "RGB", "LA", "RGBA"):
        raise DisplayError(f"unsupported {image.mode} image: prepare an explicit calibrated display derivative")
    if kind != "mask" and mask_values is not None:
        raise DisplayError("mask_values applies only to a mask")
    source_mode = image.mode
    if source_mode in ("RGBA", "LA"):
        alpha = image.getchannel("A")
        try:
            if alpha.getextrema() != (255, 255):
                raise DisplayError("transparent images need an explicit registered compositing step")
        finally:
            alpha.close()
    if image.mode == "P" and image.info.get("transparency") is not None:
        raise DisplayError("transparent palettes need an explicit registered compositing step")
    meta = {"kind": kind, "source_mode": source_mode, "output_mode": "RGB"}
    if kind != "mask":
        meta["transform"] = "identity_rgb" if source_mode == "RGB" else "recorded_color_conversion"
        return image.convert("RGB"), meta

    # A grayscale RGB mask is still a label raster. Preserve actual color masks
    # as colors; a numeric label map for one would be ambiguous and is refused.
    if image.mode in ("RGB", "RGBA"):
        rgb = image.convert("RGB")
        channels = rgb.split()
        try:
            rg = ImageChops.difference(channels[0], channels[1])
            rb = ImageChops.difference(channels[0], channels[2])
            grayscale = rg.getbbox() is None and rb.getbbox() is None
            rg.close()
            rb.close()
            if not grayscale:
                if mask_values is not None:
                    rgb.close()
                    raise DisplayError("numeric mask_values requires an indexed or grayscale mask")
                meta["transform"] = "preserve_rgb_mask_palette"
                return rgb, meta
            indices = channels[0].copy()
        finally:
            for channel in channels:
                channel.close()
        rgb.close()
    elif image.mode == "P":
        # Converting P to L applies the palette and loses the class indices.
        indices = Image.frombytes("L", image.size, image.tobytes())
    else:
        indices = image.convert("L")
    try:
        values = sorted(value for _, value in indices.getcolors(maxcolors=257))
        if mask_values is not None:
            palette = _palette(mask_values)
            if not set(values) <= set(palette):
                raise DisplayError("explicit mask palette does not cover every observed label")
            transform = "explicit_indexed_mask_palette"
        elif set(values) <= {0, 1}:
            palette = {0: [0, 0, 0], 1: [255, 255, 255]}
            transform = "binary_0_1_to_black_white"
        elif set(values) <= {0, 255}:
            palette = {0: [0, 0, 0], 255: [255, 255, 255]}
            transform = "binary_0_255_to_black_white"
        else:
            raise DisplayError("multiclass or nonstandard mask labels require explicit mask_values")
        channels = [indices.point([palette.get(label, [0, 0, 0])[channel] for label in range(256)])
                    for channel in range(3)]
        try:
            output = Image.merge("RGB", tuple(channels))
        finally:
            for channel in channels:
                channel.close()
        meta.update(transform=transform, observed_labels=values,
                    palette={str(key): value for key, value in sorted(palette.items())},
                    semantic_class_labels="not_inferred")
        return output, meta
    finally:
        indices.close()
