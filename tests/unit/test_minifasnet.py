"""Unit tests for MiniFASNetV2 architecture."""

from __future__ import annotations

import torch

from app.core.minifasnet import build_minifasnet_v2


def test_minifasnet_v2_forward_shape() -> None:
    model = build_minifasnet_v2(conv6_kernel=(5, 5))
    model.eval()

    with torch.no_grad():
        output = model(torch.zeros(1, 3, 80, 80))

    assert output.shape == (1, 3)
