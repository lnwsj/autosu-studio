"""Quick sanity-check for VRAM-aware model selection."""
import sys
sys.stdout.reconfigure(encoding="utf-8")

from app.config import settings
print("default whisper_model:", settings.whisper_model)
print("pathumma dir:", settings.pathumma_models_dir)

from app.core.autosu_settings import AutoSuSettings
s = AutoSuSettings()
print("AutoSuSettings.model_name default:", s.model_name)

from app.core.autosu_engine import _check_vram_available, _pick_model_for_vram, _MODEL_VRAM_MB
free, total = _check_vram_available()
print(f"VRAM free={free:.0f} MB / total={total:.0f} MB")
print()
print("VRAM-aware model selection:")
for model in ["pathumma", "large", "medium", "small", "tiny"]:
    picked, note = _pick_model_for_vram(model, free)
    mark = "[OK]" if picked == model else ("[FB]" if note.startswith("requested") else "[--]")
    print(f"  {mark} request={model:10s} -> use={picked:10s} (need={_MODEL_VRAM_MB[model]} MB)  {note}")