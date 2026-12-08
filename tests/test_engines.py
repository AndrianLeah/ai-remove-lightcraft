"""The FLUX prompt cache, without FLUX: a prompt encoded once, a cut-short cache file encoded again, written whole."""
import contextlib
import json
import sys
import types
from pathlib import Path

import engines


class Torch:
    """What embeddings() asks of PyTorch, writing JSON instead of tensors."""
    bfloat16 = "bf16"
    no_grad = staticmethod(contextlib.nullcontext)

    @staticmethod
    def save(obj, f):
        Path(f).write_text(json.dumps(obj))

    @staticmethod
    def load(f):
        return json.loads(Path(f).read_text())


def test_prompt_cache(tmp_path, monkeypatch):
    encoded = []

    def pipeline(*a, **k):
        encoded.append(1)
        return types.SimpleNamespace(encode_prompt=lambda **k: ("PE", "POOLED", None))

    monkeypatch.setattr(engines.mf, "models_dir", lambda: tmp_path)
    monkeypatch.setitem(sys.modules, "diffusers",
                        types.SimpleNamespace(FluxFillPipeline=types.SimpleNamespace(from_pretrained=pipeline)))
    flux = types.SimpleNamespace(torch=Torch, repo="flux")
    quiet = lambda *a: None  # noqa: E731

    first = engines.FLUX.embeddings(flux, "a wooden bench", log=quiet)
    assert first["prompt_embeds"] == "PE" and first["pooled"] == "POOLED" and len(encoded) == 1
    (f,) = (tmp_path / "flux_prompts").iterdir()
    assert f.suffix == ".pt"
    assert engines.FLUX.embeddings(flux, "a wooden bench", log=quiet)["prompt"] == "a wooden bench"
    assert len(encoded) == 1  # from the cache

    f.write_text('{"cut sh')  # a run stopped while an older version wrote it
    assert engines.FLUX.embeddings(flux, "a wooden bench", log=quiet)["pooled"] == "POOLED"
    assert len(encoded) == 2 and json.loads(f.read_text())["pooled"] == "POOLED"
    assert [p.name for p in (tmp_path / "flux_prompts").iterdir()] == [f.name]


def test_out_of_memory_told_apart_without_pytorch():
    assert engines._out_of_memory(RuntimeError("HIP out of memory. Tried to allocate 20.00 MiB"))
    assert engines._out_of_memory(RuntimeError("CUDA out of memory."))
    assert not engines._out_of_memory(ValueError("a bug"))
