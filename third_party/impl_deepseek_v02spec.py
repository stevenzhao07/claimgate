#!/usr/bin/env python3
import json
import os
import sys
import hashlib
from typing import Any, Dict, List, Optional, Tuple, Union
from pathlib import Path
from enum import Enum

class Verdict(Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    SKIP = "SKIP"

class ReasonCode:
    UNKNOWN_OP = "unknown-op"
    NO_EVIDENCE = "no-evidence"
    TRAVERSAL = "traversal"
    MISSING = "missing"
    BADJSON = "badjson"
    NOPOINTER = "nopointer"
    BADWHERE = "badwhere"
    WHERE_NOT_LIST = "where-not-list"
    NOFIELD = "nofield"
    BADSELECT = "badselect"
    SELECT_MISS = "select-miss"
    SELECT_AMBIGUOUS = "select-ambiguous"
    PICK_MISSING = "pick-missing"
    BADAGG = "badagg"
    NOAGGDATA = "noaggdata"
    DENOMINATOR_ZERO = "denominator-zero"
    DELTA_NOT_NUMERIC = "delta-not-numeric"
    BEFORE_ZERO = "before-zero"
    NOT_NUMERIC = "not-numeric"
    NOT_NUMERIC_OR_NO_TOL = "not-numeric-or-no-tol"
    AGG_NOT_NUMERIC = "agg-not-numeric"
    COMPARE_NOT_NUMERIC = "compare-not-numeric"
    RESOLVED = "resolved"
    EQ_MATCH = "eq-match"
    EQ_MISMATCH = "eq-mismatch"
    GTE_OK = "gte-ok"
    GTE_VIOLATED = "gte-violated"
    LTE_OK = "lte-ok"
    LTE_VIOLATED = "lte-violated"
    WITHIN_TOL = "within-tol"
    BEYOND_TOL = "beyond-tol"
    SUM_EQ_OK = "sum_eq-ok"
    SUM_EQ_MISMATCH = "sum_eq-mismatch"
    COUNT_EQ_OK = "count_eq-ok"
    COUNT_EQ_MISMATCH = "count_eq-mismatch"
    COUNT_WHERE_OK = "count_where-ok"
    COUNT_WHERE_MISMATCH = "count_where-mismatch"

def is_path_traversal(path: str) -> bool:
    try:
        path_bytes = path.encode('utf-8')
        if b'\x00' in path_bytes:
            return True
        path_obj = Path(path)
        if path_obj.is_absolute():
            return True
        if '..' in path_obj.parts:
            return True
        if '\\' in path and '/' in path:
            return True
        return False
    except:
        return True

def safe_read_json(filepath: Path) -> Tuple[Optional[Dict], Optional[str]]:
    try:
        content = filepath.read_bytes()
        if content.startswith(b'\xEF\xBB\xBF'):
            content = content[3:]
        try:
            data = json.loads(content.decode('utf-8'))
            return data, None
        except json.JSONDecodeError:
            return None, ReasonCode.BADJSON
        except UnicodeDecodeError:
            return None, ReasonCode.BADJSON
    except IOError:
        return None, ReasonCode.MISSING

def resolve_pointer(data: Any, pointer: str) -> Tuple[Any, Optional[str]]:
    if not pointer:
        return data, None
    
    parts = pointer.split('.')
    current = data
    
    for part in parts:
        if '[' in part:
            base, indices = part.split('[', 1)
            indices = indices.rstrip(']')
            if base:
                try:
                    current = current[base]
                except (KeyError, TypeError):
                    return None, ReasonCode.NOPOINTER
            
            for index in indices.split(']['):
                if index == '*':
                    if not isinstance(current, list):
                        return None, ReasonCode.NOPOINTER
                    result = []
                    for item in current:
                        result.append(item)
                    current = result
                    continue
                
                try:
                    idx = int(index)
                except ValueError:
                    return None, ReasonCode.NOPOINTER
                
                if not isinstance(current, list) or idx < 0 or idx >= len(current):
                    return None, ReasonCode.NOPOINTER
                current = current[idx]
        else:
            try:
                current = current[part]
            except (KeyError, TypeError):
                return None, ReasonCode.NOPOINTER
    
    return current, None

def apply_where(data: Any, where: Dict) -> Tuple[Any, Optional[str]]:
    if not isinstance(data, list):
        return None, ReasonCode.WHERE_NOT_LIST
    
    field = where.get('field')
    op = where.get('op')
    value = where.get('value')
    
    if not field or not op or 'value' not in where:
        return None, ReasonCode.BADWHERE
    
    filtered = []
    for item in data:
        if not isinstance(item, dict):
            continue
        if field not in item:
            continue
        
        item_value = item[field]
        if op == 'eq':
            if item_value == value:
                filtered.append(item)
        elif op == 'gte':
            if not isinstance(item_value, (int, float)) or not isinstance(value, (int, float)):
                continue
            if item_value >= value:
                filtered.append(item)
        elif op == 'lte':
            if not isinstance(item_value, (int, float)) or not isinstance(value, (int, float)):
                continue
            if item_value <= value:
                filtered.append(item)
        elif op == 'gt':
            if not isinstance(item_value, (int, float)) or not isinstance(value, (int, float)):
                continue
            if item_value > value:
                filtered.append(item)
        elif op == 'lt':
            if not isinstance(item_value, (int, float)) or not isinstance(value, (int, float)):
                continue
            if item_value < value:
                filtered.append(item)
        else:
            return None, ReasonCode.BADWHERE
    
    return filtered, None

def apply_select(data: Any, select: Dict) -> Tuple[Any, Optional[str]]:
    if not isinstance(data, list):
        return None, ReasonCode.WHERE_NOT_LIST
    
    field = select.get('field')
    select_value = select.get('value')
    pick = select.get('pick')
    
    if not field or 'value' not in select:
        return None, ReasonCode.BADSELECT
    
    matched = []
    for item in data:
        if not isinstance(item, dict):
            continue
        if field not in item:
            continue
        if item[field] == select_value:
            matched.append(item)
    
    if len(matched) == 0:
        return None, ReasonCode.SELECT_MISS
    if len(matched) > 1:
        return None, ReasonCode.SELECT_AMBIGUOUS
    
    selected = matched[0]
    if pick:
        if pick not in selected:
            return None, ReasonCode.PICK_MISSING
        return selected[pick], None
    return selected, None

def apply_aggregate(data: Any, aggregate: str) -> Tuple[Any, Optional[str]]:
    if aggregate == 'sum':
        if not isinstance(data, list):
            return None, ReasonCode.BADAGG
        if not data:
            return None, ReasonCode.NOAGGDATA
        total = 0.0
        for item in data:
            if not isinstance(item, (int, float)):
                return None, ReasonCode.AGG_NOT_NUMERIC
            total += item
        return total, None
    elif aggregate == 'mean':
        if not isinstance(data, list):
            return None, ReasonCode.BADAGG
        if not data:
            return None, ReasonCode.NOAGGDATA
        total = 0.0
        for item in data:
            if not isinstance(item, (int, float)):
                return None, ReasonCode.AGG_NOT_NUMERIC
            total += item
        return total / len(data), None
    elif aggregate == 'max':
        if not isinstance(data, list):
            return None, ReasonCode.BADAGG
        if not data:
            return None, ReasonCode.NOAGGDATA
        max_val = None
        for item in data:
            if not isinstance(item, (int, float)):
                return None, ReasonCode.AGG_NOT_NUMERIC
            if max_val is None or item > max_val:
                max_val = item
        return max_val, None
    elif aggregate == 'min':
        if not isinstance(data, list):
            return None, ReasonCode.BADAGG
        if not data:
            return None, ReasonCode.NOAGGDATA
        min_val = None
        for item in data:
            if not isinstance(item, (int, float)):
                return None, ReasonCode.AGG_NOT_NUMERIC
            if min_val is None or item < min_val:
                min_val = item
        return min_val, None
    elif aggregate == 'count':
        if not isinstance(data, list):
            return None, ReasonCode.BADAGG
        return len(data), None
    elif aggregate == 'len':
        if isinstance(data, (list, dict, str)):
            return len(data), None
        return None, ReasonCode.BADAGG
    else:
        return None, ReasonCode.BADAGG

def resolve_evidence(evidence_dir: Path, evidence: Dict, prefix: str = "") -> Tuple[Any, Optional[str]]:
    if 'file' not in evidence:
        return None, ReasonCode.NO_EVIDENCE
    
    file_path = evidence['file']
    if is_path_traversal(file_path):
        return None, ReasonCode.TRAVERSAL
    
    full_path = evidence_dir / file_path
    if not full_path.exists():
        return None, (prefix + ReasonCode.MISSING) if prefix else ReasonCode.MISSING
    
    json_data, error = safe_read_json(full_path)
    if error:
        return None, (prefix + error) if prefix else error
    
    pointer = evidence.get('pointer', '')
    resolved, error = resolve_pointer(json_data, pointer)
    if error:
        return None, (prefix + error) if prefix else error
    
    where = evidence.get('where')
    if where is None and 'where' in evidence:
        where = evidence['where']
    
    if where is not None:
        resolved, error = apply_where(resolved, where)
        if error:
            return None, (prefix + error) if prefix else error
    
    select = evidence.get('select')
    if select is None and 'select' in evidence:
        select = evidence['select']
    
    if select is not None:
        resolved, error = apply_select(resolved, select)
        if error:
            return None, (prefix + error) if prefix else error
    
    aggregate = evidence.get('aggregate')
    if aggregate is None and 'aggregate' in evidence:
        aggregate = evidence['aggregate']
    
    if aggregate is not None:
        resolved, error = apply_aggregate(resolved, aggregate)
        if error:
            return None, (prefix + error) if prefix else error
    
    return resolved, None

def strict_equal(a: Any, b: Any) -> bool:
    if a is None and b is None:
        return True
    if type(a) != type(b):
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return a == b
        return False
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, (list, dict)):
        if len(a) != len(b):
            return False
        if isinstance(a, list):
            for x, y in zip(a, b):
                if not strict_equal(x, y):
                    return False
        else:
            for key in a:
                if key not in b:
                    return False
                if not strict_equal(a[key], b[key]):
                    return False
        return True
    return a == b

def within_tolerance(value: float, expect: float, tol: float) -> bool:
    if expect == 0:
        return abs(value) <= tol
    return abs(value - expect) <= abs(expect) * tol

def evaluate_claim(evidence_dir: Path, claim: Dict) -> Tuple[Verdict, str, Any]:
    op = claim.get('op')
    if not op:
        return Verdict.FAIL, ReasonCode.UNKNOWN_OP, None
    
    evidence = claim.get('evidence', {})
    if op == 'exists':
        if 'file' not in evidence:
            return Verdict.SKIP, ReasonCode.NO_EVIDENCE, None
        if is_path_traversal(evidence['file']):
            return Verdict.SKIP, ReasonCode.TRAVERSAL, None
        full_path = evidence_dir / evidence['file']
        if not full_path.exists():
            return Verdict.SKIP, ReasonCode.MISSING, None
        pointer = evidence.get('pointer', '')
        json_data, error = safe_read_json(full_path)
        if error:
            return Verdict.SKIP, error, None
        resolved, error = resolve_pointer(json_data, pointer)
        if error:
            return Verdict.SKIP, error, None
        return Verdict.PASS, ReasonCode.RESOLVED, resolved
    
    elif op == 'eq':
        resolved, error = resolve_evidence(evidence_dir, evidence)
        if error:
            return Verdict.SKIP, error, resolved
        expect = claim.get('expect')
        if strict_equal(resolved, expect):
            return Verdict.PASS, ReasonCode.EQ_MATCH, resolved
        else:
            return Verdict.FAIL, ReasonCode.EQ_MISMATCH, resolved
    
    elif op in ('gte', 'lte'):
        resolved, error = resolve_evidence(evidence_dir, evidence)
        if error:
            return Verdict.SKIP, error, resolved
        if not isinstance(resolved, (int, float)):
            return Verdict.SKIP, ReasonCode.NOT_NUMERIC, resolved
        expect = claim.get('expect')
        if not isinstance(expect, (int, float)):
            return Verdict.SKIP, ReasonCode.COMPARE_NOT_NUMERIC, resolved
        if op == 'gte':
            if resolved >= expect:
                return Verdict.PASS, ReasonCode.GTE_OK, resolved
            else:
                return Verdict.FAIL, ReasonCode.GTE_VIOLATED, resolved
        else:
            if resolved <= expect:
                return Verdict.PASS, ReasonCode.LTE_OK, resolved
            else:
                return Verdict.FAIL, ReasonCode.LTE_VIOLATED, resolved
    
    elif op == 'approx_rel':
        tol = claim.get('tol')
        if tol is None:
            return Verdict.FAIL, ReasonCode.NOT_NUMERIC_OR_NO_TOL, None
        resolved, error = resolve_evidence(evidence_dir, evidence)
        if error:
            return Verdict.SKIP, error, resolved
        if not isinstance(resolved, (int, float)):
            return Verdict.SKIP, ReasonCode.NOT_NUMERIC, resolved
        expect = claim.get('expect')
        if not isinstance(expect, (int, float)):
            return Verdict.SKIP, ReasonCode.COMPARE_NOT_NUMERIC, resolved
        if within_tolerance(resolved, expect, tol):
            return Verdict.PASS, ReasonCode.WITHIN_TOL, resolved
        else:
            return Verdict.FAIL, ReasonCode.BEYOND_TOL, resolved
    
    elif op in ('sum_eq', 'count_eq'):
        resolved, error = resolve_evidence(evidence_dir, evidence)
        if error:
            return Verdict.SKIP, error, resolved
        if not isinstance(resolved, (int, float)):
            return Verdict.SKIP, ReasonCode.AGG_NOT_NUMERIC, resolved
        expect = claim.get('expect')
        if not isinstance(expect, (int, float)):
            return Verdict.SKIP, ReasonCode.COMPARE_NOT_NUMERIC, resolved
        if resolved == expect:
            return Verdict.PASS, f"{op}-ok", resolved
        else:
            return Verdict.FAIL, f"{op}-mismatch", resolved
    
    elif op == 'count_where':
        resolved, error = resolve_evidence(evidence_dir, evidence)
        if error:
            return Verdict.SKIP, error, resolved
        if not isinstance(resolved, int):
            return Verdict.SKIP, ReasonCode.NOT_NUMERIC, resolved
        expect = claim.get('expect')
        if not isinstance(expect, (int, float)):
            return Verdict.SKIP, ReasonCode.COMPARE_NOT_NUMERIC, resolved
        if resolved == expect:
            return Verdict.PASS, ReasonCode.COUNT_WHERE_OK, resolved
        else:
            return Verdict.FAIL, ReasonCode.COUNT_WHERE_MISMATCH, resolved
    
    elif op == 'select':
        resolved, error = resolve_evidence(evidence_dir, evidence)
        if error:
            return Verdict.SKIP, error, resolved
        expect = claim.get('expect')
        if isinstance(expect, str):
            if resolved == expect:
                return Verdict.PASS, ReasonCode.EQ_MATCH, resolved
            else:
                return Verdict.FAIL, ReasonCode.EQ_MISMATCH, resolved
        elif isinstance(expect, (int, float)):
            if not isinstance(resolved, (int, float)):
                return Verdict.SKIP, ReasonCode.NOT_NUMERIC, resolved
            tol = claim.get('tol', 0.001)
            if within_tolerance(resolved, expect, tol):
                return Verdict.PASS, ReasonCode.WITHIN_TOL, resolved
            else:
                return Verdict.FAIL, ReasonCode.BEYOND_TOL, resolved
        else:
            return Verdict.SKIP, ReasonCode.COMPARE_NOT_NUMERIC, resolved
    
    elif op == 'pct_of':
        numerator, error = resolve_evidence(evidence_dir, evidence)
        if error:
            return Verdict.SKIP, error, numerator
        denominator_evidence = claim.get('of', {})
        denominator, error = resolve_evidence(evidence_dir, denominator_evidence, 'denominator-')
        if error:
            return Verdict.SKIP, error, denominator
        
        if isinstance(numerator, list):
            numerator = len(numerator)
        if not isinstance(numerator, (int, float)):
            return Verdict.SKIP, ReasonCode.NOT_NUMERIC, numerator
        if not isinstance(denominator, (int, float)):
            return Verdict.SKIP, ReasonCode.DENOMINATOR_ZERO if denominator == 0 else ReasonCode.NOT_NUMERIC, denominator
        if denominator == 0:
            return Verdict.SKIP, ReasonCode.DENOMINATOR_ZERO, None
        
        pct = (numerator / denominator) * 100
        expect = claim.get('expect')
        if not isinstance(expect, (int, float)):
            return Verdict.SKIP, ReasonCode.COMPARE_NOT_NUMERIC, pct
        tol = claim.get('tol', 0.002)
        if within_tolerance(pct, expect, tol):
            return Verdict.PASS, ReasonCode.WITHIN_TOL, pct
        else:
            return Verdict.FAIL, ReasonCode.BEYOND_TOL, pct
    
    elif op == 'delta_pct':
        before_evidence = claim.get('before', {})
        before, error = resolve_evidence(evidence_dir, before_evidence, 'before-')
        if error:
            return Verdict.SKIP, error, before
        after_evidence = claim.get('after', {})
        after, error = resolve_evidence(evidence_dir, after_evidence, 'after-')
        if error:
            return Verdict.SKIP, error, after
        
        if not isinstance(before, (int, float)):
            return Verdict.SKIP, ReasonCode.NOT_NUMERIC, before
        if not isinstance(after, (int, float)):
            return Verdict.SKIP, ReasonCode.DELTA_NOT_NUMERIC, after
        if before == 0:
            return Verdict.SKIP, ReasonCode.BEFORE_ZERO, None
        
        delta = ((after - before) / before) * 100
        expect = claim.get('expect')
        if not isinstance(expect, (int, float)):
            return Verdict.SKIP, ReasonCode.COMPARE_NOT_NUMERIC, delta
        tol = claim.get('tol', 0.002)
        if within_tolerance(delta, expect, tol):
            return Verdict.PASS, ReasonCode.WITHIN_TOL, delta
        else:
            return Verdict.FAIL, ReasonCode.BEYOND_TOL, delta
    
    else:
        return Verdict.FAIL, ReasonCode.UNKNOWN_OP, None

def compute_file_sha256(path: Path) -> str:
    with path.open('rb') as f:
        return hashlib.sha256(f.read()).hexdigest()

def main():
    if len(sys.argv) < 3 or sys.argv[1] != 'check':
        print("Usage: python impl.py check <claims.json> --seal <out.json>")
        sys.exit(2)
    
    claims_file = sys.argv[2]
    seal_file = None
    if len(sys.argv) > 4 and sys.argv[3] == '--seal':
        seal_file = sys.argv[4]
    
    evidence_dir = Path.cwd()
    with open(claims_file, 'r', encoding='utf-8') as f:
        claims_data = json.load(f)
    
    claims = claims_data.get('claims', [])
    verdicts = []
    overall_verdict = Verdict.PASS
    file_hashes = {}
    
    for claim in claims:
        verdict, reason, recomputed = evaluate_claim(evidence_dir, claim)
        if verdict == Verdict.FAIL and overall_verdict != Verdict.FAIL:
            overall_verdict = Verdict.FAIL
        elif verdict == Verdict.SKIP and overall_verdict == Verdict.PASS:
            overall_verdict = Verdict.SKIP
        
        claim_id = claim.get('id', '')
        expect = claim.get('expect')
        verdicts.append({
            'id': claim_id,
            'verdict': verdict.value,
            'reason': reason,
            'recomputed': recomputed,
            'expect': expect
        })
        
        evidence = claim.get('evidence', {})
        if 'file' in evidence and evidence['file'] not in file_hashes:
            file_path = evidence_dir / evidence['file']
            if file_path.exists():
                file_hashes[evidence['file']] = compute_file_sha256(file_path)
    
    if seal_file:
        seal_data = {
            'tool': 'claimgate',
            'verdict': overall_verdict.value,
            'verdicts': verdicts,
            'sha256': file_hashes
        }
        with open(seal_file, 'w', encoding='utf-8') as f:
            json.dump(seal_data, f, indent=2)
    
    if overall_verdict == Verdict.FAIL:
        sys.exit(1)
    elif overall_verdict == Verdict.SKIP:
        sys.exit(3)
    else:
        sys.exit(0)

if __name__ == '__main__':
    main()