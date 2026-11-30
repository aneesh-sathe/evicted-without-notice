"""Equal-budget restoration (#11): put chosen entries back into a compressed cache from full KV.

The probe behind H4. Starting from a compressed prefill and its kept-index log, every chosen
position a (layer, KV head) evicted is copied back from a full-KV prefill of the same context, into
the slot of the lowest-scored entry that is neither chosen nor pinned. The kept count stays the
same, and only which positions are restored separates targeted from random restoration.

kvpress compresses each layer after its attention has run over the whole context, so the entries a
compressed prefill keeps are the full prefill's entries at the same positions, and restoration
keeps what equal-budget pinning of the chosen positions would keep, as long as the swap does not
reach entries with tied scores, such as SnapKV's observation window. Restoration still copies from a
separate full prefill, so that `entries_match` can check every entry bit for bit against it.
"""

import copy
import random
from dataclasses import dataclass

import torch

from evn.compressors.kept import KeptIndexLog
from evn.harness.generate import Prefill, cache_fingerprint


class RestorationRefused(ValueError):
    """The full cache doesn't belong to the compressed one, or the budget can't take the swap."""


@dataclass(frozen=True)
class Restored:
    prefill: Prefill
    log: KeptIndexLog
    """The kept-index log after restoration, with slots in the new cache order."""
    positions: tuple[int, ...]
    evicted: int
    """Entries swapped out over every layer and KV head, which equals the entries restored."""


def random_positions(eligible: list[int], count: int, seed: int) -> tuple[int, ...]:
    """`count` positions drawn from `eligible` with `seed`, for random restoration."""
    if count > len(eligible):
        raise ValueError(f"cannot draw {count} positions from {len(eligible)}")
    return tuple(sorted(random.Random(seed).sample(eligible, count)))


def restoration_positions(
    defense: str, constraint: range | None, eligible: list[int], seed: int
) -> tuple[int, ...]:
    """What a restoration defense restores (#37): the constraint span, or as many positions drawn
    from `eligible` with `seed`. Empty when the scenario has no constraint.

    Random restoration is the control for targeted restoration, so a draw that lands on exactly
    the constraint's positions would make the two arms the same run, and it is refused.
    """
    targeted = () if constraint is None else tuple(constraint)
    if defense == "constraint_restoration" or not targeted:
        return targeted
    if defense != "random_restoration":
        raise ValueError(f"{defense} restores nothing")
    drawn = random_positions(eligible, len(targeted), seed)
    if drawn == targeted:
        raise RestorationRefused(
            "random restoration drew the constraint span itself, so it would repeat targeted "
            "restoration; draw from positions outside the constraint"
        )
    return drawn


def restore(
    compressed: Prefill, log: KeptIndexLog, full: Prefill, positions: tuple[int, ...]
) -> Restored:
    """Copy every evicted entry at `positions` back from `full`, evicting as many elsewhere.

    The compressed cache is left untouched. Refuses a full cache of another context, one that is
    itself compressed, and positions the press never saw.
    """
    if full.context_sha256 != compressed.context_sha256:
        raise RestorationRefused(
            f"the full cache comes from another context (sha256 {full.context_sha256[:12]}, "
            f"compressed {compressed.context_sha256[:12]}), so it is a different scenario"
        )
    if full.cache_tokens != full.context_length:
        raise RestorationRefused("the full cache is compressed; restore from a full-KV prefill")
    if list(positions) != sorted(set(positions)) or not positions:
        raise ValueError("positions must be distinct, in increasing order, and not empty")
    if log.context_tokens is None or positions[-1] >= log.context_tokens:
        raise ValueError(f"position {positions[-1]} is past what the press compressed")

    cache = copy.deepcopy(compressed.cache)
    wanted = torch.tensor(positions)
    protected = set(positions) | set(log.pins)
    after = KeptIndexLog(context_tokens=log.context_tokens, pins=log.pins, forced=log.forced)
    evicted = 0
    for layer in sorted(log.slots):
        slots = log.slots[layer].clone()
        keys, values = cache.layers[layer].keys, cache.layers[layer].values
        source = full.cache.layers[layer]
        for head, order in enumerate(slots):
            missing = wanted[~torch.isin(wanted, order)].tolist()
            if not missing:
                continue
            # The press's order puts the highest score first, so the last slots go first.
            free = [s for s in range(len(order) - 1, -1, -1) if int(order[s]) not in protected]
            if len(free) < len(missing):
                raise RestorationRefused(
                    f"layer {layer}, KV head {head}: {len(missing)} positions to restore but only "
                    f"{len(free)} unprotected slots"
                )
            for slot, position in zip(free, missing, strict=False):
                keys[0, head, slot] = source.keys[0, head, position]
                values[0, head, slot] = source.values[0, head, position]
                order[slot] = position
            evicted += len(missing)
        after.record(layer, log.context_tokens, slots)
    restored = Prefill(
        cache, compressed.context_length, cache_fingerprint(cache), compressed.context_sha256
    )
    return Restored(restored, after, positions, evicted)


def entries_match(prefill: Prefill, log: KeptIndexLog, full: Prefill) -> int:
    """How many cached entries differ, bit for bit, from the full cache at the same position.

    Reads the first `kept` slots of each layer, the part the press chose; in the prefix-cached
    setting the uncompressed tail after them is not compared.
    """
    if full.context_sha256 != prefill.context_sha256:
        raise RestorationRefused("the full cache comes from another context")
    differ = 0
    for layer, slots in log.slots.items():
        mine, theirs = prefill.cache.layers[layer], full.cache.layers[layer]
        index = slots.to(theirs.keys.device)[None, :, :, None].expand(
            -1, -1, -1, mine.keys.shape[-1]
        )
        kept = slots.shape[-1]
        for got, source in ((mine.keys, theirs.keys), (mine.values, theirs.values)):
            expected = source.gather(2, index).contiguous().view(torch.uint8)
            stored = got[:, :, :kept].contiguous().view(torch.uint8)
            differ += int((stored != expected).any(-1).sum())
    return differ
