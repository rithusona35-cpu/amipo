"""Unit and property tests for Training Doctor Error Signatures (STEP T9).

Verifies:
1. Every regex pattern in the catalog compiles without syntax errors.
2. All error signature IDs are strictly unique.
3. Priority ordering is monotonic and specific signatures take precedence over general ones.
4. Feeding the real PyTorch 2.6 weights-only unpickling log excerpt matches 'torch_weights_only_unpickling' first.
5. Existing error samples (eval OOM, general OOM, loss NaN, GPU crash, environment) classify correctly.
"""

import re
import pytest

from training.error_signatures import (
    ERROR_SIGNATURES,
    ErrorSignature,
    classify_error_trace,
    get_signatures_by_priority,
)


def test_error_signatures_all_patterns_compile():
    """Asserts that every pattern in every signature compiles with re.compile."""
    for sig in ERROR_SIGNATURES:
        for pat in sig.patterns:
            try:
                compiled = re.compile(pat, re.IGNORECASE)
                assert compiled is not None
            except re.error as exc:
                pytest.fail(f"Pattern '{pat}' in signature '{sig.id}' failed to compile: {exc}")


def test_error_signatures_ids_are_unique():
    """Asserts that all signature IDs are strictly unique across the registry."""
    ids = [sig.id for sig in ERROR_SIGNATURES]
    unique_ids = set(ids)
    assert len(ids) == len(unique_ids), f"Duplicate signature IDs found: {[x for x in ids if ids.count(x) > 1]}"


def test_error_signatures_priority_ordering():
    """Asserts that signatures are correctly sorted by ascending priority number."""
    sorted_sigs = get_signatures_by_priority()
    priorities = [s.priority for s in sorted_sigs]
    assert priorities == sorted(priorities), "Signatures must be ordered in ascending order of priority"
    # Specific unpickling and eval OOM must precede general memory OOM
    id_order = [s.id for s in sorted_sigs]
    assert id_order.index("torch_weights_only_unpickling") < id_order.index("cuda_training_memory_oom")
    assert id_order.index("eval_logits_memory_oom") < id_order.index("cuda_training_memory_oom")


def test_real_log_weights_only_unpickling_classified_first():
    """Feeds the real PyTorch 2.6 log excerpt and asserts 'torch_weights_only_unpickling' is matched first."""
    real_log_excerpt = """
Traceback (most recent call last):
  File "training/train_qlora.py", line 412, in main
    trainer.train(resume_from_checkpoint=checkpoint_dir)
  File "site-packages/transformers/trainer.py", line 1938, in train
    self._load_rng_state(resume_from_checkpoint)
  File "site-packages/transformers/trainer.py", line 2652, in _load_rng_state
    rng_state = torch.load(rng_file)
  File "site-packages/torch/serialization.py", line 1332, in load
    return _load(opened_zipfile, map_location, pickle_module, **pickle_load_args)
  File "site-packages/torch/serialization.py", line 1705, in _load
    unpickler = UnpicklerWrapper(file, **pickle_load_args)
_pickle.UnpicklingError: Weights only load failed. Re-running torch.load with `weights_only=False` will likely succeed, but it can result in arbitrary code execution.
Unsupported global: GLOBAL numpy.core.multiarray._reconstruct was not in safe globals list.
    """
    matched = classify_error_trace(real_log_excerpt)
    assert matched is not None, "Failed to classify weights_only unpickling log trace"
    assert matched["id"] == "torch_weights_only_unpickling"
    assert matched["priority"] == 10
    assert "Weights-Only Unpickling" in matched["title"]
    assert matched["auto"] is None
    assert len(matched["ordered_fixes"]) >= 1


def test_real_log_corrupt_checkpoint_classified_first():
    """Feeds the real checkpoint resume log excerpt and asserts 'corrupt_or_truncated_checkpoint_resume' is matched first."""
    real_log_excerpt = """
Traceback (most recent call last):
  File "training/train_qlora.py", line 477, in train_qlora
    trainer.train(resume_from_checkpoint=resume_from_checkpoint)
  File "transformers/trainer.py", line 2235, in _inner_training_loop
    self._load_optimizer_and_scheduler(resume_from_checkpoint)
  File "transformers/trainer.py", line 3262, in _load_optimizer_and_scheduler
    torch.load(os.path.join(checkpoint, OPTIMIZER_NAME), map_location=map_location)
  File "torch/serialization.py", line 1432, in load
    with _open_zipfile_reader(opened_file) as opened_zipfile:
  File "torch/serialization.py", line 763, in __init__
    super().__init__(torch._C.PyTorchFileReader(name_or_buffer))
RuntimeError: PytorchStreamReader failed reading zip archive: failed finding central directory
    """
    matched = classify_error_trace(real_log_excerpt)
    assert matched is not None, "Failed to classify corrupt checkpoint log trace"
    assert matched["id"] == "corrupt_or_truncated_checkpoint_resume"
    assert matched["priority"] == 12
    assert "Corrupted or Incomplete Checkpoint" in matched["title"]
    assert matched["auto"] is None
    assert len(matched["ordered_fixes"]) >= 1


def test_existing_samples_classify_consistently():
    """Verifies that all standard failure categories classify to their expected signatures."""
    test_cases = [
        (
            "corrupt_or_truncated_checkpoint_resume",
            """FileNotFoundError: [Errno 2] No such file or directory: 'training\\\\runs\\\\run1\\\\checkpoint-50\\\\trainer_state.json'""",
        ),
        (
            "eval_logits_memory_oom",
            """torch.cuda.OutOfMemoryError: CUDA out of memory. Tried to allocate 4.63 GiB (GPU 0; 6.00 GiB total capacity; 1.2 GiB allocated; 4.8 GiB reserved in prediction_step / evaluation_loop)""",
        ),
        (
            "cuda_training_memory_oom",
            """torch.cuda.OutOfMemoryError: CUDA out of memory. Tried to allocate 2.10 GiB during backward() pass.""",
        ),
        (
            "loss_divergence_nan",
            """[INFO] Step 15 | Loss diverged to NaN | loss is nan. Terminating training to prevent checkpoint corruption.""",
        ),
        (
            "gpu_hardware_or_driver_crash",
            """RuntimeError: CUDA error: device-side assert triggered at /pytorch/aten/src/THC/generic/THCTensorCopy.c""",
        ),
        (
            "environment_dependency_missing",
            """ModuleNotFoundError: No module named 'bitsandbytes' in virtual environment .venv-train.""",
        ),
        (
            "export_io_or_disk_full",
            """OSError: [Errno 28] No space left on device while writing adapter_model.safetensors""",
        ),
    ]

    for expected_id, sample_log in test_cases:
        res = classify_error_trace(sample_log)
        assert res is not None, f"Failed to classify log for {expected_id}"
        assert res["id"] == expected_id, f"Expected {expected_id}, but got {res['id']}"

