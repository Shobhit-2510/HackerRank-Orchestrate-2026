"""Main entry point for running the end-to-end marketing budget allocation pipeline."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Optional

CODE_DIR = Path(__file__).resolve().parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from agent import (  # noqa: E402
    GROQ_BASE_URL,
    AsyncOpenAICompatibleClient,
    CampaignAgent,
    LLMConfig,
    MissingAPIKeyError,
    TokenAwareRateLimiter,
    create_llm_client,
    discover_groq_models,
    load_env_file,
    select_preferred_groq_model,
)
from data_engine import load_marketing_requests  # noqa: E402
from multimodal import OpenAIVLMClient, SelectiveMediaInspector  # noqa: E402
from multimodal.vlm_client import GEMINI_OPENAI_BASE_URL  # noqa: E402
from serializer import write_output_csv  # noqa: E402


DEFAULT_GROQ_MODEL = "qwen/qwen3.8-27b"
DEFAULT_GEMINI_VLM_MODEL = "gemini-3.5-flash-lite"


def resolve_groq_model(explicit_model: Optional[str] = None) -> str:
    """Verify GROQ_API_KEY and resolve Groq model (default qwen/qwen3.8-27b)."""
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        raise MissingAPIKeyError("Missing GROQ_API_KEY in environment or .env file.")
    preferred = explicit_model or os.environ.get("GROQ_MODEL", "").strip() or DEFAULT_GROQ_MODEL
    models = discover_groq_models(api_key, base_url=GROQ_BASE_URL)
    return select_preferred_groq_model(models, preferred_model=preferred)


def _build_gemini_vlm_client() -> Optional[OpenAIVLMClient]:
    """Construct Gemini VLM client (gemini-3.5-flash-lite) if GEMINI_API_KEY is set."""
    if not os.environ.get("GEMINI_API_KEY", "").strip():
        return None
    vlm_model = os.environ.get("GEMINI_VLM_MODEL", "").strip() or DEFAULT_GEMINI_VLM_MODEL
    vlm_cfg = LLMConfig(
        provider="gemini",
        model=vlm_model,
        api_key_env="GEMINI_API_KEY",
        base_url=GEMINI_OPENAI_BASE_URL,
        timeout_sec=45.0,
        max_retries=3,
    )
    return OpenAIVLMClient(vlm_cfg)


def build_agent(
    dataset_dir: Path,
    provider: str = "groq",
    model: Optional[str] = None,
    use_llm: bool = True,
    max_retries: int = 4,
) -> CampaignAgent:
    """Construct CampaignAgent using Groq for text and Gemini for VLM."""
    if not use_llm:
        cfg = LLMConfig(provider="deterministic_fallback", model="none")
        return CampaignAgent(
            dataset_dir=dataset_dir,
            llm_client=None,
            llm_config=cfg,
            fail_on_llm_error=False,
            media_inspector=SelectiveMediaInspector(dataset_dir, vlm_client=None),
        )

    if provider.lower() != "groq":
        raise ValueError(f"Unsupported text provider '{provider}'. Only 'groq' is supported.")

    resolved_model = resolve_groq_model(model)
    cfg = LLMConfig(
        provider="groq",
        model=resolved_model,
        api_key_env="GROQ_API_KEY",
        base_url=GROQ_BASE_URL,
        timeout_sec=45.0,
        max_retries=max_retries,
    )
    async_client = AsyncOpenAICompatibleClient(
        cfg, rate_limiter=TokenAwareRateLimiter(rpm=30, tpm=6000)
    )
    sync_client = create_llm_client(cfg)
    vlm_client = _build_gemini_vlm_client()
    return CampaignAgent(
        dataset_dir=dataset_dir,
        llm_client=sync_client,
        async_llm_client=async_client,
        llm_config=cfg,
        fail_on_llm_error=True,
        media_inspector=SelectiveMediaInspector(dataset_dir, vlm_client=vlm_client),
    )


def _write_traces(results: list, traces_path: Optional[Path]) -> None:
    if traces_path is None:
        return
    traces_path.parent.mkdir(parents=True, exist_ok=True)
    with traces_path.open("w", encoding="utf-8", newline="\n") as f:
        for res in results:
            f.write(json.dumps(res.trace.model_dump(), ensure_ascii=False) + "\n")


def run_pipeline(
    dataset_dir: Path,
    requests_csv: Path,
    output_csv: Path,
    traces_path: Optional[Path] = None,
    provider: str = "groq",
    model: Optional[str] = None,
    use_llm: bool = True,
    concurrency: int = 5,
    batch_size: int = 10,
    checkpoint_path: Optional[Path] = None,
    resume: bool = True,
    limit: Optional[int] = None,
) -> list:
    """Run requests in batches, saving output.csv and traces after each batch completes."""
    load_env_file(CODE_DIR.parent / ".env")
    requests = load_marketing_requests(requests_csv)
    if limit is not None:
        requests = requests[:limit]

    agent = build_agent(dataset_dir, provider=provider, model=model, use_llm=use_llm)
    all_results: list = []
    step = max(1, batch_size)

    for start in range(0, len(requests), step):
        batch = requests[start : start + step]
        if use_llm and agent.async_llm_client is not None:
            batch_results = asyncio.run(
                agent.process_batch_async(
                    batch,
                    concurrency=concurrency,
                    checkpoint_path=checkpoint_path,
                    resume=resume,
                )
            )
        else:
            batch_results = agent.process_batch(batch)

        all_results.extend(batch_results)
        write_output_csv(all_results, output_csv)
        _write_traces(all_results, traces_path)
        print(
            f"Saved batch {start // step + 1} ({len(all_results)}/{len(requests)} requests) -> {output_csv}",
            flush=True,
        )

    if not requests:
        write_output_csv([], output_csv)
        _write_traces([], traces_path)

    return all_results


def main() -> None:
    repo_root = CODE_DIR.parent
    parser = argparse.ArgumentParser(description="Run HackerRank Orchestrate marketing agent.")
    parser.add_argument("--dataset-dir", type=Path, default=repo_root / "dataset")
    parser.add_argument(
        "--requests-csv",
        type=Path,
        default=repo_root / "dataset" / "marketing_requests.csv",
    )
    parser.add_argument("--output-csv", type=Path, default=repo_root / "output.csv")
    parser.add_argument(
        "--traces-path",
        type=Path,
        default=CODE_DIR / "evaluation" / "scored_traces.jsonl",
    )
    parser.add_argument(
        "--checkpoint-path",
        type=Path,
        default=CODE_DIR / "evaluation" / "checkpoint_results.jsonl",
    )
    parser.add_argument("--provider", default="groq")
    parser.add_argument("--model", default=None)
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument("--batch-size", type=int, default=10)
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--no-llm", action="store_true")
    args = parser.parse_args()

    results = run_pipeline(
        dataset_dir=args.dataset_dir,
        requests_csv=args.requests_csv,
        output_csv=args.output_csv,
        traces_path=args.traces_path,
        provider=args.provider,
        model=args.model,
        use_llm=not args.no_llm,
        concurrency=args.concurrency,
        batch_size=args.batch_size,
        checkpoint_path=args.checkpoint_path,
        resume=not args.no_resume,
        limit=args.limit,
    )
    ok = sum(1 for r in results if r.status == "completed")
    fb = sum(1 for r in results if r.status == "completed_with_fallback")
    fail = sum(1 for r in results if r.status == "failed")
    print(f"Processed {len(results)} requests: completed={ok}, fallback={fb}, failed={fail}.")


if __name__ == "__main__":
    main()
