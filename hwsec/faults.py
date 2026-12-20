"""Fault models on a fixed-width register (e.g. a MAC accumulator).

A fault hits ``burst`` adjacent bits starting at ``bit``: one bit by default, or a
short run of neighbouring bits, as laser and clock-glitch faults often produce.
"""

from __future__ import annotations

FAULT_TYPES = ("bit-flip", "stuck-at-0", "stuck-at-1")


def apply_fault(value: int, bit: int, fault_type: str, width: int = 32, burst: int = 1) -> int:
    """Return ``value`` after a fault on ``burst`` adjacent bits of an unsigned ``width``-bit register."""
    if width < 1:
        raise ValueError("width must be >= 1")
    if burst < 1:
        raise ValueError("burst must be >= 1")
    if not 0 <= bit < width:
        raise ValueError(f"bit must be in 0..{width - 1}")
    if bit + burst > width:
        raise ValueError(f"a burst of {burst} bits starting at bit {bit} runs past bit {width - 1}")
    if not 0 <= value < 2**width:
        raise ValueError(f"value does not fit in {width} unsigned bits")
    mask = ((1 << burst) - 1) << bit
    if fault_type == "bit-flip":
        return value ^ mask
    if fault_type == "stuck-at-0":
        return value & ~mask
    if fault_type == "stuck-at-1":
        return value | mask
    raise ValueError(f"unknown fault type: {fault_type!r}")


def parity(value: int) -> int:
    """Even-parity bit of a non-negative integer: 1 when it has an odd number of 1 bits."""
    if value < 0:
        raise ValueError("value must not be negative")
    return bin(value).count("1") & 1


def parity_detects(original: int, faulty: int) -> bool:
    """True when a single stored parity bit would reveal the change from ``original`` to ``faulty``.

    Parity changes only when an odd number of bits changed, so a fault that changes
    two (or any even number of) bits goes unnoticed.
    """
    return parity(original) != parity(faulty)


def fault_sweep(value: int, fault_type: str, width: int = 32, burst: int = 1) -> list[dict]:
    """Error and parity detection for the fault at each possible starting bit."""
    rows = []
    for bit in range(width - burst + 1):
        faulty = apply_fault(value, bit, fault_type, width, burst)
        error = abs(faulty - value)
        rows.append(
            {
                "bit": bit,
                "faulty": faulty,
                "abs_error": error,
                "rel_error": error / value if value else float(error > 0),
                "bits_changed": bin(faulty ^ value).count("1"),
                "parity_detects": parity_detects(value, faulty),
            }
        )
    return rows


def parity_coverage(value: int, fault_type: str, width: int = 32, burst: int = 1) -> dict:
    """How many of the faults that change the value a single parity bit catches.

    Faults that leave the value unchanged (a stuck-at on bits already at that level)
    are not errors and are left out. ``coverage`` is ``None`` when no fault changes the value.
    """
    rows = [r for r in fault_sweep(value, fault_type, width, burst) if r["abs_error"]]
    detected = sum(r["parity_detects"] for r in rows)
    return {
        "effective": len(rows),
        "detected": detected,
        "coverage": detected / len(rows) if rows else None,
    }
