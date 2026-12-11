"""Smoke-test a page through vLLM; works with Python's standard library on Ceres."""
import argparse
import base64
import json
import mimetypes
import os
from pathlib import Path
import urllib.request
import xml.etree.ElementTree as ET

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("image", type=Path)
parser.add_argument("--base-url", default="http://192.168.68.70:8002/v1")
parser.add_argument("--output", type=Path, default=Path("vllm-document.json"))
args = parser.parse_args()
base = args.base_url.rstrip("/")
headers = {"Content-Type": "application/json"}
if os.environ.get("VLLM_API_KEY"):
    headers["Authorization"] = "Bearer " + os.environ["VLLM_API_KEY"]


def request(url, body=None):
    req = urllib.request.Request(
        url, headers=headers,
        data=None if body is None else json.dumps(body).encode(),
    )
    return urllib.request.urlopen(req, timeout=300)


with request(base.removesuffix("/v1") + "/health") as response:
    print("Health:", response.status)
with request(base + "/models") as response:
    model = json.load(response)["data"][0]["id"]
mime = mimetypes.guess_type(args.image.name)[0] or "image/png"
image_url = "data:" + mime + ";base64," + base64.b64encode(args.image.read_bytes()).decode()
body = {
    "model": model,
    "messages": [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": image_url}},
        {"type": "text", "text": "<doclang>"},
    ]}],
    "temperature": 0, "max_tokens": 16384, "skip_special_tokens": False,
}
with request(base + "/chat/completions", body) as response:
    result = json.load(response)
args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
choice = result["choices"][0]
if choice["finish_reason"] != "stop":
    raise SystemExit("Incomplete generation: " + str(choice["finish_reason"]))
root = ET.fromstring(choice["message"]["content"])
if root.tag != "doclang":
    raise SystemExit("Expected a DocLang document")
print("Model:", model)
print("Complete DocLang; usage:", result["usage"])
print("Saved:", args.output)
