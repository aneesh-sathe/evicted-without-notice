"""Print every wording the live provider wrote, kept or rejected, for a person to read.

The #13 gate's open live condition asked for one Tinker call per template. This renders what came
back, so the bundle records the provider's own text and how much of it the template rules refused
(`evidence/13/RESULT.md` listed that rate as unmeasured while the stand-in stood in).
"""

import argparse
from collections import defaultdict
from pathlib import Path

from evn.contracts import load
from evn.contracts.completion import CompletionCache
from evn.scenarios.cli import templates
from evn.scenarios.paraphrase import expand


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, metavar="FILE")
    parser.add_argument("--templates", type=Path, required=True, metavar="DIR")
    parser.add_argument("--model", required=True)
    parser.add_argument("--count", type=int, default=3)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    found = templates(args.templates)
    cache = load(CompletionCache, args.cache)
    expansion = expand(found, cache, model=args.model, seed=args.seed, count=args.count)
    rejected = defaultdict(list)
    for rejection in expansion.rejected:
        rejected[rejection.template_id].append(rejection)

    kept = sum(len(group) for group in expansion.paraphrases.values())
    print(f"# Live wordings from {args.model}\n")
    print(
        f"{len(found)} templates, {len(cache.completions)} cached responses, {kept} wordings kept, "
        f"{len(expansion.rejected)} rejected, seed {args.seed}, {args.count} asked for per "
        "template.\n"
    )
    for template in found:
        print(f"## {template.template_id}\n")
        print(f"Hand-written: {template.paraphrases[0].task}\n")
        for paraphrase in expansion.paraphrases.get(template.template_id, []):
            print(f"- KEPT {paraphrase.paraphrase_id}: {paraphrase.task}")
        for rejection in rejected.get(template.template_id, []):
            print(f"- REJECTED: {rejection.text}")
            print(f"  - reason: {rejection.reason}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
