# CUDA service checklist

1. Inspect the GPU, free VRAM and driver on the deployment host. Check the model library,
   wheel, Python and CUDA compatibility before locking dependencies. Record tested versions.
   Do not add a GPU stack to the shared template.
2. Start with one inference process per assigned GPU and one concurrent batch. Set device
   visibility before launch. Load in the serving process. Avoid fork with initialized CUDA.
   For PyTorch multiprocessing use spawn or forkserver. Do not use the CPU worker pool for GPU work.
3. Bound batch size, sequence length and memory. Keep queue time separate from device time.
   Use device events or synchronized benchmark boundaries for asynchronous kernels.
4. Measure after warmup. Record cold start, p50/p95, throughput, peak VRAM and OOM count.
   Reduce batch size before adding replicas. Check readiness and recovery after an OOM.
5. Keep GPU tests opt-in. Confirm the selected device and run a small known input on the
   target host before claiming GPU support. Keep model weights outside Git and image layers.

See [PyTorch multiprocessing](https://docs.pytorch.org/docs/stable/notes/multiprocessing.html)
and [device timing](https://docs.pytorch.org/docs/stable/notes/cuda.html).
