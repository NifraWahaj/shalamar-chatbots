"""A stand-in Piper voice for TESTS ONLY: same inputs, outputs and config as a
real Piper model (ur_PK-fasih-medium), but it plays a short tone per phoneme
instead of speech. It lets the whole pipeline (eSpeak Urdu phonemes -> ONNX ->
Opus -> voice note) run where the real 63 MB model can't be downloaded.
Its audio must never be shipped: the cache key is different from any real voice.
"""

import json
from pathlib import Path

import numpy as np


def make_standin_voice(directory: Path) -> Path:
    import onnx
    from onnx import TensorProto, helper, numpy_helper
    from piper.phoneme_ids import DEFAULT_PHONEME_ID_MAP

    sr, per = 22050, 1100  # 50 ms per phoneme id
    k = np.arange(per, dtype=np.float32)
    window = (0.5 - 0.5 * np.cos(2 * np.pi * k / per)).astype(np.float32)
    nodes = [
        helper.make_node("Cast", ["input"], ["ids"], to=TensorProto.FLOAT),
        helper.make_node("Reshape", ["ids", "col"], ["ids_col"]),             # [N,1]
        helper.make_node("Mul", ["ids_col", "hz_per_id"], ["f0"]),
        helper.make_node("Add", ["f0", "base_hz"], ["freq"]),                 # [N,1]
        helper.make_node("Mul", ["freq", "phase_step"], ["phase"]),           # [N,per]
        helper.make_node("Sin", ["phase"], ["tone"]),
        helper.make_node("Mul", ["tone", "window"], ["shaped"]),
        helper.make_node("Mul", ["shaped", "gain"], ["scaled"]),
        helper.make_node("Reshape", ["scaled", "out_shape"], ["output"]),     # [1,1,N*per]
    ]
    inits = [
        numpy_helper.from_array(np.array([-1, 1], dtype=np.int64), "col"),
        numpy_helper.from_array(np.array([3.0], dtype=np.float32), "hz_per_id"),
        numpy_helper.from_array(np.array([140.0], dtype=np.float32), "base_hz"),
        numpy_helper.from_array((2 * np.pi * k / sr).reshape(1, per).astype(np.float32), "phase_step"),
        numpy_helper.from_array(window.reshape(1, per), "window"),
        numpy_helper.from_array(np.array([0.3], dtype=np.float32), "gain"),
        numpy_helper.from_array(np.array([1, 1, -1], dtype=np.int64), "out_shape"),
    ]
    graph = helper.make_graph(
        nodes, "standin_piper_voice",
        [helper.make_tensor_value_info("input", TensorProto.INT64, [1, None]),
         helper.make_tensor_value_info("input_lengths", TensorProto.INT64, [1]),
         helper.make_tensor_value_info("scales", TensorProto.FLOAT, [3])],
        [helper.make_tensor_value_info("output", TensorProto.FLOAT, [1, 1, None])],
        inits)
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
    model.ir_version = 8
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "standin_ur-test-tones.onnx"
    onnx.save(model, str(path))
    cfg = {"audio": {"sample_rate": sr}, "espeak": {"voice": "ur"}, "phoneme_type": "espeak",
           "num_symbols": 256, "num_speakers": 1, "phoneme_id_map": DEFAULT_PHONEME_ID_MAP,
           "inference": {"noise_scale": 0.667, "length_scale": 1, "noise_w": 0.8},
           "language": {"code": "ur_PK"}, "dataset": "STAND-IN TEST TONES (not speech)"}
    Path(str(path) + ".json").write_text(json.dumps(cfg), encoding="utf-8")
    return path
