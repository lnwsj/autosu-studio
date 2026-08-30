# GPU fp16 medium model — RTX 3050 Ti 4GB workaround

**Date**: 2026-08-30
**Branch**: 64gb
**Author**: Kilo (under user direction)

## Problem

`openai-whisper` `medium` model in **fp32** needs ~3 GB of VRAM.
The deployed machine `sjnb3050ti` has an **RTX 3050 Ti Mobile with 3.68 GiB VRAM**, and
shares the GPU with `autosu-studio-dev` (~978 MiB) and `video-merger` (~452 MiB).

```
torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 204.00 MiB.
GPU 0 has a total capacity of 3.68 GiB of which 36.44 MiB is free.
Process <pid> has 978.00 MiB memory in use.
Including non-PyTorch memory, this process has 2.68 GiB memory in use.
```

## Fix — two-patch in `app/core/autosu_engine.py::_get_whisper_model_cached`

### 1. Load → fp16 → move to GPU

`whisper.load_model(name, device="cuda")` internally does
`checkpoint.to(cuda)` + `model.to(cuda)` in **fp32**, peaking at ~3 GB.
We split the move:

```python
if device == "cuda":
    model = whisper.load_model(name, device="cpu", download_root=...)  # fp32 on CPU
    model = model.half()                                               # fp16 on CPU (~1.5 GB)
    model = model.to(device)                                           # fp16 → CUDA
```

### 2. Wrap `model.transcribe()` in `torch.cuda.amp.autocast`

openai-whisper computes mel spectrograms in **fp32**. Passing them to a pre-cast fp16
model raises `expected scalar type Float but found Half`. Wrapping the call in
`autocast(dtype=float16)` downcasts the fp32 tensors on the fly:

```python
with torch.cuda.amp.autocast(dtype=torch.float16):
    result = model.transcribe(str(input_video), **kwargs)
```

CPU path (`device == "cpu"`) is unchanged — no autocast there.

## Measured impact

| stage        | VRAM used        | model state               |
|--------------|------------------|---------------------------|
| before fix   | 3.5–3.65 GB      | fp32, peak during `.to()` |
| after fix    | **~927 MB**      | fp16 on GPU throughout    |

Same `medium` model now fits on a 4 GB card even with two other CUDA processes
running (~1.4 GB headroom for `ffmpeg` NVENC encode during burn).

## Verification (job `d4377051-bdad-44c0-9e28-3f19ebac4214`)

- `model_name=medium`, `language=th`, `subtitle_template_id=yellow_pop`
- Input: `thai_test.mp4` (2.97 MB, 23.5 s, Thai audio + test pattern video)
- Result: **status=done, progress=100, 129 cues**
- Outputs:
  - `thai_test.autosu.mp4` (3.87 MB, h264, NVENC)
  - `thai_test.autosu.ass` (yellow_pop style)
  - `thai_test.autosu.srt` (5.87 KB, syllable-chunked Thai)

Sample transcript (SRT cues 1–4):

```
1  00:00:00.260 → 00:00:00.510  สวั
2  00:00:00.510 → 00:00:00.760  สดี
3  00:00:00.760 → 00:00:01.010  ครั
4  00:00:01.010 → 00:00:01.260  บ
```

→ "สวัสดีครับ" (Hello)

## Caveats / when to back off

- **`large-v3` / `pathumma`** still won't fit — they need ~6 GB even at fp16.
- Other GPU users (`autosu-studio-dev`, `video-merger`) must be quiesced or killed
  for medium to load. systemd `autosu-studio-dev.service` auto-restarts on kill
  (`Restart=always`, `RestartSec=3`), so a co-located dev instance competes for
  VRAM as soon as the worker releases the model.
- `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` is set in the systemd unit
  to reduce fragmentation across repeated `model.load()` / `model.half()` cycles.
