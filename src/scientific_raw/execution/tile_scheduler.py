"""Phase-preserving Bayer tile scheduler and halo manager (H11, NUM-007)."""

from __future__ import annotations

from dataclasses import dataclass

from scientific_raw.core.errors import ErrorCode, ScientificRawError


@dataclass(frozen=True)
class TileSpec:
    """Core and halo coordinates for a single phase-preserving Bayer tile."""

    tile_index: int
    core_y0: int
    core_y1: int
    core_x0: int
    core_x1: int
    halo_y0: int
    halo_y1: int
    halo_x0: int
    halo_x1: int

    @property
    def local_core_y0(self) -> int:
        return self.core_y0 - self.halo_y0

    @property
    def local_core_y1(self) -> int:
        return self.core_y1 - self.halo_y0

    @property
    def local_core_x0(self) -> int:
        return self.core_x0 - self.halo_x0

    @property
    def local_core_x1(self) -> int:
        return self.core_x1 - self.halo_x0


def compute_bayer_tiles(
    height: int,
    width: int,
    *,
    tile_size: tuple[int, int] = (1024, 1024),
    halo: int = 8,
) -> tuple[TileSpec, ...]:
    """Partition (height, width) into tiles with even origins and even halo.

    Guarantees that every tile starts on (even_y, even_x) so Bayer CFA phase
    remains identical to full-frame execution, and internal boundaries use
    real neighbor pixels rather than padding (NUM-007).
    """
    tile_h, tile_w = int(tile_size[0]), int(tile_size[1])
    if tile_h <= 0 or tile_w <= 0 or tile_h % 2 != 0 or tile_w % 2 != 0:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"tile_size dimensions must be positive even integers, got {tile_size}",
        )
    if halo < 0 or halo % 2 != 0:
        raise ScientificRawError(
            ErrorCode.INVALID_PARAMETER,
            f"halo must be a non-negative even integer, got {halo}",
        )

    tiles: list[TileSpec] = []
    idx = 0
    for y0 in range(0, height, tile_h):
        y1 = min(y0 + tile_h, height)
        hy0 = max(0, y0 - halo)
        hy1 = min(height, y1 + halo)
        for x0 in range(0, width, tile_w):
            x1 = min(x0 + tile_w, width)
            hx0 = max(0, x0 - halo)
            hx1 = min(width, x1 + halo)
            tiles.append(
                TileSpec(
                    tile_index=idx,
                    core_y0=y0,
                    core_y1=y1,
                    core_x0=x0,
                    core_x1=x1,
                    halo_y0=hy0,
                    halo_y1=hy1,
                    halo_x0=hx0,
                    halo_x1=hx1,
                )
            )
            idx += 1
    return tuple(tiles)
