"""Models behind the Hardware Security Testing Toolkit (no UI code here)."""

from .faults import FAULT_TYPES, apply_fault, fault_sweep, parity, parity_coverage, parity_detects
from .integrity import HASH_ALGORITHMS, compute_hash, verify_hash
from .sidechannel import hamming_weight, leakage_correlation, second_order_correlation
from .sidechannel import simulate_power_trace, traces_needed, tvla_fixed_vs_random, welch_t

__all__ = [
    "FAULT_TYPES",
    "HASH_ALGORITHMS",
    "apply_fault",
    "compute_hash",
    "fault_sweep",
    "hamming_weight",
    "leakage_correlation",
    "parity",
    "parity_coverage",
    "parity_detects",
    "second_order_correlation",
    "simulate_power_trace",
    "traces_needed",
    "tvla_fixed_vs_random",
    "verify_hash",
    "welch_t",
]
