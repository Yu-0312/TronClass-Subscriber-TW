# Runtime notices

Kedu is an independent student tool. The project does not include university course data. Runtime dependencies retain their own license terms. Exact Python package versions are supplied alongside the application and notices are installed under the bundled site-packages directory.

* [CPython](https://www.python.org/downloads/) and [python-build-standalone](https://github.com/astral-sh/python-build-standalone). PSF license files are included in Python distributions.
* [Whisper](https://github.com/openai/whisper/blob/main/LICENSE) by OpenAI. MIT. The desktop packages include converted base model weights from [MLX Community](https://huggingface.co/mlx-community/whisper-base-mlx/tree/1e3e249fb8d01c655324bd6841b1deadffd6d04c) or [SYSTRAN](https://huggingface.co/Systran/faster-whisper-base/tree/ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66).
* [FFmpeg](https://ffmpeg.org/legal.html) is used as a standalone process. See the executable's version, configuration and license with its -version and -L switches. Binaries distributed by [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) are subject to their respective FFmpeg build licenses. See [upstream releases and source](https://ffmpeg.org/releases/).
* [yt-dlp](https://github.com/yt-dlp/yt-dlp), [OpenCC](https://github.com/BYVoid/OpenCC), [Playwright](https://github.com/microsoft/playwright-python), [MLX](https://github.com/ml-explore/mlx), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [cryptography](https://github.com/pyca/cryptography), [PyNaCl](https://github.com/pyca/pynacl) and other bundled dependencies retain their included notices. Chrome and optional generative models are not bundled.

## Optional local summarization

The desktop app can download [Qwen3-4B-GGUF](https://huggingface.co/Qwen/Qwen3-4B-GGUF/tree/bc640142c66e1fdd12af0bd68f40445458f3869b) (Q4_K_M, [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0)) and the official [llama.cpp b13648 release](https://github.com/ggml-org/llama.cpp/releases/tag/b13648) ([MIT](https://github.com/ggml-org/llama.cpp/blob/b13648/LICENSE)). Windows runtime components retain their respective licenses, including the [LLVM license](https://llvm.org/LICENSE.txt). These optional downloads are separate from the two desktop archives.
