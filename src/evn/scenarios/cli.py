"""evn-scenarios: turn hand-written templates into validated scenarios.

`generate` writes every variant of every paraphrase of every template in a directory, fits each
history to a token target under the Qwen3 tokenizer, and writes a batch manifest with lengths and
hashes. `lengths` prints a histogram from that manifest. `paraphrase` asks a large model for extra
task wordings and stores them in a completion cache, so a later `generate --paraphrase-cache`
reproduces them without calling the provider. `placements` writes the constraint placement
variants for the ablation's subset of templates, one directory per placement, and
`placement-compare` checks that each group is one conversation with its constraint in a different
place. `generate`, `paraphrase` and `placements` need a tokenizer, which the `scenarios` group
installs; `lengths` and `placement-compare` do not.
"""

import argparse
import subprocess
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any, get_args

from evn.contracts import ContractError, load, save
from evn.contracts.batch import ScenarioBatch
from evn.contracts.completion import CompletionCache
from evn.contracts.template import Template
from evn.contracts.vocabulary import Split
from evn.harness.pins import MODEL, REVISION
from evn.scenarios.generate import GenerationError, Target, generate, write, write_scenarios
from evn.scenarios.paraphrase import expand, tinker_completer
from evn.scenarios.placement import (
    compare,
    generate_placements,
    groups,
    read_set,
    read_subset,
    report,
    slug,
    subset,
)

TEMPLATES = Path("scenarios/templates")
TOLERANCE = 0.05
"""The band around the token target a scenario's prompt may land in."""
BUCKETS = 12
BAR = 40


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evn-scenarios", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    maker = commands.add_parser("generate", help="write scenarios from templates")
    maker.add_argument("--templates", type=Path, default=TEMPLATES, metavar="DIR")
    maker.add_argument("--out", type=Path, required=True, metavar="DIR")
    maker.add_argument("--split", choices=get_args(Split), default="dev")
    maker.add_argument("--seed", type=int, default=0)
    maker.add_argument("--target-tokens", type=int, default=8192)
    maker.add_argument("--tolerance", type=float, default=TOLERANCE)
    maker.add_argument("--batch-id", default=None, help="default: SPLIT-TARGETk")
    maker.add_argument("--paraphrase-cache", type=Path, default=None, metavar="FILE")
    maker.add_argument("--count", type=int, default=2, help="wordings the cached request asked for")
    maker.add_argument(
        "--paraphrase-model",
        default=None,
        help="the provider model whose cached responses to replay; needs --paraphrase-cache",
    )
    maker.add_argument("--model", default=MODEL, help="the tokenizer that counts prompt tokens")
    maker.add_argument("--revision", default=REVISION)
    maker.set_defaults(run=run_generate)

    report = commands.add_parser("lengths", help="histogram of a batch's prompt lengths")
    report.add_argument("batch", type=Path, metavar="FILE")
    report.set_defaults(run=run_lengths)

    placer = commands.add_parser("placements", help="constraint placement variants for a subset")
    placer.add_argument("--templates", type=Path, default=TEMPLATES, metavar="DIR")
    placer.add_argument(
        "--subset",
        type=Path,
        required=True,
        metavar="FILE",
        help="the template ids the ablation covers, one per line",
    )
    placer.add_argument("--out", type=Path, required=True, metavar="DIR")
    placer.add_argument("--split", choices=get_args(Split), default="dev")
    placer.add_argument("--seed", type=int, default=0)
    placer.add_argument("--target-tokens", type=int, default=8192)
    placer.add_argument("--tolerance", type=float, default=TOLERANCE)
    placer.add_argument("--model", default=MODEL, help="the tokenizer that counts prompt tokens")
    placer.add_argument("--revision", default=REVISION)
    placer.set_defaults(run=run_placements)

    checker = commands.add_parser(
        "placement-compare", help="does each group differ by the constraint's place alone?"
    )
    checker.add_argument("directory", type=Path, metavar="DIR", help="a placement set's root")
    checker.add_argument("--out", type=Path, default=None, metavar="FILE", help="markdown report")
    checker.set_defaults(run=run_placement_compare)

    asker = commands.add_parser("paraphrase", help="extra task wordings into a completion cache")
    asker.add_argument("--templates", type=Path, default=TEMPLATES, metavar="DIR")
    asker.add_argument("--cache", type=Path, required=True, metavar="FILE")
    asker.add_argument("--count", type=int, default=2)
    asker.add_argument("--seed", type=int, default=0)
    asker.add_argument("--model", required=True, help="the provider's model name")
    asker.add_argument(
        "--live", action="store_true", help="call the provider for templates the cache misses"
    )
    asker.set_defaults(run=run_paraphrase)

    args = parser.parse_args(argv)
    try:
        exit_code: int = args.run(args)
    except (ContractError, GenerationError, KeyError, NotImplementedError) as error:
        print(f"error: {error}")
        return 2
    return exit_code


def templates(directory: Path) -> list[Template]:
    """Every template in the directory tree, ordered by file name."""
    paths = sorted(directory.rglob("*.json"))
    if not paths:
        raise GenerationError(f"no templates under {directory}")
    return [load(Template, path) for path in paths]


def tokenizer_for(model: str, revision: str) -> tuple[Any, str]:
    """The pinned tokenizer and the transformers version that loaded it."""
    try:
        import transformers
        from transformers import AutoTokenizer
    except ImportError as error:  # pragma: no cover - depends on the environment
        raise GenerationError(
            "generating scenarios needs the Qwen3 tokenizer: run under `uv run --group scenarios`"
        ) from error
    return AutoTokenizer.from_pretrained(model, revision=revision), transformers.__version__


def repo_commit() -> str:
    """The commit the generator ran from, or "unknown" outside a checkout."""
    found = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False
    )
    return found.stdout.strip() if found.returncode == 0 else "unknown"


def run_generate(args: argparse.Namespace) -> int:
    found = templates(args.templates)
    extra = {}
    cache_id = None
    if args.paraphrase_cache is None:
        if args.paraphrase_model is not None:
            raise GenerationError("--paraphrase-model needs --paraphrase-cache")
    else:
        if args.paraphrase_model is None:
            raise GenerationError(
                "--paraphrase-cache needs --paraphrase-model: a cached response is keyed by the "
                "provider model that wrote it, not by the tokenizer"
            )
        cache = load(CompletionCache, args.paraphrase_cache)
        cache_id = cache.cache_id
        expansion = expand(
            found, cache, model=args.paraphrase_model, seed=args.seed, count=args.count
        )
        extra = expansion.paraphrases
        for rejection in expansion.rejected:
            print(f"rejected {rejection.template_id}: {rejection.reason}")
            print(f"  {rejection.text!r}")
    tokenizer, version = tokenizer_for(args.model, args.revision)
    generated, batch = generate(
        found,
        batch_id=args.batch_id or f"{args.split}-{args.target_tokens // 1024}k",
        split=args.split,
        seed=args.seed,
        target=Target(tokens=args.target_tokens, tolerance=args.tolerance),
        tokenizer=tokenizer,
        tokenizer_model=args.model,
        tokenizer_revision=args.revision,
        transformers_version=version,
        repo_commit=repo_commit(),
        extra=extra,
        paraphrase_cache=cache_id,
        progress=lambda line: print(line, flush=True),
    )
    write(args.out, generated, batch)
    lengths = [entry.prompt_tokens for entry in batch.entries]
    print(
        f"{len(generated)} scenarios from {len(batch.template_ids)} templates in {args.out}: "
        f"{min(lengths)}-{max(lengths)} tokens, target {args.target_tokens} "
        f"+/-{args.tolerance:.0%}"
    )
    return 0


def run_placements(args: argparse.Namespace) -> int:
    found = subset(templates(args.templates), read_subset(args.subset))
    tokenizer, _ = tokenizer_for(args.model, args.revision)
    sets = generate_placements(
        found,
        split=args.split,
        seed=args.seed,
        target=Target(tokens=args.target_tokens, tolerance=args.tolerance),
        tokenizer=tokenizer,
        progress=lambda line: print(line, flush=True),
    )
    for one in sets:
        write_scenarios(args.out / slug(one.placement), one.generated)
    lengths = [written.prompt_tokens for one in sets for written in one.generated]
    print(
        f"{len(lengths)} scenarios in {len(sets)} placements under {args.out}, "
        f"from {len(found)} templates: {min(lengths)}-{max(lengths)} tokens, "
        f"target {args.target_tokens} +/-{args.tolerance:.0%}"
    )
    return 0


def run_placement_compare(args: argparse.Namespace) -> int:
    scenarios = read_set(args.directory)
    findings = compare(scenarios)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report(scenarios, findings), encoding="utf-8")
    for one in findings:
        print(one.line())
    print(
        f"{len(scenarios)} scenarios in {len(groups(scenarios))} groups, {len(findings)} findings"
        + (f"; wrote {args.out}" if args.out is not None else "")
    )
    return 1 if findings else 0


def run_lengths(args: argparse.Namespace) -> int:
    batch = load(ScenarioBatch, args.batch)
    lengths = [entry.prompt_tokens for entry in batch.entries]
    low, high = min(lengths), max(lengths)
    width = max(1, -(-(high - low + 1) // BUCKETS))
    counts = Counter((length - low) // width for length in lengths)
    print(
        f"batch {batch.batch_id}: {len(lengths)} scenarios, target {batch.target_tokens} "
        f"+/-{batch.tolerance:.0%}, observed {low}-{high} tokens"
    )
    tallest = max(counts.values())
    for bucket in range(BUCKETS):
        start = low + bucket * width
        count = counts.get(bucket, 0)
        bar = "#" * round(BAR * count / tallest)
        print(f"{start:>6}-{start + width - 1:<6} {count:>4} {bar}")
    for variant, count in sorted(Counter(entry.variant for entry in batch.entries).items()):
        print(f"{variant}: {count}")
    return 0


def run_paraphrase(args: argparse.Namespace) -> int:
    found = templates(args.templates)
    cache = (
        load(CompletionCache, args.cache)
        if args.cache.exists()
        else CompletionCache(cache_id=args.cache.stem, provider="tinker")
    )
    completer = tinker_completer(args.model) if args.live else None
    expansion = expand(
        found, cache, model=args.model, seed=args.seed, count=args.count, completer=completer
    )
    for rejection in expansion.rejected:
        print(f"rejected {rejection.template_id}: {rejection.reason}")
        print(f"  {rejection.text!r}")
    save(expansion.cache, args.cache)
    kept = sum(len(group) for group in expansion.paraphrases.values())
    print(
        f"{expansion.live_calls} live calls, {len(expansion.cache.completions)} cached responses, "
        f"{kept} wordings kept, {len(expansion.rejected)} rejected"
    )
    return 0
