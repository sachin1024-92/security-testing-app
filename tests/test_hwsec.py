import hashlib
import math
import pathlib

import numpy as np
import pytest

from hwsec import apply_fault, compute_hash, fault_sweep, hamming_weight, leakage_correlation
from hwsec import second_order_correlation, simulate_power_trace, traces_needed, verify_hash
from hwsec.sidechannel import expected_correlation


def test_hamming_weight():
    assert hamming_weight([0, 1, 3, 255, 2**32 - 1]).tolist() == [0, 1, 2, 8, 32]


def test_trace_is_reproducible_with_seed():
    a = simulate_power_trace(200, seed=7)
    b = simulate_power_trace(200, seed=7)
    assert np.array_equal(a["power"], b["power"])
    assert not np.array_equal(a["power"], simulate_power_trace(200, seed=8)["power"])


def test_noiseless_trace_correlates_perfectly():
    t = simulate_power_trace(500, noise_sigma=0.0, seed=1)
    assert leakage_correlation(t["hamming_weight"], t["power"]) == pytest.approx(1.0)


def test_correlation_matches_theory_and_falls_with_noise():
    low = simulate_power_trace(50000, 16, noise_sigma=1.0, seed=3)
    high = simulate_power_trace(50000, 16, noise_sigma=8.0, seed=3)
    r_low = leakage_correlation(low["hamming_weight"], low["power"])
    r_high = leakage_correlation(high["hamming_weight"], high["power"])
    assert r_low == pytest.approx(expected_correlation(16, 1.0), abs=0.02)
    assert r_high == pytest.approx(expected_correlation(16, 8.0), abs=0.02)
    assert r_high < r_low


def test_traces_needed_grows_as_leakage_shrinks():
    assert traces_needed(0.1) > traces_needed(0.5) > traces_needed(0.9)
    assert math.isinf(traces_needed(0.0))
    assert traces_needed(1.0) == 3.0


def test_invalid_trace_arguments():
    with pytest.raises(ValueError):
        simulate_power_trace(1)
    with pytest.raises(ValueError):
        simulate_power_trace(10, data_width=64)


def test_fault_models():
    assert apply_fault(1000, 5, "bit-flip") == 968  # bit 5 was 1
    assert apply_fault(1000, 4, "bit-flip") == 1016  # bit 4 was 0
    assert apply_fault(1000, 3, "bit-flip") == 992
    assert apply_fault(1000, 3, "stuck-at-0") == 992
    assert apply_fault(1000, 3, "stuck-at-1") == 1000  # masked: bit already 1
    assert apply_fault(0, 31, "stuck-at-1") == 2**31


def test_fault_validation():
    with pytest.raises(ValueError):
        apply_fault(1000, 8, "bit-flip", width=8)
    with pytest.raises(ValueError):
        apply_fault(1, 0, "glitch")


def test_fault_sweep_bit_flip_errors_are_powers_of_two():
    rows = fault_sweep(1000, "bit-flip", width=16)
    assert [r["abs_error"] for r in rows] == [2**b for b in range(16)]


def test_hash_and_verify():
    digest = compute_hash("config-v1")
    assert digest == hashlib.sha256(b"config-v1").hexdigest()
    assert verify_hash("config-v1", digest.upper() + "  ")
    assert not verify_hash("config-v2", digest)
    assert compute_hash(b"x", "SHA3-256") == hashlib.sha3_256(b"x").hexdigest()
    with pytest.raises(ValueError):
        compute_hash("x", "MD5")


def test_verify_hash_does_not_crash_on_non_ascii_text():
    digest = compute_hash("config-v1")
    assert not verify_hash("config-v1", "“" + digest + "”")  # pasted with smart quotes
    assert not verify_hash("config-v1", "हैश")
    assert not verify_hash("config-v1", "")


def test_hamming_weight_rejects_negative_and_fractional_values():
    with pytest.raises(ValueError):
        hamming_weight([-1])
    with pytest.raises(ValueError):
        hamming_weight([2.9])
    assert hamming_weight([]).tolist() == []
    assert hamming_weight(np.array([7], dtype=np.uint64)).tolist() == [3]
    assert hamming_weight(2**63).tolist() == 1


def test_app_reports_mismatch_for_non_ascii_expected_hash():
    from streamlit.testing.v1 import AppTest

    app = pathlib.Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app)).run(timeout=30)
    at.text_input[0].set_value("“abc”")
    next(b for b in at.button if b.label == "Compute integrity hash").click()
    at.run(timeout=30)
    assert not at.exception
    assert any("Mismatch" in e.value for e in at.error)


def test_masking_keeps_the_unmasked_trace_unchanged():
    plain = simulate_power_trace(200, seed=7)
    assert set(plain) == {"intermediates", "hamming_weight", "power"}
    masked = simulate_power_trace(200, seed=7, masked=True)
    assert np.array_equal(masked["intermediates"], plain["intermediates"])
    assert np.array_equal(masked["hamming_weight"], plain["hamming_weight"])
    assert np.array_equal(masked["power"], simulate_power_trace(200, seed=7, masked=True)["power"])


def test_masked_sample_is_the_weight_of_both_shares():
    t = simulate_power_trace(1000, 16, noise_sigma=0.0, seed=5, masked=True)
    shares = hamming_weight(t["intermediates"] ^ t["masks"]) + hamming_weight(t["masks"])
    assert np.array_equal(t["power"], shares)


def test_masking_removes_first_order_leakage_but_not_second_order():
    t = simulate_power_trace(100000, 16, noise_sigma=0.0, seed=3, masked=True)
    hw, power = t["hamming_weight"], t["power"]
    assert abs(leakage_correlation(hw, power)) < 0.02
    assert expected_correlation(16, 0.0, masked=True) == 0.0
    # Mean is the width whatever the value; variance is width - HW(v).
    for h in (4, 8, 12):
        group = power[hw == h]
        assert group.mean() == pytest.approx(16, abs=0.15)
        assert group.var() == pytest.approx(16 - h, rel=0.1)
    assert second_order_correlation(hw, power) < -0.1


def test_unmasked_trace_has_no_second_order_leakage():
    t = simulate_power_trace(100000, 16, noise_sigma=1.0, seed=3)
    assert abs(second_order_correlation(t["hamming_weight"], t["power"])) < 0.02


def test_second_order_correlation_validates_input():
    with pytest.raises(ValueError):
        second_order_correlation([1], [1.0])
    with pytest.raises(ValueError):
        second_order_correlation([1, 2, 3], [1.0, 2.0])


def test_app_masking_checkbox_shows_second_order_leakage():
    from streamlit.testing.v1 import AppTest

    app = pathlib.Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app)).run(timeout=30)
    next(n for n in at.number_input if n.label.startswith("Operations")).set_value(100000)
    next(c for c in at.checkbox if c.label.startswith("First-order Boolean masking")).check()
    next(b for b in at.button if b.label == "Generate simulated power trace").click()
    at.run(timeout=60)
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert abs(float(metrics["Measured correlation"])) < 0.02
    assert metrics["Expected (theory)"] == "0.000"
    assert float(metrics["Second-order correlation"]) < -0.1


def test_app_hides_second_order_figures_without_masking():
    from streamlit.testing.v1 import AppTest

    app = pathlib.Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app)).run(timeout=30)
    next(b for b in at.button if b.label == "Generate simulated power trace").click()
    at.run(timeout=60)
    assert not at.exception
    labels = [m.label for m in at.metric]
    assert "Measured correlation" in labels
    assert "Second-order correlation" not in labels


# --- fixed-vs-random t-test ---------------------------------------------------
from hwsec import tvla_fixed_vs_random, welch_t  # noqa: E402


def test_welch_t_hand_worked():
    # means 2 and 5, sample variances 1 and 1, n = 3 each: t = -3 / sqrt(2/3)
    assert welch_t([1, 2, 3], [4, 5, 6]) == pytest.approx(-3 / math.sqrt(2 / 3))
    assert welch_t([1, 1], [1, 1]) == 0.0
    with pytest.raises(ValueError):
        welch_t([1], [1, 2])


def test_tvla_unmasked_leaks_first_order():
    res = tvla_fixed_vs_random(2000, data_width=16, noise_sigma=1.0, seed=1)
    assert res["first_order_leak"]
    assert abs(res["t1"]) > 50


def test_tvla_masked_hides_first_order_but_not_second():
    res = tvla_fixed_vs_random(20000, data_width=8, noise_sigma=0.5, seed=3, masked=True)
    assert not res["first_order_leak"]
    assert res["second_order_leak"]


def test_tvla_rejects_bad_inputs():
    with pytest.raises(ValueError):
        tvla_fixed_vs_random(1)
    with pytest.raises(ValueError):
        tvla_fixed_vs_random(100, data_width=8, fixed_value=256)


def test_refactor_keeps_masked_trace_reproducible():
    a = simulate_power_trace(50, 8, 0.3, seed=9, masked=True)
    b = simulate_power_trace(50, 8, 0.3, seed=9, masked=True)
    assert np.array_equal(a["power"], b["power"]) and "masks" in a


# --- burst faults and parity detection -------------------------------------
from hwsec import parity, parity_coverage, parity_detects  # noqa: E402


def test_burst_faults_hand_worked():
    # 1000 = 0b1111101000
    assert apply_fault(1000, 3, "bit-flip", burst=2) == 1000 ^ 0b11000 == 1008
    assert apply_fault(1000, 3, "stuck-at-0", burst=3) == 1000 & ~0b111000 == 960
    assert apply_fault(1000, 0, "stuck-at-1", burst=4) == 1000 | 0b1111 == 1007
    assert apply_fault(0, 6, "bit-flip", width=8, burst=2) == 0b11000000


def test_burst_of_one_is_the_single_bit_model():
    for kind in ("bit-flip", "stuck-at-0", "stuck-at-1"):
        for bit in range(16):
            assert apply_fault(12345, bit, kind, 16, burst=1) == apply_fault(12345, bit, kind, 16)


def test_burst_validation():
    with pytest.raises(ValueError, match="runs past"):
        apply_fault(0, 7, "bit-flip", width=8, burst=2)
    with pytest.raises(ValueError, match="burst"):
        apply_fault(0, 0, "bit-flip", width=8, burst=0)


def test_parity():
    assert [parity(v) for v in (0, 1, 3, 7, 0b1011)] == [0, 1, 0, 1, 1]
    with pytest.raises(ValueError):
        parity(-1)


def test_parity_detects_odd_but_not_even_bit_errors():
    assert parity_detects(1000, apply_fault(1000, 4, "bit-flip"))
    assert not parity_detects(1000, apply_fault(1000, 4, "bit-flip", burst=2))
    assert parity_detects(1000, apply_fault(1000, 4, "bit-flip", burst=3))


def test_sweep_with_burst_covers_every_start_position():
    rows = fault_sweep(1000, "bit-flip", width=16, burst=3)
    assert [r["bit"] for r in rows] == list(range(14))
    assert all(r["bits_changed"] == 3 and r["parity_detects"] for r in rows)


def test_parity_coverage_for_bit_flips():
    assert parity_coverage(1000, "bit-flip", 16, burst=1) == {"effective": 16, "detected": 16, "coverage": 1.0}
    assert parity_coverage(1000, "bit-flip", 16, burst=2) == {"effective": 15, "detected": 0, "coverage": 0.0}


def test_parity_coverage_for_stuck_at_counts_only_real_errors():
    # 0b11110000 stuck-at-0 in 2-bit bursts (starts 0-6): 0-2 change nothing, 3 changes one bit (bit 4),
    # 4, 5 and 6 change two bits.
    cov = parity_coverage(0b11110000, "stuck-at-0", width=8, burst=2)
    assert cov == {"effective": 4, "detected": 1, "coverage": 0.25}
    assert parity_coverage(0, "stuck-at-0", width=8)["coverage"] is None


def test_app_burst_slider_reports_missed_parity():
    from streamlit.testing.v1 import AppTest

    app = pathlib.Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app)).run(timeout=30)
    next(s for s in at.slider if s.label.startswith("Adjacent bits")).set_value(2)
    at.run(timeout=30)
    assert not at.exception
    assert any(m.label == "Parity check" and m.value == "missed" for m in at.metric)
    assert any("detects 0 of the 31" in md.value for md in at.markdown)
