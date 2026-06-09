# Third-party dependencies

## llama.cpp (optional — for GGUF export)

Not included in this repo (large). To enable GGUF conversion:

```bash
git clone --depth 1 https://github.com/ggerganov/llama.cpp.git third_party/llama.cpp
```

See `ml/export/merge_and_gguf.py` for convert script paths.
