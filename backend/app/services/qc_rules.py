"""Pass / fail rules shared by sample QC and PO (incoming) QC, and the sample request's next status.
Self-check: python -m app.services.qc_rules"""
from decimal import Decimal, InvalidOperation
from typing import Optional

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text

NUMERIC_TYPES = ("NUMERIC", "PERCENTAGE", "TEMPERATURE", "WEIGHT", "DIMENSION")
PARAM_TYPES = ("TEXT", "DROPDOWN", "PASSFAIL", "YESNO") + NUMERIC_TYPES


class result_in(BaseModel):
    parameter: str = Field(min_length=1, max_length=100)
    ptype: str = "TEXT"
    unit: Optional[str] = Field(None, max_length=20)
    expected: Optional[str] = Field(None, max_length=100)
    min_val: Optional[Decimal] = None
    max_val: Optional[Decimal] = None
    actual: str = Field(min_length=1, max_length=100)
    result: Optional[str] = None          # inspector's PASS / FAIL, used only when the rule cannot decide


def evaluate(r: result_in) -> str:
    """Configured limits decide; the inspector cannot override them. Without a rule the inspector decides."""
    t = r.ptype.upper()
    if t not in PARAM_TYPES:
        raise HTTPException(400, f"Unknown parameter type {r.ptype}.")
    if t in NUMERIC_TYPES and (r.min_val is not None or r.max_val is not None):
        try:
            v = Decimal(r.actual.strip())
        except InvalidOperation:
            raise HTTPException(400, f"'{r.parameter}': enter the actual value as a number.")
        ok = (r.min_val is None or v >= r.min_val) and (r.max_val is None or v <= r.max_val)
        return "PASS" if ok else "FAIL"
    if t == "PASSFAIL" and r.actual.strip().upper() in ("PASS", "FAIL"):
        return r.actual.strip().upper()
    if t in ("YESNO", "DROPDOWN") and (r.expected or "").strip():
        return "PASS" if r.actual.strip().lower() == r.expected.strip().lower() else "FAIL"
    if (r.result or "").upper() in ("PASS", "FAIL"):
        return r.result.upper()
    raise HTTPException(400, f"'{r.parameter}': choose Pass or Fail.")


async def save_inspection(db, *, inspection_no: str, source: str, results: list[result_in], user_id: int, inspection_date,
                          smp_item_id=None, purchase_item_id=None, attempt: int = 1, inspection_type=None, remarks=None,
                          attachment=None, force_fail: bool = False) -> str:
    graded = [(r, evaluate(r)) for r in results]
    overall = "FAIL" if force_fail or any(x == "FAIL" for _, x in graded) else "PASS"
    iid = (await db.execute(text("""INSERT INTO qc_inspections (inspection_no, source, smp_item_id, purchase_item_id, attempt, inspection_date,
        inspection_type, result, remarks, attachment, inspector_id) VALUES (:no, :s, :si, :pi, :a, :d, :t, :r, :rm, :at, :u) RETURNING id"""),
        {"no": inspection_no, "s": source, "si": smp_item_id, "pi": purchase_item_id, "a": attempt, "d": inspection_date, "t": inspection_type,
         "r": overall, "rm": remarks, "at": attachment, "u": user_id})).scalar()
    for r, res in graded:
        await db.execute(text("""INSERT INTO qc_results (inspection_id, parameter, ptype, unit, expected, min_val, max_val, actual, result)
            VALUES (:i, :p, :t, :u, :e, :lo, :hi, :a, :r)"""),
            {"i": iid, "p": r.parameter, "t": r.ptype.upper(), "u": r.unit, "e": r.expected, "lo": r.min_val, "hi": r.max_val,
             "a": r.actual, "r": res})
    return overall


def sample_status(items: list[tuple[str, str]], dispatched: bool) -> str:
    """items = [(feedback_status, qc_status)]. A purchase needs every sample approved by the customer AND passed by QC;
    time passing never approves anything."""
    fb = [f for f, _ in items]
    qc = [q for _, q in items]
    if "FAILED" in qc:
        return "QC_REJECTED"
    if "MODIFICATION_REQUIRED" in fb:
        return "MODIFICATION_REQUIRED"
    if "REJECTED" in fb:
        return "CLOSED"
    if all(f == "APPROVED" for f in fb) and all(q == "PASSED" for q in qc):
        return "APPROVED_FOR_PURCHASE"
    if not dispatched:
        return "PREPARED"
    return "QC_PENDING" if all(f == "APPROVED" for f in fb) else "FEEDBACK_PENDING"


if __name__ == "__main__":
    R = lambda **k: evaluate(result_in(parameter="p", **k))
    assert R(ptype="TEMPERATURE", max_val=-18, actual="-19") == "PASS"
    assert R(ptype="TEMPERATURE", max_val=-18, actual="-12", result="PASS") == "FAIL"     # limit beats the inspector
    assert R(ptype="WEIGHT", min_val=495, max_val=505, actual="498") == "PASS"
    assert R(ptype="YESNO", expected="Yes", actual="no") == "FAIL"
    assert R(ptype="TEXT", actual="Different", result="FAIL") == "FAIL"
    assert sample_status([("APPROVED", "PASSED")], True) == "APPROVED_FOR_PURCHASE"
    assert sample_status([("APPROVED", "PENDING")], True) == "QC_PENDING"
    assert sample_status([("PENDING", "PASSED")], True) == "FEEDBACK_PENDING"
    assert sample_status([("PENDING", "PASSED")], False) == "PREPARED"
    assert sample_status([("APPROVED", "PASSED"), ("MODIFICATION_REQUIRED", "PASSED")], True) == "MODIFICATION_REQUIRED"
    assert sample_status([("APPROVED", "FAILED")], True) == "QC_REJECTED"
    print("qc rules OK")
