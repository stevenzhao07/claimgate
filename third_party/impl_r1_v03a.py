#!/usr/bin/env python3
import json
import os
import sys
import hashlib
from typing import Any, Dict, List, Optional, Tuple, Union
from pathlib import Path

def strict_eq(a: Any, b: Any) -> bool:
    if type(a) != type(b):
        return False
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 1e-9
    if isinstance(a, (list, dict)):
        if len(a) != len(b):
            return False
        if isinstance(a, list):
            return all(strict_eq(x, y) for x, y in zip(a, b))
        else:
            return all(k in b and strict_eq(v, b[k]) for k, v in a.items())
    return a == b

def within_tol(value: float, expect: float, tol: float) -> bool:
    if expect == 0:
        return abs(value) <= tol
    return abs(value - expect) <= abs(expect) * tol

def resolve_pointer(data: Any, pointer: str) -> Tuple[Any, Optional[str]]:
    if not pointer:
        return data, None
    parts = pointer.split('.')
    current = data
    for part in parts:
        if part.endswith('[*]'):
            key = part[:-3]
            if not isinstance(current, dict) or key not in current:
                return None, 'nopointer'
            if not isinstance(current[key], list):
                return None, 'nopointer'
            result = []
            for item in current[key]:
                if isinstance(item, dict):
                    result.append(item)
            return result, None
        elif '[*].' in part:
            key, rest = part.split('[*].', 1)
            if not isinstance(current, dict) or key not in current:
                return None, 'nopointer'
            if not isinstance(current[key], list):
                return None, 'nopointer'
            result = []
            for item in current[key]:
                if isinstance(item, dict) and rest in item:
                    result.append(item[rest])
            if not result:
                return None, 'nopointer'
            return result, None
        elif '[' in part and ']' in part:
            key, idx = part.split('[', 1)
            idx = idx[:-1]
            if key:
                if not isinstance(current, dict) or key not in current:
                    return None, 'nopointer'
                current = current[key]
            if not isinstance(current, list):
                return None, 'nopointer'
            try:
                if idx == '*':
                    return current, None
                idx = int(idx)
                if idx < 0 or idx >= len(current):
                    return None, 'nopointer'
                current = current[idx]
            except ValueError:
                return None, 'nopointer'
        else:
            if not isinstance(current, dict) or part not in current:
                return None, 'nopointer'
            current = current[part]
    return current, None

def apply_where(data: Any, where: Dict[str, Any]) -> Tuple[Any, Optional[str]]:
    if not isinstance(data, list):
        return None, 'where-not-list'
    field = where.get('field')
    op = where.get('op')
    value = where.get('value')
    if not field or op not in ('eq', 'gte', 'lte', 'gt', 'lt'):
        return None, 'badwhere'
    result = []
    for item in data:
        if not isinstance(item, dict) or field not in item:
            continue
        item_value = item[field]
        if op == 'eq' and item_value == value:
            result.append(item)
        elif isinstance(item_value, (int, float)) and isinstance(value, (int, float)):
            if op == 'gte' and item_value >= value:
                result.append(item)
            elif op == 'lte' and item_value <= value:
                result.append(item)
            elif op == 'gt' and item_value > value:
                result.append(item)
            elif op == 'lt' and item_value < value:
                result.append(item)
    return result, None

def apply_select(data: Any, select: Dict[str, Any]) -> Tuple[Any, Optional[str]]:
    if not isinstance(data, list):
        return None, 'where-not-list'
    field = select.get('field')
    value = select.get('value')
    pick = select.get('pick')
    if not field or 'value' not in select:
        return None, 'badselect'
    matches = []
    for item in data:
        if isinstance(item, dict) and field in item and item[field] == value:
            matches.append(item)
    if not matches:
        return None, 'select-miss'
    if len(matches) > 1:
        return None, 'select-ambiguous'
    item = matches[0]
    if pick:
        if not isinstance(item, dict) or pick not in item:
            return None, 'pick-missing'
        return item[pick], None
    return item, None

def apply_aggregate(data: Any, aggregate: str) -> Tuple[Any, Optional[str]]:
    if aggregate == 'sum':
        if not isinstance(data, list):
            return None, 'badagg'
        total = 0.0
        for item in data:
            if not isinstance(item, (int, float)):
                return None, 'agg-not-numeric'
            total += item
        return total, None
    elif aggregate == 'mean':
        if not isinstance(data, list) or not data:
            return None, 'noaggdata'
        total = 0.0
        for item in data:
            if not isinstance(item, (int, float)):
                return None, 'agg-not-numeric'
            total += item
        return total / len(data), None
    elif aggregate in ('max', 'min'):
        if not isinstance(data, list) or not data:
            return None, 'noaggdata'
        for item in data:
            if not isinstance(item, (int, float)):
                return None, 'agg-not-numeric'
        return max(data) if aggregate == 'max' else min(data), None
    elif aggregate in ('count', 'len'):
        if not isinstance(data, list):
            return None, 'badagg'
        return len(data), None
    else:
        return None, 'badagg'

def resolve_evidence(evidence_dir: str, evidence: Dict[str, Any], claim_id: str) -> Tuple[Any, Optional[str]]:
    file_path = evidence.get('file')
    if not file_path:
        return None, 'no-evidence'
    try:
        full_path = os.path.normpath(os.path.join(evidence_dir, file_path))
        if not full_path.startswith(os.path.abspath(evidence_dir) + os.sep):
            return None, 'traversal'
    except:
        return None, 'traversal'
    if not os.path.exists(full_path):
        return None, 'missing'
    try:
        with open(full_path, 'rb') as f:
            content = f.read()
            if content.startswith(b'\xef\xbb\xbf'):
                content = content[3:]
            try:
                data = json.loads(content.decode('utf-8'))
            except json.JSONDecodeError:
                return None, 'badjson'
            except UnicodeDecodeError:
                return None, 'badjson'
    except:
        return None, 'missing'
    
    pointer = evidence.get('pointer', '')
    where = evidence.get('where')
    select = evidence.get('select')
    aggregate = evidence.get('aggregate')
    
    if 'where' in evidence and 'where' not in evidence.get('evidence', {}):
        where = evidence['where']
    if 'select' in evidence and 'select' not in evidence.get('evidence', {}):
        select = evidence['select']
    
    current, reason = resolve_pointer(data, pointer)
    if reason:
        return None, reason
    
    if where is not None:
        current, reason = apply_where(current, where)
        if reason:
            return None, reason
    
    if select is not None:
        current, reason = apply_select(current, select)
        if reason:
            return None, reason
    
    if aggregate is not None:
        current, reason = apply_aggregate(current, aggregate)
        if reason:
            return None, reason
    
    return current, None

def evaluate_claim(evidence_dir: str, claim: Dict[str, Any]) -> Tuple[str, str, Any, Any]:
    claim_id = claim['id']
    op = claim['op']
    expect = claim.get('expect')
    tol = claim.get('tol')
    
    if op not in ('eq', 'exists', 'gte', 'lte', 'approx_rel', 'sum_eq', 'count_eq', 'count_where', 'select', 'pct_of', 'delta_pct'):
        return 'FAIL', 'unknown-op', None, expect
    
    if op in ('eq', 'exists', 'gte', 'lte', 'approx_rel', 'sum_eq', 'count_eq', 'count_where', 'select'):
        if 'evidence' not in claim:
            return 'FAIL', 'no-evidence', None, expect
        evidence = claim.get('evidence', {})
        if 'where' in claim and 'where' not in evidence:
            evidence['where'] = claim['where']
        if 'select' in claim and 'select' not in evidence:
            evidence['select'] = claim['select']
        if 'aggregate' in claim and 'aggregate' not in evidence:
            evidence['aggregate'] = claim['aggregate']
        
        value, reason = resolve_evidence(evidence_dir, evidence, claim_id)
        if reason:
            if op == 'exists':
                return 'FAIL', reason, None, expect
            return 'SKIP', reason, None, expect
        
        if op == 'exists':
            return 'PASS', 'resolved', value, expect
        
        if op == 'eq':
            if strict_eq(value, expect):
                return 'PASS', 'eq-match', value, expect
            else:
                return 'FAIL', 'eq-mismatch', value, expect
        
        if op in ('gte', 'lte'):
            if not isinstance(value, (int, float)) or not isinstance(expect, (int, float)):
                return 'FAIL', 'compare-not-numeric', value, expect
            if (op == 'gte' and value >= expect) or (op == 'lte' and value <= expect):
                return 'PASS', f'{op}-ok', value, expect
            else:
                return 'FAIL', f'{op}-violated', value, expect
        
        if op == 'approx_rel':
            if not isinstance(value, (int, float)) or not isinstance(expect, (int, float)) or tol is None:
                return 'FAIL', 'not-numeric-or-no-tol', value, expect
            if within_tol(value, expect, tol):
                return 'PASS', 'within-tol', value, expect
            else:
                return 'FAIL', 'beyond-tol', value, expect
        
        if op in ('sum_eq', 'count_eq'):
            if not isinstance(value, (int, float)) or not isinstance(expect, (int, float)):
                return 'FAIL', 'agg-not-numeric', value, expect
            if strict_eq(value, expect):
                return 'PASS', f'{op}-ok', value, expect
            else:
                return 'FAIL', f'{op}-mismatch', value, expect
        
        if op == 'count_where':
            if not isinstance(value, (int, float)) or not isinstance(expect, (int, float)):
                return 'FAIL', 'agg-not-numeric', value, expect
            if strict_eq(value, expect):
                return 'PASS', 'count_where-ok', value, expect
            else:
                return 'FAIL', 'count_where-mismatch', value, expect
        
        if op == 'select':
            if isinstance(expect, str):
                if strict_eq(value, expect):
                    return 'PASS', 'eq-match', value, expect
                else:
                    return 'FAIL', 'eq-mismatch', value, expect
            elif isinstance(expect, (int, float)):
                if not isinstance(value, (int, float)):
                    return 'FAIL', 'compare-not-numeric', value, expect
                default_tol = 0.001
                if within_tol(value, expect, default_tol):
                    return 'PASS', 'within-tol', value, expect
                else:
                    return 'FAIL', 'beyond-tol', value, expect
            else:
                return 'FAIL', 'eq-mismatch', value, expect
    
    elif op == 'pct_of':
        if 'evidence' not in claim or 'of' not in claim:
            return 'FAIL', 'no-evidence', None, expect
        numerator, reason = resolve_evidence(evidence_dir, claim['evidence'], claim_id)
        if reason:
            return 'SKIP', reason, None, expect
        denominator, reason = resolve_evidence(evidence_dir, claim['of'], claim_id)
        if reason:
            return 'SKIP', f'denominator-{reason}', None, expect
        
        if isinstance(numerator, list):
            numerator = len(numerator)
        if not isinstance(numerator, (int, float)):
            return 'FAIL', 'not-numeric', numerator, expect
        
        denominator_agg = claim['of'].get('aggregate', 'sum')
        if denominator_agg != 'sum' and denominator_agg in ('count', 'len'):
            denominator = len(denominator) if isinstance(denominator, list) else 1
        elif isinstance(denominator, list):
            denominator_sum = 0.0
            for item in denominator:
                if not isinstance(item, (int, float)):
                    return 'FAIL', 'denominator-not-numeric', None, expect
                denominator_sum += item
            denominator = denominator_sum
        elif not isinstance(denominator, (int, float)):
            return 'FAIL', 'denominator-not-numeric', None, expect
        
        if denominator == 0:
            return 'SKIP', 'denominator-zero', None, expect
        
        pct = numerator / denominator * 100
        default_tol = 0.002
        if within_tol(pct, expect, tol if tol is not None else default_tol):
            return 'PASS', 'within-tol', pct, expect
        else:
            return 'FAIL', 'beyond-tol', pct, expect
    
    elif op == 'delta_pct':
        if 'evidence' not in claim or 'before' not in claim or 'after' not in claim:
            return 'FAIL', 'no-evidence', None, expect
        before, reason = resolve_evidence(evidence_dir, claim['before'], claim_id)
        if reason:
            return 'SKIP', f'before-{reason}', None, expect
        after, reason = resolve_evidence(evidence_dir, claim['after'], claim_id)
        if reason:
            return 'SKIP', f'after-{reason}', None, expect
        
        if not isinstance(before, (int, float)) or not isinstance(after, (int, float)):
            return 'FAIL', 'delta-not-numeric', None, expect
        if before == 0:
            return 'SKIP', 'before-zero', None, expect
        
        delta = (after - before) / before * 100
        default_tol = 0.002
        if within_tol(delta, expect, tol if tol is not None else default_tol):
            return 'PASS', 'within-tol', delta, expect
        else:
            return 'FAIL', 'beyond-tol', delta, expect
    
    return 'FAIL', 'unknown-op', None, expect

def compute_file_sha256(file_path: str) -> str:
    with open(file_path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()

def main():
    if len(sys.argv) < 3 or sys.argv[1] != 'check':
        print("Usage: python impl.py check <claims.json> --seal <out.json>")
        sys.exit(1)
    
    claims_file = sys.argv[2]
    seal_file = None
    if '--seal' in sys.argv:
        seal_idx = sys.argv.index('--seal')
        if seal_idx + 1 < len(sys.argv):
            seal_file = sys.argv[seal_idx + 1]
    
    try:
        with open(claims_file, 'r', encoding='utf-8') as f:
            claims_data = json.load(f)
    except:
        print("Failed to read claims file")
        sys.exit(1)
    
    evidence_dir = os.path.dirname(claims_file)
    subject = claims_data.get('subject', '')
    claims = claims_data.get('claims', [])
    
    verdicts = []
    overall_verdict = 'PASS'
    exit_code = 0
    referenced_files = set()
    
    for claim in claims:
        verdict, reason, recomputed, expect = evaluate_claim(evidence_dir, claim)
        verdicts.append({
            'id': claim['id'],
            'verdict': verdict,
            'reason': reason,
            'recomputed': recomputed,
            'expect': expect
        })
        
        if verdict == 'FAIL' and exit_code != 1:
            exit_code = 1
            overall_verdict = 'FAIL'
        elif verdict == 'SKIP' and exit_code == 0:
            exit_code = 3
            if overall_verdict != 'FAIL':
                overall_verdict = 'SKIP'
        
        if 'evidence' in claim:
            file_path = os.path.join(evidence_dir, claim['evidence'].get('file', ''))
            if os.path.exists(file_path):
                referenced_files.add(file_path)
        if 'of' in claim:
            file_path = os.path.join(evidence_dir, claim['of'].get('file', ''))
            if os.path.exists(file_path):
                referenced_files.add(file_path)
        if 'before' in claim:
            file_path = os.path.join(evidence_dir, claim['before'].get('file', ''))
            if os.path.exists(file_path):
                referenced_files.add(file_path)
        if 'after' in claim:
            file_path = os.path.join(evidence_dir, claim['after'].get('file', ''))
            if os.path.exists(file_path):
                referenced_files.add(file_path)
    
    file_hashes = {}
    for file_path in referenced_files:
        file_hashes[os.path.relpath(file_path, evidence_dir)] = compute_file_sha256(file_path)
    
    seal_data = {
        'tool': 'claimgate',
        'verdict': overall_verdict,
        'verdicts': verdicts,
        'sha256': file_hashes
    }
    
    if seal_file:
        try:
            with open(seal_file, 'w', encoding='utf-8') as f:
                json.dump(seal_data, f, ensure_ascii=False, indent=2)
        except:
            print("Failed to write seal file")
            sys.exit(1)
    
    sys.exit(exit_code)

if __name__ == '__main__':
    main()