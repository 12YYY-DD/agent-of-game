import argparse
import json
import sys
from pathlib import Path

import torch
from torch import nn
from torch.nn import functional as F


WIDTH, HEIGHT = 640, 384
SCALE = 4
BACKGROUND = (28, 28, 28)
COLORS = ((84, 233, 166), (82, 197, 247), (250, 173, 89))
RADII = (10, 14, 19)
CHECKPOINT = Path(__file__).resolve().parent / "artifacts" / "ball_locator.pt"


class BallLocator(nn.Sequential):
    def __init__(self):
        super().__init__(
            nn.Conv2d(3, 12, 3, padding=1),
            nn.ReLU(),
            nn.Conv2d(12, 12, 3, padding=1),
            nn.ReLU(),
            nn.Conv2d(12, 1, 1),
        )


def require_cuda():
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA 不可用。请使用 mouse-trainer 环境中的 CUDA 版 PyTorch。")
    device = torch.device("cuda:0")
    if "RTX 4060" not in torch.cuda.get_device_name(device):
        raise RuntimeError("CUDA 设备需要是 RTX 4060。")
    return device


def verify_cuda():
    device = require_cuda()
    matrix = torch.ones((32, 32), device=device)
    value = (matrix @ matrix)[0, 0].item()
    model = BallLocator().to(device).eval()
    with torch.inference_mode():
        output = model(torch.zeros((1, 3, 16, 16), device=device))
    if value != 32 or not output.is_cuda or not torch.isfinite(output).all().item():
        raise RuntimeError("CUDA 自检失败。")
    return {"python": sys.executable, "torch": torch.__version__, "cuda": torch.version.cuda,
            "gpu": torch.cuda.get_device_name(device), "matrix_check": value,
            "model_output_device": str(output.device)}


def train():
    device = require_cuda()
    torch.manual_seed(9042)
    rng = torch.Generator(device=device).manual_seed(9042)
    model = BallLocator().to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=0.004)
    width, height = WIDTH // SCALE, HEIGHT // SCALE
    rows, columns = torch.meshgrid(
        torch.arange(height, device=device), torch.arange(width, device=device), indexing="ij"
    )
    columns = columns + 0.5
    rows = rows + 0.5
    colors = torch.tensor(COLORS, device=device).float() / 255
    radii = torch.tensor(RADII, device=device).float() / SCALE
    batch_size = 32

    for step in range(160):
        choices = torch.randint(len(radii), (batch_size,), generator=rng, device=device)
        radius = radii[choices, None, None]
        center = torch.rand((2, batch_size, 1, 1), generator=rng, device=device)
        center_x = radius + center[0] * (width - 2 * radius)
        center_y = radius + center[1] * (height - 2 * radius)
        distance = ((columns - center_x).square() + (rows - center_y).square()).sqrt()
        visible = torch.rand((batch_size, 1, 1), generator=rng, device=device) > 0.12
        coverage = ((radius + 0.5 - distance).clamp(0, 1) * visible).unsqueeze(1)
        labels = (coverage > 0.5).float()
        shade = torch.rand((batch_size, 1, 1, 1), generator=rng, device=device) * 0.16 + 0.05
        foreground = colors[choices, :, None, None]
        images = shade * (1 - coverage) + foreground * coverage

        optimizer.zero_grad(set_to_none=True)
        logits = model(images)
        loss = F.binary_cross_entropy_with_logits(logits, labels, weight=1 + 31 * labels)
        loss.backward()
        optimizer.step()
        if (step + 1) % 40 == 0:
            print(f"step={step + 1} loss={loss.item():.4f}", flush=True)

    CHECKPOINT.parent.mkdir(exist_ok=True)
    pending = CHECKPOINT.with_suffix(".tmp")
    torch.save(model.state_dict(), pending)
    pending.replace(CHECKPOINT)
    print(CHECKPOINT, flush=True)


class ScreenshotLocator:
    def __init__(self, baseline=False):
        self.device = require_cuda()
        self.gpu = torch.cuda.get_device_name(self.device)
        self.baseline = baseline
        self.model = None
        if not baseline:
            if not CHECKPOINT.is_file():
                raise RuntimeError("找不到模型。请先运行 locator.py train。")
            self.model = BallLocator().to(self.device).eval()
            self.model.load_state_dict(torch.load(CHECKPOINT, map_location=self.device, weights_only=True))
        self.columns = torch.arange(WIDTH // SCALE, device=self.device) + 0.5
        self.rows = torch.arange(HEIGHT // SCALE, device=self.device) + 0.5
        self.center(torch.zeros((HEIGHT, WIDTH, 4), dtype=torch.uint8))

    @torch.inference_mode()
    def center(self, bgra):
        rgb = bgra.to(self.device)[..., [2, 1, 0]]
        frame = rgb.permute(2, 0, 1).unsqueeze(0).float() / 255
        frame = F.avg_pool2d(frame, SCALE)
        if self.baseline:
            brightest = frame.amax(dim=1)
            mask = ((brightest - frame.amin(dim=1) > 0.22) & (brightest > 0.45))[0]
        else:
            mask = self.model(frame)[0, 0] > 1.0
        count = mask.sum().clamp_min(1)
        center_x = (mask.sum(dim=0) * self.columns).sum() / count
        center_y = (mask.sum(dim=1) * self.rows).sum() / count
        area, x, y = torch.stack((mask.sum(), center_x, center_y)).tolist()
        if 5 <= area <= 150:
            return round(x * SCALE), round(y * SCALE)
        return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("verify", "train"))
    args = parser.parse_args()
    if args.command == "verify":
        print(json.dumps(verify_cuda()))
    else:
        train()
