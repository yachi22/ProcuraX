"""
ProcuraX | Empirical Evaluation — OCR & Text Extraction Metrics (ST2-VAL-001)
Provides deterministic Character Error Rate (CER), Word Error Rate (WER),
token recall, and numeric preservation rate calculations.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Sequence


def normalize_ocr_text(text: str) -> str:
    """Normalize Unicode compatibility forms and collapse whitespace."""
    normalized = unicodedata.normalize("NFKC", text or "")
    return re.sub(r"\s+", " ", normalized).strip()


def _levenshtein_distance(seq1: Sequence[Any], seq2: Sequence[Any]) -> int:
    """Compute exact Levenshtein edit distance in O(min(m, n)) space."""
    if len(seq1) < len(seq2):
        seq1, seq2 = seq2, seq1

    if not seq2:
        return len(seq1)

    previous_row = list(range(len(seq2) + 1))
    for i, item1 in enumerate(seq1, start=1):
        current_row = [i]
        for j, item2 in enumerate(seq2, start=1):
            insert_cost = current_row[j - 1] + 1
            delete_cost = previous_row[j] + 1
            subst_cost = previous_row[j - 1] + (0 if item1 == item2 else 1)
            current_row.append(min(insert_cost, delete_cost, subst_cost))
        previous_row = current_row
    return previous_row[-1]


def compute_cer(reference: str, hypothesis: str, *, normalize_whitespace: bool = True) -> float:
    """Compute Character Error Rate (edit_distance / len(reference))."""
    ref = normalize_ocr_text(reference) if normalize_whitespace else (reference or "")
    hyp = normalize_ocr_text(hypothesis) if normalize_whitespace else (hypothesis or "")
    if not ref:
        return 0.0 if not hyp else 1.0
    distance = _levenshtein_distance(ref, hyp)
    return round(distance / len(ref), 6)


def compute_wer(reference: str, hypothesis: str) -> float:
    """Compute Word Error Rate (word edit_distance / len(ref_words))."""
    ref_words = normalize_ocr_text(reference).split()
    hyp_words = normalize_ocr_text(hypothesis).split()
    if not ref_words:
        return 0.0 if not hyp_words else 1.0
    distance = _levenshtein_distance(ref_words, hyp_words)
    return round(distance / len(ref_words), 6)


def compute_token_recall(expected_tokens: Sequence[str], extracted_text: str) -> float:
    """Compute case-insensitive recall of expected structural tokens in extracted text."""
    clean_expected = [normalize_ocr_text(str(tok)).lower() for tok in expected_tokens if str(tok).strip()]
    if not clean_expected:
        return 1.0
    haystack = normalize_ocr_text(extracted_text).lower()
    hits = sum(1 for tok in clean_expected if tok in haystack)
    return round(hits / len(clean_expected), 6)


def compute_numeric_preservation_rate(expected_numbers: Sequence[str], extracted_text: str) -> float:
    """Verify exact preservation of key numeric/currency strings after whitespace collapse."""
    clean_numbers = [normalize_ocr_text(str(num)) for num in expected_numbers if str(num).strip()]
    if not clean_numbers:
        return 1.0
    haystack = normalize_ocr_text(extracted_text)
    haystack_compact = haystack.replace(" ", "")
    hits = 0
    for num in clean_numbers:
        num_compact = num.replace(" ", "")
        if num in haystack or num_compact in haystack_compact:
            hits += 1
    return round(hits / len(clean_numbers), 6)
