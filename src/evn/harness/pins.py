"""The pinned model and decoding budget every harness command uses by default."""

MODEL = "Qwen/Qwen3-8B"
REVISION = "b968826d9c46dd6066d109eabc6255188de91218"
DECODE_BUDGET = 256
"""New tokens allowed per generation; tool calls need about 30-80, so none are cut off."""
GPU_TYPE = "NVIDIA A100-SXM4-40GB"
"""The GPU every study run uses (ADR-0006); `evn-colab up` refuses any other."""
KV_BYTES_PER_TOKEN = 147_456
"""Qwen3-8B in bf16: 36 layers x 8 KV heads x 128 dims x keys and values x 2 bytes (#3)."""
