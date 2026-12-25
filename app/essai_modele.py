"""Charge un modèle de transcription dans un processus séparé et lui fait lire deux secondes de bruit."""
import sys
from pathlib import Path
import numpy as np
import sherpa_onnx as so

d = Path(sys.argv[1])
x = (np.random.RandomState(0).randn(32000) * 0.01).astype("float32")
if (d / "joiner.int8.onnx").exists():
    r = so.OfflineRecognizer.from_transducer(str(d / "encoder.int8.onnx"), str(d / "decoder.int8.onnx"), str(d / "joiner.int8.onnx"),
                                             str(d / "tokens.txt"), num_threads=2, model_type="nemo_transducer")
else:
    r = so.OfflineRecognizer.from_cohere_transcribe(str(d / "encoder.int8.onnx"), str(d / "decoder.int8.onnx"), str(d / "tokens.txt"),
                                                    num_threads=2, language="fr")
s = r.create_stream()
s.accept_waveform(16000, x)
r.decode_stream(s)
print("ESSAI-OK", flush=True)
