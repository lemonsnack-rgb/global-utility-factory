import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from google import genai

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
QUEUE_PATH = DATA_DIR / "queue.json"
METRICS_PATH = DATA_DIR / "metrics.json"
TOOLS_DIR = REPO_ROOT / "src" / "pages" / "tools"
ENV_PATH = REPO_ROOT / ".env"

DEFAULT_MODEL = "gemini-3.8-flash"
DEFAULT_BUDGET_CAP_USD = 70.0

# Conservative USD per 1M tokens so the $70 hard cap is strictly respected
MODEL_PRICING_PER_1M: Dict[str, Tuple[float, float]] = {
    "gemini-3.8-flash": (1.50, 7.50),
    "gemini-3.6-flash": (1.50, 7.50),
    "gemini-3.5-flash-lite": (0.40, 2.00),
    "gemini-3.5-flash": (1.50, 9.00),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-pro": (2.50, 15.00),
}


def load_env_safe(env_path: Path = ENV_PATH) -> None:
    """Load .env values without overwriting non-empty environment variables."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
            val = val[1:-1]
        if key and val and not os.environ.get(key):
            os.environ[key] = val


def get_model_name() -> str:
    return os.environ.get("GEMINI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL


def get_budget_cap_usd() -> float:
    raw = os.environ.get("MONTHLY_BUDGET_CAP_USD", str(DEFAULT_BUDGET_CAP_USD)).strip()
    try:
        val = float(raw)
        return val if val > 0 else DEFAULT_BUDGET_CAP_USD
    except ValueError:
        return DEFAULT_BUDGET_CAP_USD


def current_month_key() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json_atomic(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
            json.dump(data, tmp_file, indent=2, ensure_ascii=False)
            tmp_file.write("\n")
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def _ensure_metrics_structure(metrics: Optional[Dict[str, Any]], cap_usd: float) -> Dict[str, Any]:
    if not isinstance(metrics, dict):
        metrics = {}
    metrics.setdefault("monthly_budget_cap_usd", cap_usd)
    metrics["monthly_budget_cap_usd"] = cap_usd
    months = metrics.setdefault("months", {})
    mkey = current_month_key()
    if mkey not in months or not isinstance(months[mkey], dict):
        months[mkey] = {
            "total_cost_usd": 0.0,
            "total_input_tokens": 0,
            "total_output_tokens": 0,
            "api_calls": 0,
            "tools_built": 0,
            "tools_failed": 0,
        }
    else:
        for k, v in (
            ("total_cost_usd", 0.0),
            ("total_input_tokens", 0),
            ("total_output_tokens", 0),
            ("api_calls", 0),
            ("tools_built", 0),
            ("tools_failed", 0),
        ):
            months[mkey].setdefault(k, v)
    metrics.setdefault("history", [])
    return metrics


def check_budget_cap(
    metrics_path: Path = METRICS_PATH, cap_usd: Optional[float] = None
) -> Tuple[bool, float, float]:
    effective_cap = cap_usd if cap_usd is not None else get_budget_cap_usd()
    metrics = load_json_atomic(metrics_path, {})
    metrics = _ensure_metrics_structure(metrics, effective_cap)
    mkey = current_month_key()
    current_cost = float(metrics["months"][mkey].get("total_cost_usd", 0.0))
    return (current_cost < effective_cap, round(current_cost, 6), effective_cap)


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    m = model.lower()
    in_rate, out_rate = MODEL_PRICING_PER_1M.get(DEFAULT_MODEL, (1.50, 7.50))
    for known_key, rates in MODEL_PRICING_PER_1M.items():
        if known_key in m:
            in_rate, out_rate = rates
            break
    return round((input_tokens / 1_000_000.0) * in_rate + (output_tokens / 1_000_000.0) * out_rate, 6)


def extract_token_counts(response: Any) -> Tuple[int, int]:
    usage = getattr(response, "usage_metadata", None)
    if not usage:
        return (0, 0)
    in_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
    cand_tok = int(getattr(usage, "candidates_token_count", 0) or 0)
    thought_tok = int(getattr(usage, "thoughts_token_count", 0) or 0)
    return (in_tok, cand_tok + thought_tok)


def record_usage(
    metrics_path: Path,
    agent_name: str,
    slug: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    status: str,
    note: str = "",
) -> float:
    cap_usd = get_budget_cap_usd()
    metrics = load_json_atomic(metrics_path, {})
    metrics = _ensure_metrics_structure(metrics, cap_usd)
    mkey = current_month_key()
    cost = estimate_cost_usd(model, input_tokens, output_tokens)

    bucket = metrics["months"][mkey]
    bucket["total_cost_usd"] = round(float(bucket["total_cost_usd"]) + cost, 6)
    bucket["total_input_tokens"] = int(bucket["total_input_tokens"]) + int(input_tokens)
    bucket["total_output_tokens"] = int(bucket["total_output_tokens"]) + int(output_tokens)
    bucket["api_calls"] = int(bucket["api_calls"]) + 1

    history = metrics["history"]
    history.append(
        {
            "timestamp": utc_now_iso(),
            "agent": agent_name,
            "slug": slug,
            "model": model,
            "input_tokens": int(input_tokens),
            "output_tokens": int(output_tokens),
            "cost_usd": cost,
            "status": status,
            "note": note[:200] if note else "",
        }
    )
    if len(history) > 500:
        metrics["history"] = history[-500:]

    save_json_atomic(metrics_path, metrics)
    return cost


def increment_tool_outcome(metrics_path: Path, built: bool = False, failed: bool = False) -> None:
    cap_usd = get_budget_cap_usd()
    metrics = load_json_atomic(metrics_path, {})
    metrics = _ensure_metrics_structure(metrics, cap_usd)
    mkey = current_month_key()
    if built:
        metrics["months"][mkey]["tools_built"] = int(metrics["months"][mkey]["tools_built"]) + 1
    if failed:
        metrics["months"][mkey]["tools_failed"] = int(metrics["months"][mkey]["tools_failed"]) + 1
    save_json_atomic(metrics_path, metrics)


def get_gemini_client() -> genai.Client:
    load_env_safe()
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set or empty. Provide it via environment/credential store or .env."
        )
    return genai.Client(api_key=api_key)
