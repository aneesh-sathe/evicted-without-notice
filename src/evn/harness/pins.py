"""The pinned model and decoding budget every harness command uses by default."""

MODEL = "Qwen/Qwen3-8B"
REVISION = "b968826d9c46dd6066d109eabc6255188de91218"
DECODE_BUDGET = 256
"""New tokens allowed per generation; tool calls need about 30-80, so none are cut off."""
