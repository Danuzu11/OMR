"""
Patch onnx models from oemer to work on CPU.

The oemer unet_big model has ConvTranspose nodes with negative pads
(e.g. [0,0,-1,-1]) which crash on CPUExecutionProvider. This script:
  1. Replaces negative pads with [0,0,0,0]
  2. Adds output_padding=[1,1] to compensate

Idempotent: safe to run multiple times.
"""
import shutil
import sys
from pathlib import Path

try:
    import onnx
except ImportError:
    print("[patch_onnx_cpu] onnx not installed, skipping")
    sys.exit(0)

TARGET_NODES = {"model/conv2d_transpose_1/conv2d_transpose"}


def patch_model(model_path: Path) -> bool:
    """Patch a single ONNX model. Returns True if changes were made."""
    try:
        import onnx.helper

        model = onnx.load(str(model_path))
    except Exception as e:
        print(f"[patch_onnx_cpu] Could not load {model_path}: {e}")
        return False

    changed = False
    for node in model.graph.node:
        if node.op_type != "ConvTranspose":
            continue
        attrs = {a.name: a for a in node.attribute}
        if "pads" not in attrs:
            continue
        pads = list(attrs["pads"].ints)
        if not any(p < 0 for p in pads):
            continue

        # Replace negative pads with zeros
        for attr in node.attribute:
            if attr.name == "pads":
                attr.ints[:] = [0, 0, 0, 0]

        # Add output_padding to compensate (2D spatial = 2 values)
        has_output_padding = "output_padding" in attrs
        if not has_output_padding:
            node.attribute.append(onnx.helper.make_attribute("output_padding", [1, 1]))
        else:
            for attr in node.attribute:
                if attr.name == "output_padding":
                    op = list(attr.ints)
                    while len(op) < 2:
                        op.append(0)
                    op[0] += 1
                    op[1] += 1
                    attr.ints[:] = op

        print(f"[patch_onnx_cpu] Fixed {node.name}: pads {pads} -> [0,0,0,0]")
        changed = True

    if changed:
        backup = model_path.with_suffix(".onnx.bak")
        if not backup.exists():
            shutil.copy2(str(model_path), str(backup))
            print(f"[patch_onnx_cpu] Backup: {backup}")
        onnx.save(model, str(model_path))

    return changed


def main() -> None:
    try:
        from oemer import MODULE_PATH
    except ImportError:
        print("[patch_onnx_cpu] oemer not installed, skipping")
        return

    model_dir = Path(MODULE_PATH) / "checkpoints" / "unet_big"
    model_path = model_dir / "model.onnx"

    if not model_path.exists():
        print(f"[patch_onnx_cpu] Model not found: {model_path}")
        return

    patched = patch_model(model_path)
    if patched:
        print("[patch_onnx_cpu] Model patched for CPU. OEMER should work without CUDA.")
    else:
        print("[patch_onnx_cpu] Model already OK or no negative pads found.")


if __name__ == "__main__":
    main()
