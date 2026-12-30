from copy import deepcopy

from scientific_raw.calibration.recipe_audit import compare_recipe_calibration


def test_calibration_audit_finds_changed_matrix_and_unknowns():
    original = {
        "device": {"manufacturer": "Example", "model": "Camera"},
        "profile": {
            "matrices": {
                "color_matrix_1": {
                    "values": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                    "direction": "XYZ_TO_REFERENCE_CAMERA",
                }
            }
        },
    }
    changed = deepcopy(original)
    changed["profile"]["matrices"]["color_matrix_1"]["values"][0][0] = 0.9
    result = compare_recipe_calibration(original, changed)
    checks = {check["field"]: check for check in result["checks"]}
    assert result["status"] == "mismatch"
    assert checks["profile.matrices.color_matrix_1"]["status"] == "mismatch"
    assert checks["device.model"]["status"] == "match"
    assert checks["profile.matrices.forward_matrix_1"]["status"] == "unverified"
    assert compare_recipe_calibration(original, None)["reason"] == "no_current_manifest"
