"""Audit the observed v1.0.0 matrix-only fixture; not a DCP parser or general validator."""

import argparse
import base64
import hashlib
import json
import math
import re
import struct
from pathlib import Path

import numpy as np


def audit(manifest):
    if manifest["schema_version"] != "1.0.0":
        raise ValueError("This audit only handles the observed manifest schema 1.0.0")
    v = {t["level"]: t for t in manifest["test_vectors"]}
    raw, col, gain = (
        v[k] for k in ("raw_to_canonical", "camera_rgb_to_xyz", "xyz_to_corrected_xyz")
    )
    profile = manifest["profile"]
    if (
        len(profile["calibration_illuminants"]) != 1
        or profile["hue_sat_map"]["present"]
        or profile["look_table"]["present"]
    ):
        raise ValueError("Only single-illuminant matrix fixture supported")
    if col["apply_profile_tone_curve"]:
        raise ValueError("Tone curve not supported in this audit")
    C = np.array(profile["matrices"]["color_matrix_1"]["values"], dtype=np.float64)
    F = np.array(profile["matrices"]["forward_matrix_1"]["values"], dtype=np.float64)
    n = np.asarray(col["camera_neutral"], dtype=np.float64)
    w = np.asarray(col["source_white_xyz"], dtype=np.float64)
    ctx = profile.get("evaluator_context")
    if ctx is None:
        AB = CC = np.eye(3)  # legacy fixture: documented producer default
    else:
        AB = np.asarray(ctx["analog_balance"], dtype=np.float64)
        CC = np.asarray(ctx["camera_calibration"], dtype=np.float64)
        if not np.array_equal(w, ctx["source_white_xyz"]) or not np.array_equal(
            n, profile["evaluator_effective_camera_neutral"]
        ):
            raise ValueError("Inconsistent effective evaluation context")
        if any(
            ctx[k]
            for k in ("apply_look_table", "apply_tone_curve", "apply_baseline_exposure_offset")
        ):
            raise ValueError("Unsupported evaluation flags for this fixture")
    P = AB @ CC
    M = F @ np.diag(1 / np.linalg.solve(P, n)) @ np.linalg.inv(P)
    x = np.array([c["input_camera_rgb"] for c in col["cases"]])
    y = np.array([c["expected_xyz_d50"] for c in col["cases"]])
    raw_errs, raw32_errs, saturation_matches = [], [], []
    b = np.array(raw["black_level_dn"])
    q = np.array(raw["denominator_dn"])
    white = np.array(
        [manifest["raw_domain"]["white_level"]["effective_dn"][p] for p in raw["plane_order"]]
    )
    for c in raw["cases"]:
        dn = np.array(c["input_decoded_cfa_dn"])
        expected = np.array(c["expected_linear_cfa_normalized"])
        raw_errs.append(float(np.max(abs((dn - b) / q - expected))))
        raw32_errs.append(
            float(np.max(abs((dn.astype("f") - b.astype("f")) / q.astype("f") - expected)))
        )
        saturation_matches.append(bool(np.array_equal(dn >= white, c["expected_saturated"])))
    gain_errors = [
        float(np.max(abs(gain["gain"] * np.array(c["input_xyz_d50"]) - c["expected_xyz_d50"])))
        for c in gain["cases"]
    ]
    merge_errors = []
    for p in manifest["patch_measurements"]:
        c = p["cfa_mean"]
        merge_errors.append(
            float(np.max(abs(np.array([c["R"], (c["G1"] + c["G2"]) / 2, c["B"]]) - p["fit_rgb"])))
        )
    tone = manifest["tonal_response"]
    g = manifest["exposure_normalization"]["gain"]
    weights = np.array(manifest["exposure_normalization"]["weights"])
    if manifest["exposure_normalization"]["patch_ids"] != tone["patch_ids"]:
        raise ValueError("Different tonal patch order")
    a, r = np.array(tone["measured_y"]), np.array(tone["reference_y"])
    e0, e1 = a - r, g * a - r
    color_err = float(np.max(abs(x @ M.T - y)))
    result = {
        "manifest_id": manifest["manifest_id"],
        "scope": "single-illuminant matrix fixture; serialized vectors and limited binary checks; no RAW or independent physical validation",
        "context_source": "serialized" if ctx is not None else "documented_legacy_identity",
        "patch_count": len(merge_errors),
        "fit_rgb_merge_max_error": max(merge_errors),
        "raw_cases": len(raw_errs),
        "raw_float64_max_abs": max(raw_errs),
        "raw_float32_max_abs": max(raw32_errs),
        "raw_saturation_matches": all(saturation_matches),
        "color_cases": len(x),
        "color_float64_max_abs": color_err,
        "color_float32_max_abs": float(np.max(abs(x.astype("f") @ M.astype("f").T - y))),
        "gain_cases": len(gain_errors),
        "gain_float64_max_abs": max(gain_errors),
        "reference_vectors_pass": bool(
            max(raw_errs) <= raw["tolerance_abs"]
            and all(saturation_matches)
            and color_err <= col["tolerance_abs_xyz"]
            and max(gain_errors) <= gain["tolerance_abs_xyz"]
        ),
        "neutral_from_Cw": (P @ C @ w).tolist(),
        "neutral_max_abs_error": float(np.max(abs(P @ C @ w - n))),
        "effective_matrix": M.tolist(),
        "F_unit_white": (F @ np.ones(3)).tolist(),
        "condition_C": float(np.linalg.cond(C)),
        "condition_F": float(np.linalg.cond(F)),
        "evaluator_neutral_G1": (n / n[1]).tolist(),
        "measured_neutral_G1": manifest["white_balance"]["measured_neutral"],
        "gain": g,
        "unweighted_optimal_gain": float(a @ r / (a @ a)),
        "weighted_sse_identity": float(np.sum(weights * e0**2)),
        "weighted_sse_gain": float(np.sum(weights * e1**2)),
        "rmse_y_identity": float(np.sqrt(np.mean(e0**2))),
        "rmse_y_gain": float(np.sqrt(np.mean(e1**2))),
        "gain_application_default": "not_authorized",
        "independent_capture": manifest["validation"]["independent_capture"],
    }

    result.update(audit_extensions(manifest))
    return result


def canonical_hash(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode("utf-8")
    ).hexdigest()


def audit_extensions(m):
    p = m["profile"]
    rd = m["raw_domain"]
    refs = m["reference_target"]
    patches = m["patch_measurements"]
    out = {"embedded_binary": {"status": "not_checked"}}
    convention = dict(
        source_kind=rd["source_kind"],
        channel_layout=rd["channel_layout"],
        decoder=rd["decoder"]["name"],
        normalization_policy=rd["normalization"]["policy"],
        normalization_type=rd["normalization"]["type"],
        radiometric_mode="NORMALIZED_LINEAR",
        negative_clipping=rd["negative_clipping"],
        green_merge=rd["green_merge"],
        fit_input_domain=rd["fit_input_domain"],
    )
    # This script handles the observed Bayer normalized-linear fixture only.
    did = (
        "bayer_normalized_linear_"
        + rd["normalization"]["type"]
        + "_"
        + canonical_hash(convention)[:8]
        + "_v1"
    )
    fp = dict(
        raw_domain_id=rd["id"],
        black_level=rd["black_level"],
        white_level=rd["white_level"],
        normalization=rd["normalization"],
        processing_history=m["processing_history"],
        reference_id=refs["id"],
        model_id=m["color_characterization"]["model_id"],
    )
    out["raw_domain_id_matches"] = did == rd["id"]
    out["processing_fingerprint_matches"] = canonical_hash(fp) == m["processing_fingerprint"]
    out["config_hash_matches_empirical"] = (
        canonical_hash(m["provenance"]["config"]) == m["provenance"]["config_hash"]
    )
    col = next(t for t in m["test_vectors"] if t["level"] == "camera_rgb_to_xyz")
    out["profile_hash_references_match"] = (
        p["sha256"] == m["applicability"]["profile_sha256"] == col["dcp_sha256"]
    )
    if p.get("storage") == "embedded_base64":
        encoded = p["embedded_dcp_base64"]
        if len(encoded) > 1024 * 1024:
            raise ValueError("Fixture exceeds audit size limit")
        b = base64.b64decode(encoded, validate=True)
        digest = hashlib.sha256(b).hexdigest()
        if (
            len(b) != p["size_bytes"]
            or digest != p["sha256"]
            or not out["profile_hash_references_match"]
        ):
            raise ValueError("Embedded DCP integrity mismatch")
        # Limited IFD reader for the observed little-endian profile, not production parser.
        if b[:4] != b"IIRC":
            raise ValueError("Unsupported fixture DCP header")
        (off,) = struct.unpack_from("<I", b, 4)
        (n,) = struct.unpack_from("<H", b, off)
        if off + 2 + 12 * n + 4 > len(b):
            raise ValueError("Truncated IFD")
        tags = {}
        sizes = {2: 1, 3: 2, 4: 4, 10: 8, 11: 4}
        for i in range(n):
            pos = off + 2 + 12 * i
            tag, ty, count, ptr = struct.unpack_from("<HHII", b, pos)
            if tag in tags or ty not in sizes:
                raise ValueError("Unsupported/duplicate fixture tag")
            size = sizes[ty] * count
            start = pos + 8 if size <= 4 else ptr
            if start + size > len(b):
                raise ValueError("Invalid tag bounds")
            payload = b[start : start + size]
            if ty == 10:
                pairs = list(struct.iter_unpack("<ii", payload))
                vals = [a / d for a, d in pairs]
            elif ty == 2:
                vals = payload.rstrip(b"\0").decode("ascii")
            else:
                vals = list(struct.unpack("<" + {3: "H", 4: "I", 11: "f"}[ty] * count, payload))
            tags[tag] = vals
        checks = {
            "color_matrix_1": np.array_equal(
                np.array(tags[50721]).reshape(3, 3), p["matrices"]["color_matrix_1"]["values"]
            ),
            "forward_matrix_1": np.array_equal(
                np.array(tags[50964]).reshape(3, 3), p["matrices"]["forward_matrix_1"]["values"]
            ),
            "illuminant_D65": tags[50778] == [21] and p["calibration_illuminants"] == ["D65"],
            "profile_name": tags[50936] == p["profile_name"],
            "camera_model": tags[50708] == p["unique_camera_model"],
            "tone_curve": np.array_equal(
                np.array(tags[50940]).reshape(-1, 2), p["tone_curve"]["points"]
            ),
            "baseline_exposure_offset": tags[51109] == [p["baseline_exposure_offset_ev"]],
            "default_black_render": tags[51110] == [p["default_black_render"]],
            "hue_sat_map_absent": not p["hue_sat_map"]["present"]
            and not any(t in tags for t in (50937, 50938, 50939, 52536)),
            "look_table_absent": not p["look_table"]["present"]
            and not any(t in tags for t in (50981, 50982)),
        }
        out["embedded_binary"] = {
            "status": "verified",
            "size_bytes": len(b),
            "sha256": digest,
            "ifd_tag_ids": sorted(tags),
            "checked_semantics": {k: bool(v) for k, v in checks.items()},
            "all_checked_semantics_match": bool(all(checks.values())),
        }
    if refs.get("patches") and all("geometry" in x for x in patches):
        # Explicit fixture-specific alias, not a universal mapping policy.
        def alias(s):
            a = re.fullmatch(r"([A-D])0?([1-6])", s)
            if not a:
                raise ValueError("Unexpected fixture patch ID")
            return "".join(a.groups())

        ref = {alias(x["patch_id"]): x for x in refs["patches"]}
        if (
            len(ref) != len(refs["patches"])
            or len({alias(x["id"]) for x in patches}) != len(patches)
            or set(ref) != {alias(x["id"]) for x in patches}
        ):
            raise ValueError("Patch mapping not bijective")
        B = np.array(
            [[0.8951, 0.2664, -0.1614], [-0.7502, 1.7135, 0.0367], [0.0389, -0.0685, 1.0296]]
        )
        w0 = np.asarray(refs["white_point"])
        w1 = np.asarray(p["evaluator_context"]["source_white_xyz"])
        A = np.linalg.inv(B) @ np.diag((B @ w1) / (B @ w0)) @ B
        trim_error = max(
            abs(
                x["effective_trim_proportion_per_tail"][c]
                - math.floor(x["count_valid"][c] * x["trim_proportion_per_tail"])
                / x["count_valid"][c]
            )
            for x in patches
            for c in x["plane_order"]
        )
        width, height = rd["visible_size"]
        bounds = all(
            0 <= x["geometry"]["bounding_box"][0] < x["geometry"]["bounding_box"][2] <= width
            and 0 <= x["geometry"]["bounding_box"][1] < x["geometry"]["bounding_box"][3] <= height
            for x in patches
        )
        out["patch_evidence"] = {
            "matched_patches": len(ref),
            "mapping": "fixture A01 -> A1, etc.; not universal",
            "reference_y_max_abs_error_after_bradford": float(
                max(abs((A @ ref[alias(x["id"])]["xyz"])[1] - x["reference_y"]) for x in patches)
            ),
            "effective_trim_max_abs_error": trim_error,
            "area_counts_match": all(
                sum(x["count_total"].values()) == x["geometry"]["sampling_area_pixels"]
                for x in patches
            ),
            "bounding_boxes_in_bounds": bounds,
            "total_sampling_area_pixels": sum(
                x["geometry"]["sampling_area_pixels"] for x in patches
            ),
            "rasterization_verified": False,
        }
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    result = audit(json.loads(args.manifest.read_text(encoding="utf-8")))
    print(json.dumps(result, indent=2, allow_nan=False))
    raise SystemExit(0 if result["reference_vectors_pass"] else 1)
