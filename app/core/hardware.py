"""Hardware detection and runtime profile selection for local LLM inference.

Detects available system RAM, physical CPU cores, and GPU capabilities (NVIDIA via
nvidia-smi, Apple Silicon Metal via platform detection). Selects an optimal runtime profile
from config/hardware_profiles.yaml and passes tuned options to Ollama dynamically per request.
"""

from dataclasses import dataclass, field
import logging
import os
from pathlib import Path
import platform
import shutil
import subprocess
from typing import Any, Dict, Optional
import psutil
import yaml

logger = logging.getLogger(__name__)

PROFILES_CONFIG_PATH = Path("config/hardware_profiles.yaml")


@dataclass
class HardwareInfo:
    """Snapshot of host machine hardware resources."""
    total_ram_gb: float
    available_ram_gb: float
    cpu_physical_cores: int
    cpu_threads_suggested: int
    has_gpu: bool
    gpu_name: Optional[str] = None
    gpu_vram_gb: float = 0.0
    is_apple_silicon: bool = False
    is_forced_cpu: bool = False


@dataclass
class HardwareProfile:
    """Configuration profile containing Ollama options and runtime overrides."""
    name: str
    description: str
    options: Dict[str, Any] = field(default_factory=dict)
    runtime_overrides: Dict[str, Any] = field(default_factory=dict)


_CACHED_HARDWARE_INFO: Optional[HardwareInfo] = None
_CACHED_ACTIVE_PROFILE: Optional[HardwareProfile] = None


def detect_hardware(force_cpu: Optional[bool] = None, reload: bool = False) -> HardwareInfo:
    """Detects host RAM, CPU physical cores, and GPU availability. Caches result to avoid subprocess calls."""
    global _CACHED_HARDWARE_INFO
    if _CACHED_HARDWARE_INFO is not None and not reload and force_cpu is None:
        return _CACHED_HARDWARE_INFO

    # 1. Determine CPU force override
    if force_cpu is None:
        env_force = os.environ.get("FORCE_CPU", "").strip().lower()
        cuda_vis = os.environ.get("CUDA_VISIBLE_DEVICES", None)
        is_forced_cpu = (
            env_force in ("1", "true", "yes") or
            (cuda_vis is not None and cuda_vis.strip() in ("", "-1"))
        )
    else:
        is_forced_cpu = force_cpu

    # 2. RAM metrics
    vmem = psutil.virtual_memory()
    total_ram_gb = round(vmem.total / (1024 ** 3), 2)
    available_ram_gb = round(vmem.available / (1024 ** 3), 2)

    # 3. CPU Physical Cores & Recommended Inference Threads
    cores = psutil.cpu_count(logical=False) or os.cpu_count() or 1
    cpu_threads_suggested = max(1, cores - 1)

    # 4. GPU Detection (NVIDIA or Apple Silicon)
    has_gpu = False
    gpu_name: Optional[str] = None
    gpu_vram_gb = 0.0
    is_apple_silicon = False

    if not is_forced_cpu:
        # Check NVIDIA GPU via nvidia-smi
        if shutil.which("nvidia-smi") is not None:
            try:
                cmd = ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=8, check=True)
                lines = [ln.strip() for ln in proc.stdout.strip().splitlines() if ln.strip()]
                if lines:
                    parts = [p.strip() for p in lines[0].split(",")]
                    gpu_name = parts[0]
                    vram_mb = float(parts[1]) if len(parts) > 1 else 0.0
                    gpu_vram_gb = round(vram_mb / 1024.0, 2)
                    has_gpu = True
            except Exception as e:
                logger.debug("nvidia-smi detection failed or timed out: %s", e)

        # Check Apple Silicon (macOS Metal unified memory)
        if not has_gpu and platform.system() == "Darwin":
            machine = platform.machine().lower()
            processor = platform.processor().lower()
            if "arm" in machine or "arm" in processor:
                is_apple_silicon = True
                has_gpu = True
                gpu_name = f"Apple Silicon ({platform.processor() or 'M-Series'})"
                # Metal allocates up to ~75% of unified system memory for GPU
                gpu_vram_gb = round(total_ram_gb * 0.75, 2)

    info = HardwareInfo(
        total_ram_gb=total_ram_gb,
        available_ram_gb=available_ram_gb,
        cpu_physical_cores=cores,
        cpu_threads_suggested=cpu_threads_suggested,
        has_gpu=has_gpu,
        gpu_name=gpu_name,
        gpu_vram_gb=gpu_vram_gb,
        is_apple_silicon=is_apple_silicon,
        is_forced_cpu=is_forced_cpu,
    )
    if force_cpu is None:
        _CACHED_HARDWARE_INFO = info
    return info


def load_hardware_profiles(config_path: str | Path = PROFILES_CONFIG_PATH) -> Dict[str, HardwareProfile]:
    """Loads profiles from YAML file."""
    path = Path(config_path)
    if not path.exists():
        alt_path = Path(__file__).resolve().parent.parent.parent / "config" / "hardware_profiles.yaml"
        if alt_path.exists():
            path = alt_path
        else:
            raise FileNotFoundError(f"Hardware profiles YAML not found at {path} or {alt_path}")

    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    profiles: Dict[str, HardwareProfile] = {}
    for key, p_data in data.get("profiles", {}).items():
        profiles[key] = HardwareProfile(
            name=key,
            description=p_data.get("description", ""),
            options=dict(p_data.get("options", {})),
            runtime_overrides=dict(p_data.get("runtime_overrides", {})),
        )
    return profiles


def select_profile(
    hardware_info: HardwareInfo,
    profiles: Dict[str, HardwareProfile],
    profile_override: Optional[str] = None,
) -> HardwareProfile:
    """Selects the best runtime profile matching detected hardware constraints.
    
    Priority Rules:
    1. Explicit override (via parameter or HARDWARE_PROFILE environment variable).
    2. GPU active and not forced CPU:
       - VRAM >= 6.0 GB -> gpu_full
       - VRAM < 6.0 GB  -> gpu_partial
    3. CPU-only or forced CPU:
       - available_ram < 6.0 GB or total_ram < 6.0 GB -> low_ram
       - available_ram >= 6.0 GB                      -> cpu_light
    """
    override = profile_override or os.environ.get("HARDWARE_PROFILE")
    if override and override in profiles:
        selected = profiles[override]
        logger.info("Hardware profile override selected via environment/config: %s", selected.name)
        return selected

    if hardware_info.has_gpu and not hardware_info.is_forced_cpu:
        if hardware_info.gpu_vram_gb >= 6.0:
            selected_name = "gpu_full"
        else:
            selected_name = "gpu_partial"
    else:
        # CPU-only execution path
        if hardware_info.available_ram_gb < 6.0 or hardware_info.total_ram_gb < 6.0:
            selected_name = "low_ram"
        else:
            selected_name = "cpu_light"

    selected = profiles.get(selected_name, profiles.get("cpu_light"))
    return selected


def get_active_hardware_profile(reload: bool = False) -> HardwareProfile:
    """Returns the globally active hardware profile, dynamically injecting threads."""
    global _CACHED_HARDWARE_INFO, _CACHED_ACTIVE_PROFILE
    if _CACHED_ACTIVE_PROFILE is None or reload:
        _CACHED_HARDWARE_INFO = detect_hardware()
        profiles = load_hardware_profiles()
        profile = select_profile(_CACHED_HARDWARE_INFO, profiles)

        # Clone and inject dynamic physical core thread count
        active_options = dict(profile.options)
        if "num_thread" not in active_options:
            active_options["num_thread"] = _CACHED_HARDWARE_INFO.cpu_threads_suggested

        _CACHED_ACTIVE_PROFILE = HardwareProfile(
            name=profile.name,
            description=profile.description,
            options=active_options,
            runtime_overrides=dict(profile.runtime_overrides),
        )
    return _CACHED_ACTIVE_PROFILE


def reset_hardware_profile_cache() -> None:
    """Resets cached profile and hardware info (primarily for testing)."""
    global _CACHED_HARDWARE_INFO, _CACHED_ACTIVE_PROFILE
    _CACHED_HARDWARE_INFO = None
    _CACHED_ACTIVE_PROFILE = None
