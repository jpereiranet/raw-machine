"""Bayer demosaicing algorithms and operators (H04 + H08)."""

from scientific_raw.reconstruction.demosaicing.algorithms.ahd import demosaic_ahd
from scientific_raw.reconstruction.demosaicing.algorithms.ari import demosaic_ari
from scientific_raw.reconstruction.demosaicing.algorithms.bilinear import demosaic_bilinear
from scientific_raw.reconstruction.demosaicing.algorithms.dcb import demosaic_dcb
from scientific_raw.reconstruction.demosaicing.algorithms.dlmmse2005 import demosaic_dlmmse2005
from scientific_raw.reconstruction.demosaicing.algorithms.malvar2004 import demosaic_malvar2004
from scientific_raw.reconstruction.demosaicing.algorithms.menon2007 import demosaic_menon2007
from scientific_raw.reconstruction.demosaicing.algorithms.mlri import demosaic_mlri
from scientific_raw.reconstruction.demosaicing.algorithms.superpixel import demosaic_superpixel
from scientific_raw.reconstruction.demosaicing.algorithms.vng4 import demosaic_vng4
from scientific_raw.reconstruction.demosaicing.operators import (
    AhdDemosaicOperator,
    AriDemosaicOperator,
    BilinearDemosaicOperator,
    DcbDemosaicOperator,
    Dlmmse2005DemosaicOperator,
    Malvar2004DemosaicOperator,
    Menon2007DemosaicOperator,
    MlriDemosaicOperator,
    SuperpixelDemosaicOperator,
    Vng4DemosaicOperator,
    reconstruct,
    register_all_demosaicing,
    register_h04_demosaicing,
    register_h08_demosaicing,
)
from scientific_raw.reconstruction.demosaicing.patterns import (
    BAYER_PATTERNS,
    remosaic_rgb_to_bayer,
    resolve_bayer_pattern,
)

__all__ = [
    "AhdDemosaicOperator",
    "AriDemosaicOperator",
    "BAYER_PATTERNS",
    "BilinearDemosaicOperator",
    "DcbDemosaicOperator",
    "Dlmmse2005DemosaicOperator",
    "Malvar2004DemosaicOperator",
    "Menon2007DemosaicOperator",
    "MlriDemosaicOperator",
    "SuperpixelDemosaicOperator",
    "Vng4DemosaicOperator",
    "demosaic_ahd",
    "demosaic_ari",
    "demosaic_bilinear",
    "demosaic_dcb",
    "demosaic_dlmmse2005",
    "demosaic_malvar2004",
    "demosaic_menon2007",
    "demosaic_mlri",
    "demosaic_superpixel",
    "demosaic_vng4",
    "reconstruct",
    "register_all_demosaicing",
    "register_h04_demosaicing",
    "register_h08_demosaicing",
    "remosaic_rgb_to_bayer",
    "resolve_bayer_pattern",
]
