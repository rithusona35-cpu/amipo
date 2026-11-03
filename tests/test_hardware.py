"""Unit tests for hardware detection and runtime profile selection."""

import os
import pytest
from unittest.mock import patch, MagicMock

from app.core.hardware import (
    HardwareInfo,
    detect_hardware,
    load_hardware_profiles,
    select_profile,
    get_active_hardware_profile,
    reset_hardware_profile_cache,
)


@pytest.fixture(autouse=True)
def clean_hardware_state():
    """Resets cached hardware profile before and after each test."""
    reset_hardware_profile_cache()
    # Clean env vars that might interfere
    old_hp = os.environ.pop("HARDWARE_PROFILE", None)
    old_fc = os.environ.pop("FORCE_CPU", None)
    yield
    reset_hardware_profile_cache()
    if old_hp is not None:
        os.environ["HARDWARE_PROFILE"] = old_hp
    if old_fc is not None:
        os.environ["FORCE_CPU"] = old_fc


def test_select_profile_gpu_full():
    """Verifies that a GPU with >= 6 GB VRAM selects gpu_full profile."""
    profiles = load_hardware_profiles()
    hw = HardwareInfo(
        total_ram_gb=16.0,
        available_ram_gb=12.0,
        cpu_physical_cores=8,
        cpu_threads_suggested=7,
        has_gpu=True,
        gpu_name="NVIDIA RTX 4070",
        gpu_vram_gb=12.0,
    )
    profile = select_profile(hw, profiles)
    assert profile.name == "gpu_full"
    assert profile.options["num_gpu"] in (32, 99)
    assert profile.options["num_ctx"] >= 2560


def test_select_profile_gpu_partial():
    """Verifies that a GPU with < 6 GB VRAM selects gpu_partial profile."""
    profiles = load_hardware_profiles()
    hw = HardwareInfo(
        total_ram_gb=16.0,
        available_ram_gb=10.0,
        cpu_physical_cores=6,
        cpu_threads_suggested=5,
        has_gpu=True,
        gpu_name="NVIDIA GTX 1650",
        gpu_vram_gb=4.0,
    )
    profile = select_profile(hw, profiles)
    assert profile.name == "gpu_partial"
    assert profile.options["num_gpu"] == 20
    assert profile.options["num_ctx"] < 4096


def test_select_profile_cpu_light():
    """Verifies that CPU-only system with >= 6 GB available RAM selects cpu_light."""
    profiles = load_hardware_profiles()
    hw = HardwareInfo(
        total_ram_gb=16.0,
        available_ram_gb=8.0,
        cpu_physical_cores=8,
        cpu_threads_suggested=7,
        has_gpu=False,
    )
    profile = select_profile(hw, profiles)
    assert profile.name == "cpu_light"
    assert profile.options["num_gpu"] == 0
    assert profile.runtime_overrides["lazy_embeddings"] is False


def test_select_profile_low_ram():
    """Verifies that system with < 6 GB available RAM selects low_ram profile."""
    profiles = load_hardware_profiles()
    hw = HardwareInfo(
        total_ram_gb=8.0,
        available_ram_gb=4.5,
        cpu_physical_cores=4,
        cpu_threads_suggested=3,
        has_gpu=False,
    )
    profile = select_profile(hw, profiles)
    assert profile.name == "low_ram"
    assert profile.options["num_gpu"] == 0
    assert profile.options["num_ctx"] <= 2048
    assert profile.runtime_overrides["retrieval_k"] == 2
    assert profile.runtime_overrides["lazy_embeddings"] is True


def test_profile_override_via_env():
    """Verifies that HARDWARE_PROFILE environment variable overrides auto-detection."""
    profiles = load_hardware_profiles()
    hw = HardwareInfo(
        total_ram_gb=32.0,
        available_ram_gb=28.0,
        cpu_physical_cores=16,
        cpu_threads_suggested=15,
        has_gpu=True,
        gpu_name="NVIDIA RTX 4090",
        gpu_vram_gb=24.0,
    )
    os.environ["HARDWARE_PROFILE"] = "low_ram"
    profile = select_profile(hw, profiles)
    assert profile.name == "low_ram"


def test_forced_cpu_ignores_gpu():
    """Verifies that FORCE_CPU=1 causes CPU-based profile selection even if GPU exists."""
    profiles = load_hardware_profiles()
    hw = HardwareInfo(
        total_ram_gb=16.0,
        available_ram_gb=10.0,
        cpu_physical_cores=8,
        cpu_threads_suggested=7,
        has_gpu=True,
        gpu_name="NVIDIA RTX 3050",
        gpu_vram_gb=6.0,
        is_forced_cpu=True,
    )
    profile = select_profile(hw, profiles)
    assert profile.name == "cpu_light"
    assert profile.options["num_gpu"] == 0


def test_dynamic_thread_injection():
    """Verifies that get_active_hardware_profile dynamically injects num_thread."""
    with patch("app.core.hardware.detect_hardware") as mock_det:
        mock_det.return_value = HardwareInfo(
            total_ram_gb=16.0,
            available_ram_gb=12.0,
            cpu_physical_cores=12,
            cpu_threads_suggested=11,
            has_gpu=False,
        )
        reset_hardware_profile_cache()
        profile = get_active_hardware_profile()
        assert profile.name == "cpu_light"
        assert profile.options["num_thread"] == 11
