import base64
import io
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
from pathlib import Path
from time import perf_counter, sleep
from urllib.error import URLError
from urllib.request import OpenerDirector, ProxyHandler, Request, build_opener


RUNTIME = Path(sys.prefix) / "share" / "local-gui-agent"
MODEL = "Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf"
PROJECTOR = "mmproj-Qwen2.5-VL-3B-Instruct-Q8_0.gguf"
GPU = "RTX 4060"
STARTUP_TIMEOUT = 75
INFERENCE_TIMEOUT = 35


class LocalVision:
    """An owned, loopback-only llama-server process using the Conda environment's CUDA runtime."""

    def __init__(self, log_path):
        self.log_path = log_path
        self.client: OpenerDirector = build_opener(ProxyHandler({}))
        self.api_key = secrets.token_urlsafe(32)
        self.stop_sampling = threading.Event()
        self.peak_gpu_mib = None
        self.process = None
        self.sampler = None

    def __enter__(self):
        executable = RUNTIME / "bin" / "llama-server.exe"
        files = (executable, RUNTIME / MODEL, RUNTIME / PROJECTOR)
        missing = [str(path) for path in files if not path.is_file()]
        if missing:
            raise RuntimeError("本地 CUDA 视觉模型缺少文件：" + "、".join(missing))
        device_list = subprocess.check_output([str(executable), "--list-devices"], cwd=executable.parent,
                                              text=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
        if not any("CUDA0" in line and GPU in line for line in device_list.splitlines()):
            raise RuntimeError("llama.cpp 未找到本机 RTX 4060 CUDA 设备。")
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        self.base_url = f"http://127.0.0.1:{port}"
        command = [str(executable), "--host", "127.0.0.1", "--port", str(port),
                   "--model", str(files[1]), "--mmproj", str(files[2]),
                   "--device", "CUDA0", "--n-gpu-layers", "99", "--ctx-size", "4096",
                   "--fit", "off", "--image-min-tokens", "1024", "--parallel", "1", "--no-ui",
                   "--verbosity", "4"]
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        environment = {**os.environ, "LLAMA_API_KEY": self.api_key}
        with self.log_path.open("wb") as output:
            self.process = subprocess.Popen(command, cwd=executable.parent, stdout=output,
                                            stderr=subprocess.STDOUT, env=environment,
                                            creationflags=subprocess.CREATE_NO_WINDOW)
        self.sampler = threading.Thread(target=self.sample_gpu, daemon=True)
        self.sampler.start()
        try:
            self.wait_for_model()
        except BaseException:
            self.close()
            raise
        return self

    def wait_for_model(self):
        deadline = perf_counter() + STARTUP_TIMEOUT
        while perf_counter() < deadline and self.process.poll() is None:
            try:
                request = Request(self.base_url + "/health", headers={"Authorization": f"Bearer {self.api_key}"})
                with self.client.open(request, timeout=2) as response:
                    ready = json.load(response).get("status") == "ok"
            except (URLError, TimeoutError):
                ready = False
            if ready:
                log = self.log_path.read_text(encoding="utf-8", errors="replace")
                if not any("CUDA0" in line and ("buffer" in line or "using device" in line)
                           for line in log.splitlines()):
                    raise RuntimeError(f"未确认模型已加载到 RTX 4060。查看 {self.log_path}")
                return
            sleep(0.25)
        raise RuntimeError(f"本地视觉模型启动失败或超时。查看 {self.log_path}")

    def complete(self, image, prompt, schema=None):
        pixels = io.BytesIO()
        image.save(pixels, format="PNG")
        data_url = "data:image/png;base64," + base64.b64encode(pixels.getvalue()).decode("ascii")
        payload = {
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": data_url}},
                {"type": "text", "text": prompt},
            ]}],
            "temperature": 0,
            "max_tokens": 160,
        }
        if schema is not None:
            payload["response_format"] = {"type": "json_schema", "schema": schema}
        request = Request(self.base_url + "/v1/chat/completions", json.dumps(payload).encode("utf-8"),
                          {"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"})
        started = perf_counter()
        try:
            with self.client.open(request, timeout=INFERENCE_TIMEOUT) as response:
                result = json.load(response)
            text = result["choices"][0]["message"]["content"]
        except (URLError, OSError, ValueError, KeyError, IndexError) as error:
            raise RuntimeError(f"本地推理失败。查看 {self.log_path}：{error}") from error
        return text, round((perf_counter() - started) * 1000, 1)

    def sample_gpu(self):
        query = ["nvidia-smi", "--id=0", "--query-gpu=memory.used", "--format=csv,noheader,nounits"]
        while not self.stop_sampling.is_set():
            try:
                output = subprocess.check_output(query, text=True, timeout=2,
                                                 creationflags=subprocess.CREATE_NO_WINDOW)
                usage = int(output.strip())
            except (OSError, ValueError, subprocess.SubprocessError):
                return
            self.peak_gpu_mib = max(self.peak_gpu_mib or 0, usage)
            self.stop_sampling.wait(0.35)

    def close(self):
        self.stop_sampling.set()
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=10)
        if self.sampler is not None:
            self.sampler.join(timeout=3)

    def __exit__(self, *_):
        self.close()
