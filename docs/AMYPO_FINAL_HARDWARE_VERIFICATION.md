# AMYPO PS7 — Final Hardware Verification (GPU & CPU-Only)

> Detailed raw measurements are preserved in [AMYPO_CPU_LOW_MEMORY_VERIFICATION.md](AMYPO_CPU_LOW_MEMORY_VERIFICATION.md).

## 1. Test Host
- **CPU**: `12th Gen Intel(R) Core(TM) i5-12450HX` (`8` physical cores / `12` threads)
- **Physical RAM**: `15.71 GiB` (**not** an 8 GB physical RAM machine)
- **GPUs**: `NVIDIA GeForce RTX 3050 6GB Laptop GPU` (`6,144 MiB` VRAM) + `Intel(R) UHD Graphics` (`Driver 32.0.101.7026`)
- **Runtime**: `Ollama 0.20.5` (`institution-qa:latest`, ID `0f1444796710`), Python `3.11.9` (`.venv-py311`)

## 2. Measured Comparison: GPU-Assisted vs CPU-Only
| Metric | `gpu_full` (`START_AMYPO.ps1`) | `cpu_only` (`START_AMYPO_CPU.ps1`) |
|---|---|---|
| **`ollama ps` Processor** | `18%/82% CPU/GPU` (`2.6 GB`, `ctx=4096`) | **`100% CPU`** (`2.1 GB`, `ctx=4096`) |
| **NVIDIA VRAM / Active Util** | `2,304 MiB` / `45–89%` | **`0 MiB` / `0.0%`** |
| **Peak App Working Set (RSS)** | `0.845 GiB` (paged) | **`2.88 GiB`** (`2,949 MiB`) |
| **Peak App Private Committed** | `7.686 GiB` | **`6.60 GiB`** (`6,760 MiB`, `<7 GiB` budget) |
| **Host RAM Used (Peak / Total)** | `13.28 / 15.71 GiB` | `13.87 / 15.71 GiB` |
| **Uncached Doc QA Latency** | `3.1–4.3 s` | **`46.5–50.9 s`** (`num_thread=7`) |
| **SQL / DB / Auth / OOD Latency** | `20.6–72.3 ms` | **`92.0–1,458.4 ms`** |

## 3. Integrated GPU & 8 GB Host Disclosure
- **Intel UHD (Vulkan)**: `Ollama 0.20.5` ships only an experimental Vulkan runner (`ggml-vulkan.dll`), kept disabled (`OLLAMA_VULKAN=0`) to avoid driver resets and shared-RAM pressure.
- **Physical 8 GB Laptop Caveat**: Although CPU-only private committed memory (`6.60 GiB`) meets the `<7 GiB` application budget, Windows + browser + `6.60 GiB` on an **8 GB total-RAM machine** will page heavily. **12–16 GB RAM** is recommended for smooth CPU-only demos; **`START_AMYPO.ps1` (GPU mode)** is recommended on this RTX 3050 laptop.
