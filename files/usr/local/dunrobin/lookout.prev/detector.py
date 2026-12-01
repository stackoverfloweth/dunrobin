"""Print-failure detection: Obico's open-source ONNX model + Obico's scoring algorithm.

Model: github.com/TheSpaghettiDetective/obico-server (AGPL-3.0), ml_api/model/model-weights.onnx.url
Algorithm and hyperparameters: obico-server backend/lib/prediction.py and FD_1ST_GEN_PARAMS,
tuned for one frame every 10 seconds.
"""
import io
from dataclasses import dataclass, asdict

import numpy as np
import onnxruntime
from PIL import Image, ImageDraw

THRESH = 0.08   # per-box confidence floor (Obico ml_api)
NMS = 0.45
PARAMS = {
    "EWM_SPAN": 12,
    "ROLLING_WIN_SHORT": 310,
    "ROLLING_WIN_LONG": 7200,
    "THRESHOLD_LOW": 0.38,
    "THRESHOLD_HIGH": 0.78,
    "INIT_SAFE_FRAME_NUM": 30,
    "ROLLING_MEAN_SHORT_MULTIPLE": 3.8,
    "ESCALATING_FACTOR": 1.75,
    "VISUALIZATION_THRESH": 0.2,
}


class Detector:
    def __init__(self, model_path: str):
        opts = onnxruntime.SessionOptions()
        opts.intra_op_num_threads = 4     # leave the rest of the CPU alone
        self.session = onnxruntime.InferenceSession(model_path, opts, providers=["CPUExecutionProvider"])
        inp = self.session.get_inputs()[0]
        self.input_name, self.h, self.w = inp.name, inp.shape[2], inp.shape[3]

    def detect(self, img: Image.Image):
        """Return [(confidence, (x1, y1, x2, y2) in pixels)] above THRESH, after NMS."""
        W, H = img.size
        x = np.asarray(img.convert("RGB").resize((self.w, self.h), Image.BILINEAR), dtype=np.float32) / 255.0
        x = np.expand_dims(np.transpose(x, (2, 0, 1)), 0)
        boxes, confs = self.session.run(None, {self.input_name: x})
        boxes, confs = boxes[0, :, 0, :], confs[0].max(axis=1)
        keep = confs > THRESH
        boxes, confs = boxes[keep], confs[keep]
        out = []
        for i in _nms(boxes, confs, NMS):
            b = boxes[i]
            out.append((float(confs[i]), (float(b[0] * W), float(b[1] * H), float(b[2] * W), float(b[3] * H))))
        return out


def _nms(boxes, confs, thresh):
    if len(confs) == 0:
        return []
    x1, y1, x2, y2 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
    areas = (x2 - x1) * (y2 - y1)
    order, keep = confs.argsort()[::-1], []
    while order.size > 0:
        i, rest = order[0], order[1:]
        keep.append(i)
        w = np.maximum(0.0, np.minimum(x2[i], x2[rest]) - np.maximum(x1[i], x1[rest]))
        h = np.maximum(0.0, np.minimum(y2[i], y2[rest]) - np.maximum(y1[i], y1[rest]))
        inter = w * h
        over = inter / (areas[i] + areas[rest] - inter + 1e-9)
        order = rest[np.where(over <= thresh)[0]]
    return keep


@dataclass
class Prediction:
    """Obico's per-printer prediction state. lifetime/rolling_long persist across prints."""
    current_p: float = 0.0
    current_frame_num: int = 0
    lifetime_frame_num: int = 0
    ewm_mean: float = 0.0
    rolling_mean_short: float = 0.0
    rolling_mean_long: float = 0.0

    def new_print(self):
        self.current_frame_num, self.ewm_mean, self.rolling_mean_short, self.current_p = 0, 0.0, 0.0, 0.0

    def update(self, detections):
        p = sum(c for c, _ in detections)
        alpha = 2 / (PARAMS["EWM_SPAN"] + 1)
        self.current_p = p
        self.current_frame_num += 1
        self.lifetime_frame_num += 1
        self.ewm_mean = p * alpha + self.ewm_mean * (1 - alpha)
        self.rolling_mean_short = _roll(p, self.rolling_mean_short, self.current_frame_num, PARAMS["ROLLING_WIN_SHORT"])
        self.rolling_mean_long = _roll(p, self.rolling_mean_long, self.lifetime_frame_num, PARAMS["ROLLING_WIN_LONG"])

    def adjusted(self, sensitivity=1.0, escalating=1.0):
        return (self.ewm_mean - self.rolling_mean_long) * sensitivity / escalating

    def is_failing(self, sensitivity=1.0, escalating=1.0):
        if self.current_frame_num < PARAMS["INIT_SAFE_FRAME_NUM"]:
            return False
        a = self.adjusted(sensitivity, escalating)
        if a < PARAMS["THRESHOLD_LOW"]:
            return False
        if a > PARAMS["THRESHOLD_HIGH"]:
            return True
        return a > (self.rolling_mean_short - self.rolling_mean_long) * PARAMS["ROLLING_MEAN_SHORT_MULTIPLE"]

    def to_dict(self):
        return asdict(self)


def _roll(p, mean, count, win):
    return mean + (p - mean) / float(win if win <= count else count + 1)


def annotate(img: Image.Image, detections) -> bytes:
    """JPEG bytes with detection boxes drawn (in memory only)."""
    im = img.convert("RGB").copy()
    d = ImageDraw.Draw(im)
    for conf, (x1, y1, x2, y2) in detections:
        if conf >= PARAMS["VISUALIZATION_THRESH"]:
            d.rectangle([x1, y1, x2, y2], outline=(255, 40, 40), width=4)
            d.text((x1 + 4, max(0, y1 - 14)), f"{conf:.2f}", fill=(255, 40, 40))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return buf.getvalue()
