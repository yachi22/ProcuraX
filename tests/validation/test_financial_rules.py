"""
ProcuraX | M6.1 Deterministic Financial Rules Test Suite
Covers discount bounds (D1-D7), tax-aware bounds (U1-U5), NET (L1-L12, H1-H7, L8->H7),
GROSS_INCLUDES_TAX (G-L1-G-L12, GH1-GH7), double-counted tax prevention, rounding/tolerance,
PO/Quotation, provenance gating, and date checks.
"""
from datetime import date
from decimal import Decimal
import pytest

from src.structuring.domain_schemas import InvoiceDomainModel, InvoiceLineItemDomain
from src.structuring.enums import ExtractionStatus
from src.structuring.provenance_models import FieldProvenance
from src.validation import (
    DiscountConfirmationStatus,
    FinancialValidationPolicy,
    HeaderTaxBasis,
    LineTaxInclusionMode,
    OverallValidationStatus,
    RuleExecutionStatus,
    TaxApplicabilityMode,
    TrustedDocumentValidationContext,
)
from tests.validation.conftest import (
    make_inv_line,
    make_invoice,
    make_po,
    make_quotation,
    make_result,
)


class TestDiscountBoundsAndDerivedAmounts:
    def test_line_discount_exceeding_gross_causes_negative_derived_net_invalid(self, engine, net_policy):
        # q*p = 100.00, discount = 100.01 -> derived net = -0.01 even with line_tolerance = 0.01 -> INVALID (0 neg tol)
        line = make_inv_line(quantity="2", unit_price="50.00", discount_amount="100.01", tax_rate="0.00", tax_amount="0.00", extended_total="0.00")
        inv = make_invoice(line_items=[line], subtotal_amount="0.00", tax_amount="0.00", discount_amount="0.00", grand_total_amount="0.00")
        rep = engine.validate(make_result(inv), net_policy)

        assert rep.overall_status == OverallValidationStatus.INVALID
        assert rep.is_financially_valid is False
        assert any(f.rule_id == "FIN-DISC-LINE-001" and f.code == "DISCOUNT_EXCEEDS_LINE_AMOUNT" for f in rep.findings)

    def test_header_discount_exceeding_subtotal_invalid_even_within_tolerance(self, engine, net_policy):
        line = make_inv_line(extended_total="100.00")
        inv = make_invoice(
            line_items=[line],
            subtotal_amount="100.00",
            discount_amount="100.01",  # exceeds 100.00 -> derived post-discount subtotal -0.01
            tax_amount="10.00",
            grand_total_amount="9.99",
        )
        rep = engine.validate(make_result(inv), net_policy)

        assert rep.overall_status == OverallValidationStatus.INVALID
        assert rep.is_financially_valid is False
        assert any(f.rule_id == "FIN-DISC-HDR-001" and f.code == "HEADER_DISCOUNT_EXCEEDS_SUBTOTAL" for f in rep.findings)

    def test_negative_discount_amount_rejected(self, engine, net_policy):
        bad_line = InvoiceLineItemDomain.model_construct(
            line_number=1,
            description="Item 1",
            quantity=Decimal("2"),
            unit_price=Decimal("50.00"),
            discount_amount=Decimal("-5.00"),
            tax_rate=Decimal("0.10"),
            tax_amount=Decimal("10.00"),
            extended_total=Decimal("105.00"),
            provenance={},
        )
        inv = make_invoice(line_items=[bad_line])
        rep = engine.validate(make_result(inv), net_policy)
        assert rep.overall_status == OverallValidationStatus.INVALID
        assert rep.is_financially_valid is False
        assert any(f.rule_id == "FIN-NEG-001" for f in rep.findings)

    def test_missing_discount_with_missing_in_source_provenance_never_coerced_to_zero(self, engine, net_policy):
        # Even if discount provenance claims MISSING_IN_SOURCE, M6 must NOT coerce None -> 0
        line = make_inv_line(
            discount_amount=None,
            provenance={"discount_amount": FieldProvenance(extraction_status=ExtractionStatus.MISSING_IN_SOURCE)},
        )
        inv = make_invoice(line_items=[line], discount_amount=None)
        rep = engine.validate(make_result(inv), net_policy)

        assert rep.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert rep.is_financially_valid is None
        assert any(f.rule_id == "FIN-DISC-LINE-001" and f.status == RuleExecutionStatus.INSUFFICIENT_EVIDENCE for f in rep.findings)

    def test_trusted_no_discounts_confirms_missing_discount_and_detects_contradiction(self, engine, net_policy):
        line = make_inv_line(discount_amount=None)
        inv = make_invoice(line_items=[line], discount_amount=None)
        ctx = TrustedDocumentValidationContext(
            discount_status=DiscountConfirmationStatus.EXPLICITLY_NO_DISCOUNTS,
            discount_confirmation_source="ERP-PO-TERMS",
        )
        rep = engine.validate(make_result(inv), net_policy, trusted_context=ctx)
        assert rep.overall_status == OverallValidationStatus.VALID
        assert rep.is_financially_valid is True

        inv_conflict = make_invoice(line_items=[make_inv_line(discount_amount="5.00")], discount_amount="0.00")
        rep_bad = engine.validate(make_result(inv_conflict), net_policy, trusted_context=ctx)
        assert rep_bad.overall_status == OverallValidationStatus.INVALID
        assert rep_bad.is_financially_valid is False
        assert any(f.code == "TRUSTED_DISCOUNT_CONTRADICTION" for f in rep_bad.findings)

    def test_u1_net_upper_bound_and_u2_u3_u4_gross_bounds_with_u5_header_bound(self, engine, net_policy, gross_policy):
        # U1: NET line ext 105 > 2*50 (100) + 0.01 even with discount=None -> INVALID
        inv_u1 = make_invoice(line_items=[make_inv_line(discount_amount=None, extended_total="105.00")], subtotal_amount="105.00", grand_total_amount="115.00")
        rep_u1 = engine.validate(make_result(inv_u1), net_policy)
        assert rep_u1.overall_status == OverallValidationStatus.INVALID
        assert any(f.code == "U1_NET_DISCOUNT_UPPER_BOUND_EXCEEDED" for f in rep_u1.findings)

        # U2: GROSS line ext = 110.00 <= q*p + tax_amount (100 + 10) must NOT false-fail net bound -> NEEDS_REVIEW_INCOMPLETE
        inv_u2_ok = make_invoice(line_items=[make_inv_line(discount_amount=None, tax_rate=None, tax_amount="10.00", extended_total="110.00")], discount_amount=None)
        rep_u2_ok = engine.validate(make_result(inv_u2_ok), gross_policy)
        assert rep_u2_ok.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert rep_u2_ok.is_financially_valid is None

        # U2 exceeded: GROSS line ext = 112.00 > 100 + 10 + 0.01 -> INVALID
        inv_u2_bad = make_invoice(line_items=[make_inv_line(discount_amount=None, tax_rate=None, tax_amount="10.00", extended_total="112.00")])
        rep_u2_bad = engine.validate(make_result(inv_u2_bad), gross_policy)
        assert rep_u2_bad.overall_status == OverallValidationStatus.INVALID
        assert any(f.code == "U2_GROSS_TAX_AMOUNT_UPPER_BOUND_EXCEEDED" for f in rep_u2_bad.findings)

        # U3 exceeded: GROSS line rate=0.10, tax_amount=None, ext=115.00 > 100*(1.10)=110 -> INVALID
        inv_u3_bad = make_invoice(line_items=[make_inv_line(discount_amount=None, tax_rate="0.10", tax_amount=None, extended_total="115.00")])
        rep_u3_bad = engine.validate(make_result(inv_u3_bad), gross_policy)
        assert rep_u3_bad.overall_status == OverallValidationStatus.INVALID
        assert any(f.code == "U3_GROSS_TAX_RATE_UPPER_BOUND_EXCEEDED" for f in rep_u3_bad.findings)

        # U4: GROSS line missing discount, rate, AND tax_amount -> MUST NOT fail on net bound (ext=115 > 100 stays INSUFFICIENT_EVIDENCE)
        inv_u4 = make_invoice(line_items=[make_inv_line(discount_amount=None, tax_rate=None, tax_amount=None, extended_total="115.00")], discount_amount=None, tax_amount=None)
        rep_u4 = engine.validate(make_result(inv_u4), gross_policy)
        assert rep_u4.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert rep_u4.is_financially_valid is None

        # U5: Header grand_total 115.00 > subtotal(100) + hdr_tax(10) + 0.02 even with hdr discount=None -> INVALID
        inv_u5 = make_invoice(line_items=[make_inv_line()], discount_amount=None, grand_total_amount="115.00")
        rep_u5 = engine.validate(make_result(inv_u5), net_policy)
        assert rep_u5.overall_status == OverallValidationStatus.INVALID
        assert any(f.code == "U5_HEADER_DISCOUNT_UPPER_BOUND_EXCEEDED" for f in rep_u5.findings)


class TestNetAndGrossTaxMatrices:
    @pytest.mark.parametrize(
        "rate,amt,hdr_tax,expected_status,expected_valid",
        [
            ("0", None, "0.00", OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE, None),   # L1
            ("0", "0", "0.00", OverallValidationStatus.VALID, True),                     # L2 -> H5
            ("0", "5.00", "5.00", OverallValidationStatus.INVALID, False),               # L3 (rate 0, amt > 0)
            ("0.10", "0", "0.00", OverallValidationStatus.INVALID, False),               # L4 (rate > 0, amt 0)
            ("0.10", None, "10.00", OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE, None),  # L5
            (None, "0", "0.00", OverallValidationStatus.VALID, True),                    # L6 -> H5
            (None, "10.00", "10.00", OverallValidationStatus.VALID, True),               # L7 -> H7
            (None, None, "10.00", OverallValidationStatus.VALID, True),                  # L8 -> H7 (positive header tax!)
            (None, None, "0.00", OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE, None), # L8 -> H3 (unconfirmed zero!)
            ("1.50", "10.00", "10.00", OverallValidationStatus.INVALID, False),          # L11 (rate > 1.0)
            ("0.10", "10.00", "10.00", OverallValidationStatus.VALID, True),             # L12
        ],
    )
    def test_net_line_tax_matrix_l1_to_l12(self, engine, net_policy, rate, amt, hdr_tax, expected_status, expected_valid):
        line = make_inv_line(tax_rate=rate, tax_amount=amt, extended_total="100.00")
        gt = str(Decimal("100.00") + Decimal(hdr_tax))
        inv = make_invoice(line_items=[line], subtotal_amount="100.00", tax_amount=hdr_tax, discount_amount="0.00", grand_total_amount=gt)
        rep = engine.validate(make_result(inv), net_policy)

        assert rep.overall_status == expected_status
        assert rep.is_financially_valid is expected_valid

    def test_l8_to_h7_cross_reference_exact_rule_outcome(self, engine, net_policy):
        # Explicitly verify Correction 5: L8 positive header-level tax maps to H7 (NOT_APPLICABLE line tax), not H5!
        line = make_inv_line(tax_rate=None, tax_amount=None, extended_total="100.00")
        inv = make_invoice(line_items=[line], subtotal_amount="100.00", tax_amount="10.00", discount_amount="0.00", grand_total_amount="110.00")
        rep = engine.validate(make_result(inv), net_policy)

        assert rep.overall_status == OverallValidationStatus.VALID
        assert rep.is_financially_valid is True
        ltax_outcome = next(o for o in rep.rule_outcomes if o.rule_id == "FIN-LTAX-001")
        tax_outcome = next(o for o in rep.rule_outcomes if o.rule_id == "FIN-TAX-001")
        assert ltax_outcome.status == RuleExecutionStatus.NOT_APPLICABLE
        assert ltax_outcome.reason_code == "L8_H7_HEADER_LEVEL_TAX"
        assert tax_outcome.status == RuleExecutionStatus.VALID
        assert tax_outcome.reason_code == "H7_HEADER_LEVEL_POSITIVE_TAX"
        assert "FIN-LTAX-001" in rep.executed_rule_ids

    def test_gross_includes_tax_valid_and_double_counting_prevented(self, engine, gross_policy):
        # Clean GROSS invoice: line net=100, line tax=10, extended_total=110; subtotal=100, tax=10, grand_total=110
        line = make_inv_line(tax_rate="0.10", tax_amount="10.00", extended_total="110.00")
        inv = make_invoice(line_items=[line], subtotal_amount="100.00", tax_amount="10.00", discount_amount="0.00", grand_total_amount="110.00")
        rep = engine.validate(make_result(inv), gross_policy)
        assert rep.overall_status == OverallValidationStatus.VALID
        assert rep.is_financially_valid is True

        # Double-counted tax trap: header grand_total=120 (subtotal 110 + tax 10) while line net is 100 -> INVALID
        inv_double_a = make_invoice(line_items=[line], subtotal_amount="110.00", tax_amount="10.00", discount_amount="0.00", grand_total_amount="120.00")
        rep_double_a = engine.validate(make_result(inv_double_a), gross_policy)
        assert rep_double_a.overall_status == OverallValidationStatus.INVALID
        assert rep_double_a.is_financially_valid is False

        # Double-counted tax trap B: subtotal=100, tax=10, grand_total=120 != sum(ext)=110 -> INVALID
        inv_double_b = make_invoice(line_items=[line], subtotal_amount="100.00", tax_amount="10.00", discount_amount="0.00", grand_total_amount="120.00")
        rep_double_b = engine.validate(make_result(inv_double_b), gross_policy)
        assert rep_double_b.overall_status == OverallValidationStatus.INVALID
        assert rep_double_b.is_financially_valid is False

    def test_gross_header_tax_matrix_all_7_cases_gh1_to_gh7(self, engine, gross_policy):
        # GH1: Positive header tax with ALL line tax_amounts missing -> never proves line allocation -> INSUFFICIENT_EVIDENCE
        inv_gh1 = make_invoice(
            line_items=[make_inv_line(tax_rate=None, tax_amount=None, extended_total="110.00")],
            subtotal_amount="100.00", tax_amount="10.00", discount_amount="0.00", grand_total_amount="110.00",
        )
        rep_gh1 = engine.validate(make_result(inv_gh1), gross_policy)
        assert rep_gh1.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert rep_gh1.is_financially_valid is None
        assert any(f.code == "GH1_GROSS_MODE_MISSING_LINE_TAX_ALLOCATION" for f in rep_gh1.findings)

        # GH2: Positive header tax with SOME line taxes missing (overflow -> INVALID, under -> INSUFFICIENT_EVIDENCE)
        l1 = make_inv_line(line_number=1, quantity="1", unit_price="100.00", tax_rate="0.10", tax_amount="10.00", extended_total="110.00")
        l2_miss = make_inv_line(line_number=2, quantity="1", unit_price="100.00", tax_rate=None, tax_amount=None, extended_total="105.00")
        inv_gh2_inc = make_invoice(line_items=[l1, l2_miss], subtotal_amount="200.00", tax_amount="15.00", discount_amount="0.00", grand_total_amount="215.00")
        rep_gh2_inc = engine.validate(make_result(inv_gh2_inc), gross_policy)
        assert rep_gh2_inc.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE

        inv_gh2_over = make_invoice(line_items=[l1, l2_miss], subtotal_amount="200.00", tax_amount="5.00", discount_amount="0.00", grand_total_amount="205.00")
        rep_gh2_over = engine.validate(make_result(inv_gh2_over), gross_policy)
        assert rep_gh2_over.overall_status == OverallValidationStatus.INVALID
        assert any(f.code == "GH2_H7_PARTIAL_LINE_TAX_EXCEEDS_HEADER_TAX" for f in rep_gh2_over.findings)

        # GH3: Positive header tax with ALL line taxes present (mismatch -> INVALID)
        l2_ok = make_inv_line(line_number=2, quantity="1", unit_price="100.00", tax_rate="0.10", tax_amount="10.00", extended_total="110.00")
        inv_gh3_bad = make_invoice(line_items=[l1, l2_ok], subtotal_amount="200.00", tax_amount="25.00", discount_amount="0.00", grand_total_amount="225.00")
        rep_gh3_bad = engine.validate(make_result(inv_gh3_bad), gross_policy)
        assert rep_gh3_bad.overall_status == OverallValidationStatus.INVALID
        assert any(f.code == "GH3_H7_HEADER_LINE_TAX_SUM_MISMATCH" for f in rep_gh3_bad.findings)

        # GH4: Zero header tax with missing line tax under STANDARD -> NEEDS_REVIEW_INCOMPLETE
        inv_gh4 = make_invoice(
            line_items=[make_inv_line(tax_rate="0", tax_amount=None, extended_total="100.00")],
            subtotal_amount="100.00", tax_amount="0.00", discount_amount="0.00", grand_total_amount="100.00",
        )
        rep_gh4 = engine.validate(make_result(inv_gh4), gross_policy)
        assert rep_gh4.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert rep_gh4.is_financially_valid is None

        # GH5: Zero header tax with explicit zero line taxes -> VALID
        inv_gh5 = make_invoice(
            line_items=[make_inv_line(tax_rate="0", tax_amount="0.00", extended_total="100.00")],
            subtotal_amount="100.00", tax_amount="0.00", discount_amount="0.00", grand_total_amount="100.00",
        )
        rep_gh5 = engine.validate(make_result(inv_gh5), gross_policy)
        assert rep_gh5.overall_status == OverallValidationStatus.VALID
        assert rep_gh5.is_financially_valid is True

        # GH6: Missing header tax with known line taxes -> never synthesizes header tax -> NEEDS_REVIEW_INCOMPLETE
        inv_gh6 = make_invoice(
            line_items=[make_inv_line(tax_rate="0.10", tax_amount="10.00", extended_total="110.00")],
            subtotal_amount="100.00", tax_amount=None, discount_amount="0.00", grand_total_amount="110.00",
        )
        rep_gh6 = engine.validate(make_result(inv_gh6), gross_policy)
        assert rep_gh6.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert rep_gh6.is_financially_valid is None
        assert any(f.code == "GH6_HEADER_TAX_MISSING" for f in rep_gh6.findings)

        # GH7: Trusted exempt / zero-tax resolves missing line/header taxes cleanly -> VALID
        inv_gh7 = make_invoice(
            line_items=[make_inv_line(tax_rate=None, tax_amount=None, extended_total="100.00")],
            subtotal_amount="100.00", tax_amount=None, discount_amount="0.00", grand_total_amount="100.00",
        )
        ctx_exempt = TrustedDocumentValidationContext(
            tax_applicability=TaxApplicabilityMode.EXPLICITLY_TAX_EXEMPT,
            tax_context_source="GOV-EXEMPT-CERT",
        )
        rep_gh7 = engine.validate(make_result(inv_gh7), gross_policy, trusted_context=ctx_exempt)
        assert rep_gh7.overall_status == OverallValidationStatus.VALID
        assert rep_gh7.is_financially_valid is True


class TestRoundingTolerancesOtherDocsAndProvenance:
    def test_pre_header_discount_basis_vs_post_header_discount(self, engine, explicit_tolerance):
        # Line sum tax = 10.00, header tax = 10.00, header discount = 20.00
        line = make_inv_line(tax_rate="0.10", tax_amount="10.00", extended_total="100.00")
        inv = make_invoice(line_items=[line], subtotal_amount="100.00", discount_amount="20.00", tax_amount="10.00", grand_total_amount="90.00")

        pol_pre = FinancialValidationPolicy(
            header_tax_basis=HeaderTaxBasis.PRE_HEADER_DISCOUNT,
            tolerance_policy=explicit_tolerance,
        )
        rep_pre = engine.validate(make_result(inv), pol_pre)
        assert rep_pre.overall_status == OverallValidationStatus.VALID
        assert rep_pre.is_financially_valid is True

        pol_post = FinancialValidationPolicy(
            header_tax_basis=HeaderTaxBasis.POST_HEADER_DISCOUNT,
            tolerance_policy=explicit_tolerance,
        )
        rep_post = engine.validate(make_result(inv), pol_post)
        assert rep_post.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert any(f.code == "POST_DISCOUNT_LINE_TAX_ALLOCATION_AMBIGUOUS" for f in rep_post.findings)

    def test_tolerance_boundaries_exact_pass_and_exceed_fail(self, engine, net_policy):
        # diff == line_tolerance (0.01) passes; diff == 0.02 fails
        l_ok = make_inv_line(quantity="3", unit_price="33.33", discount_amount="0.00", tax_rate=None, tax_amount="10.00", extended_total="100.00")
        inv_ok = make_invoice(line_items=[l_ok], subtotal_amount="100.00", tax_amount="10.00", discount_amount="0.00", grand_total_amount="110.00")
        assert engine.validate(make_result(inv_ok), net_policy).overall_status == OverallValidationStatus.VALID

        l_bad = make_inv_line(quantity="3", unit_price="33.33", discount_amount="0.00", tax_rate=None, tax_amount="10.00", extended_total="100.01")
        inv_bad = make_invoice(line_items=[l_bad], subtotal_amount="100.01", tax_amount="10.00", discount_amount="0.00", grand_total_amount="110.01")
        assert engine.validate(make_result(inv_bad), net_policy).overall_status == OverallValidationStatus.INVALID

    def test_po_quotation_and_date_chronology(self, engine, net_policy):
        assert engine.validate(make_result(make_po()), net_policy).overall_status == OverallValidationStatus.VALID
        assert engine.validate(make_result(make_quotation()), net_policy).overall_status == OverallValidationStatus.VALID

        bad_po = make_po(expected_delivery_date=date(2024, 2, 1))  # precedes issue_date 2024-03-01
        rep_bad = engine.validate(make_result(bad_po), net_policy)
        assert rep_bad.overall_status == OverallValidationStatus.INVALID
        assert any(f.rule_id == "FIN-DATE-001" for f in rep_bad.findings)

    def test_provenance_aware_validation_gate(self, engine, explicit_tolerance):
        line = make_inv_line(
            provenance={
                f: FieldProvenance(extraction_status=ExtractionStatus.EXTRACTED_EXACT)
                for f in ("quantity", "unit_price", "discount_amount", "tax_rate", "tax_amount", "extended_total")
            }
        )
        inv_unverified_hdr = make_invoice(
            line_items=[line],
            provenance={"grand_total_amount": FieldProvenance(extraction_status=ExtractionStatus.UNVERIFIED)},
        )
        pol = FinancialValidationPolicy(
            tolerance_policy=explicit_tolerance,
            require_verified_provenance_for_financials=True,
        )
        rep = engine.validate(make_result(inv_unverified_hdr), pol)
        assert rep.overall_status == OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE
        assert rep.is_financially_valid is None
        assert any(f.rule_id == "FIN-PROV-001" for f in rep.findings)

    @pytest.mark.parametrize(
        "rate,amt,ext,hdr_tax,expected_status,expected_valid",
        [
            ("0", None, "100.00", "0.00", OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE, None),    # G-L1 pass ceiling
            ("0", None, "105.00", "0.00", OverallValidationStatus.INVALID, False),                   # G-L1 exceed ceiling
            ("0", "0", "100.00", "0.00", OverallValidationStatus.VALID, True),                       # G-L2
            ("0", "5.00", "105.00", "5.00", OverallValidationStatus.INVALID, False),                 # G-L3
            ("0.10", "0", "100.00", "0.00", OverallValidationStatus.INVALID, False),                 # G-L4
            ("0.10", None, "110.00", "10.00", OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE, None),# G-L5 pass ceiling
            ("0.10", None, "115.00", "10.00", OverallValidationStatus.INVALID, False),               # G-L5 exceed ceiling
            (None, "0", "100.00", "0.00", OverallValidationStatus.VALID, True),                      # G-L6
            (None, "10.00", "110.00", "10.00", OverallValidationStatus.VALID, True),                 # G-L7
            (None, None, "105.00", "5.00", OverallValidationStatus.NEEDS_REVIEW_INCOMPLETE, None),   # G-L8
            ("1.20", "10.00", "110.00", "10.00", OverallValidationStatus.INVALID, False),            # G-L11
            ("0.10", "10.00", "110.00", "10.00", OverallValidationStatus.VALID, True),               # G-L12
        ],
    )
    def test_gross_line_tax_matrix_gl1_to_gl12(
        self, engine, gross_policy, rate, amt, ext, hdr_tax, expected_status, expected_valid
    ):
        line = make_inv_line(tax_rate=rate, tax_amount=amt, extended_total=ext)
        gt = str(Decimal("100.00") + Decimal(hdr_tax))
        inv = make_invoice(line_items=[line], subtotal_amount="100.00", tax_amount=hdr_tax, discount_amount="0.00", grand_total_amount=gt)
        rep = engine.validate(make_result(inv), gross_policy)
        assert rep.overall_status == expected_status
        assert rep.is_financially_valid is expected_valid

    def test_currency_scale_jpy_zero_and_kwd_three_decimals(self, engine, explicit_tolerance):
        # JPY scale=0 (ROUND_HALF_UP): 3 * 33.3333 = 99.9999 -> 100
        line_jpy = make_inv_line(quantity="3", unit_price="33.3333", discount_amount="0", tax_rate=None, tax_amount="10", extended_total="100")
        inv_jpy = make_invoice(line_items=[line_jpy], currency="JPY", subtotal_amount="100", tax_amount="10", discount_amount="0", grand_total_amount="110")
        pol = FinancialValidationPolicy(tolerance_policy=explicit_tolerance)
        rep_jpy = engine.validate(make_result(inv_jpy), pol)
        assert rep_jpy.overall_status == OverallValidationStatus.VALID
        assert rep_jpy.policy_snapshot.resolved_currency_scale == 0

        # KWD scale=3
        line_kwd = make_inv_line(quantity="1", unit_price="10.125", discount_amount="0.000", tax_rate="0.00", tax_amount="0.000", extended_total="10.125")
        inv_kwd = make_invoice(line_items=[line_kwd], currency="KWD", subtotal_amount="10.125", tax_amount="0.000", discount_amount="0.000", grand_total_amount="10.125")
        rep_kwd = engine.validate(make_result(inv_kwd), pol)
        assert rep_kwd.overall_status == OverallValidationStatus.VALID
        assert rep_kwd.policy_snapshot.resolved_currency_scale == 3
