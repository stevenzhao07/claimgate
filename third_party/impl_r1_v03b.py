#!/usr/bin/env python3
import json
import os
import sys
import hashlib
from typing import Dict, List, Any, Optional, Union, Tuple
from pathlib import Path
import math
import re

def normalize_path(base_dir: str, path: str) -> Tuple[Optional[str], Optional[str]]:
    try:
        path = path.replace('\\', '/')
        if '\x00' in path:
            return None, 'missing'
        
        if any(part == '' or part == '.' or part == '..' for part in path.split('/')):
            abs_path = os.path.normpath(os.path.join(base_dir, path))
            if not abs_path.startswith(os.path.normpath(base_dir) + os.sep) and abs_path != os.path.normpath(base_dir):
                return None, 'traversal'
        
        abs_path = os.path.normpath(os.path.join(base_dir, path))
        if not abs_path.startswith(os.path.normpath(base_dir) + os.sep) and abs_path != os.path.normpath(base_dir):
            return None, 'traversal'
        
        return abs_path, None
    except:
        return None, 'traversal'

def read_json_file(path: str) -> Tuple[Optional[Any], Optional[str]]:
    try:
        with open(path, 'rb') as f:
            content = f.read()
            if content.startswith(b'\xEF\xBB\xBF'):
                content = content[3:]
            try:
                data = json.loads(content.decode('utf-8'))
                return data, None
            except json.JSONDecodeError:
                return None, 'badjson'
            except UnicodeDecodeError:
                return None, 'badjson'
    except FileNotFoundError:
        return None, 'missing'
    except:
        return None, 'badjson'

def resolve_pointer(data: Any, pointer: str) -> Tuple[Optional[Any], Optional[str]]:
    if not pointer:
        return data, None
    
    parts = pointer.split('.')
    current = data
    
    for part in parts:
        if part.endswith('[*]'):
            key = part[:-3]
            if isinstance(current, dict):
                if key not in current:
                    return None, 'nopointer'
                if not isinstance(current[key], list):
                    return None, 'nopointer'
                current = current[key]
            else:
                return None, 'nopointer'
        elif '[*]' in part:
            key, subpart = part.split('[*]', 1)
            if not key:
                if not isinstance(current, list):
                    return None, 'nopointer'
                result = []
                for item in current:
                    if isinstance(item, dict):
                        if subpart[1:] in item:
                            result.append(item[subpart[1:]])
                if not result:
                    return None, 'nopointer'
                current = result
            else:
                if isinstance(current, dict):
                    if key not in current:
                        return None, 'nopointer'
                    if not isinstance(current[key], list):
                        return None, 'nopointer'
                    result = []
                    for item in current[key]:
                        if isinstance(item, dict) and subpart[1:] in item:
                            result.append(item[subpart[1:]])
                    if not result:
                        return None, 'nopointer'
                    current = result
                else:
                    return None, 'nopointer'
        elif '[' in part and ']' in part:
            key, index = part.split('[', 1)
            index = index.split(']', 1)[0]
            if key:
                if isinstance(current, dict):
                    if key not in current:
                        return None, 'nopointer'
                    current = current[key]
                else:
                    return None, 'nopointer'
            
            if not isinstance(current, list):
                return None, 'nopointer'
            
            try:
                idx = int(index)
                if idx < 0 or idx >= len(current):
                    return None, 'nopointer'
                current = current[idx]
            except ValueError:
                return None, 'nopointer'
        else:
            if isinstance(current, dict):
                if part not in current:
                    return None, 'nopointer'
                current = current[part]
            else:
                return None, 'nopointer'
    
    return current, None

def apply_where(data: Any, where: Dict[str, Any]) -> Tuple[Optional[Any], Optional[str]]:
    if not isinstance(data, list):
        return None, 'where-not-list'
    
    field = where.get('field')
    op = where.get('op')
    value = where.get('value')
    
    if field is None or op is None or value is None:
        return None, 'badwhere'
    
    if op not in ['eq', 'gte', 'lte', 'gt', 'lt']:
        return None, 'badwhere'
    
    result = []
    for item in data:
        if not isinstance(item, dict):
            continue
        if field not in item:
            continue
        
        item_value = item[field]
        
        if op == 'eq':
            if item_value == value:
                result.append(item)
        elif op == 'gte':
            if not isinstance(item_value, (int, float)) or not isinstance(value, (int, float)):
                continue
            if item_value >= value:
                result.append(item)
        elif op == 'lte':
            if not isinstance(item_value, (int, float)) or not isinstance(value, (int, float)):
                continue
            if item_value <= value:
                result.append(item)
        elif op == 'gt':
            if not isinstance(item_value, (int, float)) or not isinstance(value, (int, float)):
                continue
            if item_value > value:
                result.append(item)
        elif op == 'lt':
            if not isinstance(item_value, (int, float)) or not isinstance(value, (int, float)):
                continue
            if item_value < value:
                result.append(item)
    
    if not result:
        return None, 'nofield'
    
    return result, None

def apply_select(data: Any, select: Dict[str, Any]) -> Tuple[Optional[Any], Optional[str]]:
    if not isinstance(data, list):
        return None, 'select-miss'
    
    field = select.get('field')
    select_value = select.get('value')
    pick = select.get('pick')
    
    if field is None or select_value is None:
        return None, 'badselect'
    
    matches = []
    for item in data:
        if not isinstance(item, dict):
            continue
        if field not in item:
            continue
        if item[field] == select_value:
            matches.append(item)
    
    if len(matches) == 0:
        return None, 'select-miss'
    if len(matches) > 1:
        return None, 'select-ambiguous'
    
    selected = matches[0]
    
    if pick is not None:
        if not isinstance(selected, dict):
            return None, 'pick-missing'
        if pick not in selected:
            return None, 'pick-missing'
        return selected[pick], None
    
    return selected, None

def apply_aggregate(data: Any, aggregate: str) -> Tuple[Optional[Any], Optional[str]]:
    if aggregate not in ['sum', 'mean', 'max', 'min', 'count', 'len']:
        return None, 'badagg'
    
    if not isinstance(data, list):
        return None, 'noaggdata'
    
    if aggregate == 'sum':
        if not data:
            return None, 'noaggdata'
        total = 0.0
        for item in data:
            if not isinstance(item, (int, float)):
                return None, 'agg-not-numeric'
            total += item
        return total, None
    elif aggregate == 'mean':
        if not data:
            return None, 'noaggdata'
        total = 0.0
        count = 0
        for item in data:
            if not isinstance(item, (int, float)):
                return None, 'agg-not-numeric'
            total += item
            count += 1
        return total / count, None
    elif aggregate == 'max':
        if not data:
            return None, 'noaggdata'
        max_val = None
        for item in data:
            if not isinstance(item, (int, float)):
                return None, 'agg-not-numeric'
            if max_val is None or item > max_val:
                max_val = item
        return max_val, None
    elif aggregate == 'min':
        if not data:
            return None, 'noaggdata'
        min_val = None
        for item in data:
            if not isinstance(item, (int, float)):
                return None, 'agg-not-numeric'
            if min_val is None or item < min_val:
                min_val = item
        return min_val, None
    elif aggregate == 'count':
        return len(data), None
    elif aggregate == 'len':
        return len(data), None
    
    return None, 'badagg'

def get_evidence_value(base_dir: str, evidence: Dict[str, Any], claim_id: str) -> Tuple[Optional[Any], Optional[str], Optional[str]]:
    file_path = evidence.get('file')
    if file_path is None:
        return None, None, 'no-evidence'
    
    norm_path, reason = normalize_path(base_dir, file_path)
    if reason:
        return None, None, reason
    
    data, reason = read_json_file(norm_path)
    if reason:
        return None, norm_path, reason
    
    pointer = evidence.get('pointer', '')
    if pointer is None:
        pointer = ''
    
    value, reason = resolve_pointer(data, pointer)
    if reason:
        return None, norm_path, reason
    
    where = evidence.get('where')
    if where is None and 'where' in evidence.get('evidence', {}):
        where = evidence['evidence']['where']
    
    if where is not None:
        value, reason = apply_where(value, where)
        if reason:
            return None, norm_path, reason
    
    select = evidence.get('select')
    if select is None and 'select' in evidence.get('evidence', {}):
        select = evidence['evidence']['select']
    
    if select is not None:
        value, reason = apply_select(value, select)
        if reason:
            return None, norm_path, reason
    
    aggregate = evidence.get('aggregate')
    if aggregate is None and 'aggregate' in evidence.get('evidence', {}):
        aggregate = evidence['evidence']['aggregate']
    
    if aggregate is not None:
        value, reason = apply_aggregate(value, aggregate)
        if reason:
            return None, norm_path, reason
    
    return value, norm_path, None

def strict_equal(a: Any, b: Any) -> bool:
    if type(a) != type(b):
        return False
    
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=1e-9)
    
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) != len(b):
            return False
        for x, y in zip(a, b):
            if not strict_equal(x, y):
                return False
        return True
    
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a.keys()) != set(b.keys()):
            return False
        for k in a:
            if not strict_equal(a[k], b[k]):
                return False
        return True
    
    return a == b

def within_tolerance(a: float, b: float, tol: float) -> bool:
    if b == 0:
        return abs(a) <= tol
    return abs(a - b) <= abs(b) * tol

def evaluate_claim(base_dir: str, claim: Dict[str, Any]) -> Dict[str, Any]:
    claim_id = claim.get('id')
    op = claim.get('op')
    expect = claim.get('expect')
    tol = claim.get('tol')
    
    if op not in ['eq', 'exists', 'gte', 'lte', 'approx_rel', 'sum_eq', 'count_eq', 'count_where', 'select', 'pct_of', 'delta_pct']:
        return {
            'id': claim_id,
            'verdict': 'FAIL',
            'reason': 'unknown-op',
            'recomputed': None,
            'expect': expect
        }
    
    if op == 'exists':
        evidence = claim.get('evidence')
        if evidence is None:
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'no-evidence',
                'recomputed': None,
                'expect': expect
            }
        
        value, path, reason = get_evidence_value(base_dir, evidence, claim_id)
        if reason:
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': reason,
                'recomputed': None,
                'expect': expect
            }
        
        return {
            'id': claim_id,
            'verdict': 'PASS',
            'reason': 'resolved',
            'recomputed': value,
            'expect': expect
        }
    
    if op == 'eq':
        evidence = claim.get('evidence')
        if evidence is None:
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'no-evidence',
                'recomputed': None,
                'expect': expect
            }
        
        value, path, reason = get_evidence_value(base_dir, evidence, claim_id)
        if reason:
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': reason,
                'recomputed': None,
                'expect': expect
            }
        
        if strict_equal(value, expect):
            return {
                'id': claim_id,
                'verdict': 'PASS',
                'reason': 'eq-match',
                'recomputed': value,
                'expect': expect
            }
        else:
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'eq-mismatch',
                'recomputed': value,
                'expect': expect
            }
    
    if op in ['gte', 'lte']:
        evidence = claim.get('evidence')
        if evidence is None:
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'no-evidence',
                'recomputed': None,
                'expect': expect
            }
        
        value, path, reason = get_evidence_value(base_dir, evidence, claim_id)
        if reason:
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': reason,
                'recomputed': None,
                'expect': expect
            }
        
        if not isinstance(value, (int, float)) or not isinstance(expect, (int, float)):
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'compare-not-numeric',
                'recomputed': value,
                'expect': expect
            }
        
        if op == 'gte':
            if value >= expect:
                return {
                    'id': claim_id,
                    'verdict': 'PASS',
                    'reason': 'gte-ok',
                    'recomputed': value,
                    'expect': expect
                }
            else:
                return {
                    'id': claim_id,
                    'verdict': 'FAIL',
                    'reason': 'gte-violated',
                    'recomputed': value,
                    'expect': expect
                }
        else:  # lte
            if value <= expect:
                return {
                    'id': claim_id,
                    'verdict': 'PASS',
                    'reason': 'lte-ok',
                    'recomputed': value,
                    'expect': expect
                }
            else:
                return {
                    'id': claim_id,
                    'verdict': 'FAIL',
                    'reason': 'lte-violated',
                    'recomputed': value,
                    'expect': expect
                }
    
    if op == 'approx_rel':
        evidence = claim.get('evidence')
        if evidence is None:
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'no-evidence',
                'recomputed': None,
                'expect': expect
            }
        
        if tol is None:
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'not-numeric-or-no-tol',
                'recomputed': None,
                'expect': expect
            }
        
        value, path, reason = get_evidence_value(base_dir, evidence, claim_id)
        if reason:
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': reason,
                'recomputed': None,
                'expect': expect
            }
        
        if not isinstance(value, (int, float)) or not isinstance(expect, (int, float)):
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'not-numeric',
                'recomputed': value,
                'expect': expect
            }
        
        if within_tolerance(value, expect, tol):
            return {
                'id': claim_id,
                'verdict': 'PASS',
                'reason': 'within-tol',
                'recomputed': value,
                'expect': expect
            }
        else:
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'beyond-tol',
                'recomputed': value,
                'expect': expect
            }
    
    if op in ['sum_eq', 'count_eq']:
        evidence = claim.get('evidence')
        if evidence is None:
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'no-evidence',
                'recomputed': None,
                'expect': expect
            }
        
        aggregate = evidence.get('aggregate')
        if aggregate is None:
            aggregate = evidence.get('evidence', {}).get('aggregate')
        
        if aggregate is None:
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': 'noaggdata',
                'recomputed': None,
                'expect': expect
            }
        
        if op == 'sum_eq' and aggregate != 'sum':
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': 'badagg',
                'recomputed': None,
                'expect': expect
            }
        
        if op == 'count_eq' and aggregate not in ['count', 'len']:
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': 'badagg',
                'recomputed': None,
                'expect': expect
            }
        
        value, path, reason = get_evidence_value(base_dir, evidence, claim_id)
        if reason:
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': reason,
                'recomputed': None,
                'expect': expect
            }
        
        if not isinstance(value, (int, float)):
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'agg-not-numeric',
                'recomputed': value,
                'expect': expect
            }
        
        if strict_equal(value, expect):
            if op == 'sum_eq':
                return {
                    'id': claim_id,
                    'verdict': 'PASS',
                    'reason': 'sum_eq-ok',
                    'recomputed': value,
                    'expect': expect
                }
            else:
                return {
                    'id': claim_id,
                    'verdict': 'PASS',
                    'reason': 'count_eq-ok',
                    'recomputed': value,
                    'expect': expect
                }
        else:
            if op == 'sum_eq':
                return {
                    'id': claim_id,
                    'verdict': 'FAIL',
                    'reason': 'sum_eq-mismatch',
                    'recomputed': value,
                    'expect': expect
                }
            else:
                return {
                    'id': claim_id,
                    'verdict': 'FAIL',
                    'reason': 'count_eq-mismatch',
                    'recomputed': value,
                    'expect': expect
                }
    
    if op == 'count_where':
        evidence = claim.get('evidence')
        if evidence is None:
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'no-evidence',
                'recomputed': None,
                'expect': expect
            }
        
        aggregate = evidence.get('aggregate')
        if aggregate is not None and aggregate != 'count':
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': 'badagg',
                'recomputed': None,
                'expect': expect
            }
        
        value, path, reason = get_evidence_value(base_dir, evidence, claim_id)
        if reason:
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': reason,
                'recomputed': None,
                'expect': expect
            }
        
        if not isinstance(value, list):
            value = [value]
        
        count = len(value)
        
        if strict_equal(count, expect):
            return {
                'id': claim_id,
                'verdict': 'PASS',
                'reason': 'count_where-ok',
                'recomputed': count,
                'expect': expect
            }
        else:
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'count_where-mismatch',
                'recomputed': count,
                'expect': expect
            }
    
    if op == 'select':
        evidence = claim.get('evidence')
        if evidence is None:
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'no-evidence',
                'recomputed': None,
                'expect': expect
            }
        
        select = evidence.get('select')
        if select is None:
            select = evidence.get('evidence', {}).get('select')
        
        if select is None:
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'no-evidence',
                'recomputed': None,
                'expect': expect
            }
        
        value, path, reason = get_evidence_value(base_dir, evidence, claim_id)
        if reason:
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': reason,
                'recomputed': None,
                'expect': expect
            }
        
        if isinstance(expect, str):
            if strict_equal(value, expect):
                return {
                    'id': claim_id,
                    'verdict': 'PASS',
                    'reason': 'eq-match',
                    'recomputed': value,
                    'expect': expect
                }
            else:
                return {
                    'id': claim_id,
                    'verdict': 'FAIL',
                    'reason': 'eq-mismatch',
                    'recomputed': value,
                    'expect': expect
                }
        elif isinstance(expect, (int, float)):
            if not isinstance(value, (int, float)):
                return {
                    'id': claim_id,
                    'verdict': 'FAIL',
                    'reason': 'not-numeric',
                    'recomputed': value,
                    'expect': expect
                }
            
            default_tol = 0.001
            if within_tolerance(value, expect, default_tol):
                return {
                    'id': claim_id,
                    'verdict': 'PASS',
                    'reason': 'within-tol',
                    'recomputed': value,
                    'expect': expect
                }
            else:
                return {
                    'id': claim_id,
                    'verdict': 'FAIL',
                    'reason': 'beyond-tol',
                    'recomputed': value,
                    'expect': expect
                }
        else:
            if strict_equal(value, expect):
                return {
                    'id': claim_id,
                    'verdict': 'PASS',
                    'reason': 'eq-match',
                    'recomputed': value,
                    'expect': expect
                }
            else:
                return {
                    'id': claim_id,
                    'verdict': 'FAIL',
                    'reason': 'eq-mismatch',
                    'recomputed': value,
                    'expect': expect
                }
    
    if op == 'pct_of':
        evidence = claim.get('evidence')
        of_evidence = claim.get('of')
        
        if evidence is None or of_evidence is None:
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'no-evidence',
                'recomputed': None,
                'expect': expect
            }
        
        numerator, num_path, num_reason = get_evidence_value(base_dir, evidence, claim_id)
        if num_reason:
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': num_reason,
                'recomputed': None,
                'expect': expect
            }
        
        denominator, denom_path, denom_reason = get_evidence_value(base_dir, of_evidence, claim_id)
        if denom_reason:
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': f'denominator-{denom_reason}',
                'recomputed': None,
                'expect': expect
            }
        
        if isinstance(numerator, list):
            numerator = len(numerator)
        
        if not isinstance(numerator, (int, float)) or not isinstance(denominator, (int, float)):
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'not-numeric',
                'recomputed': None,
                'expect': expect
            }
        
        if denominator == 0:
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': 'denominator-zero',
                'recomputed': None,
                'expect': expect
            }
        
        pct = (numerator / denominator) * 100
        
        default_tol = 0.002
        if within_tolerance(pct, expect, tol if tol is not None else default_tol):
            return {
                'id': claim_id,
                'verdict': 'PASS',
                'reason': 'within-tol',
                'recomputed': pct,
                'expect': expect
            }
        else:
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'beyond-tol',
                'recomputed': pct,
                'expect': expect
            }
    
    if op == 'delta_pct':
        before_evidence = claim.get('before')
        after_evidence = claim.get('after')
        
        if before_evidence is None or after_evidence is None:
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'no-evidence',
                'recomputed': None,
                'expect': expect
            }
        
        before, before_path, before_reason = get_evidence_value(base_dir, before_evidence, claim_id)
        if before_reason:
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': f'before-{before_reason}',
                'recomputed': None,
                'expect': expect
            }
        
        after, after_path, after_reason = get_evidence_value(base_dir, after_evidence, claim_id)
        if after_reason:
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': f'after-{after_reason}',
                'recomputed': None,
                'expect': expect
            }
        
        if isinstance(before, list):
            before = len(before)
        if isinstance(after, list):
            after = len(after)
        
        if not isinstance(before, (int, float)) or not isinstance(after, (int, float)):
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': 'delta-not-numeric',
                'recomputed': None,
                'expect': expect
            }
        
        if before == 0:
            return {
                'id': claim_id,
                'verdict': 'SKIP',
                'reason': 'before-zero',
                'recomputed': None,
                'expect': expect
            }
        
        delta = ((after - before) / before) * 100
        
        default_tol = 0.002
        if within_tolerance(delta, expect, tol if tol is not None else default_tol):
            return {
                'id': claim_id,
                'verdict': 'PASS',
                'reason': 'within-tol',
                'recomputed': delta,
                'expect': expect
            }
        else:
            return {
                'id': claim_id,
                'verdict': 'FAIL',
                'reason': 'beyond-tol',
                'recomputed': delta,
                'expect': expect
            }
    
    return {
        'id': claim_id,
        'verdict': 'FAIL',
        'reason': 'unknown-op',
        'recomputed': None,
        'expect': expect
    }

def compute_file_sha256(path: str) -> str:
    if not os.path.exists(path):
        return ''
    
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()

def main():
    if len(sys.argv) < 3 or sys.argv[1] != 'check':
        print("Usage: python impl.py check <claims.json> [--seal <out.json>]")
        sys.exit(2)
    
    claims_file = sys.argv[2]
    seal_file = None
    
    if '--seal' in sys.argv:
        seal_index = sys.argv.index('--seal')
        if seal_index + 1 < len(sys.argv):
            seal_file = sys.argv[seal_index + 1]
    
    base_dir = os.path.dirname(os.path.abspath(claims_file))
    
    try:
        with open(claims_file, 'r', encoding='utf-8') as f:
            claims_data = json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError):
        print("Invalid claims JSON file", file=sys.stderr)
        sys.exit(1)
    except FileNotFoundError:
        print("Claims file not found", file=sys.stderr)
        sys.exit(1)
    
    subject = claims_data.get('subject', '')
    claims = claims_data.get('claims', [])
    
    verdicts = []
    file_hashes = {}
    
    for claim in claims:
        result = evaluate_claim(base_dir, claim)
        verdicts.append(result)
        
        # Collect file hashes for all referenced evidence files
        evidence = claim.get('evidence')
        if evidence and 'file' in evidence:
            path, _ = normalize_path(base_dir, evidence['file'])
            if path and path not in file_hashes:
                file_hashes[path] = compute_file_sha256(path)
        
        of_evidence = claim.get('of')
        if of_evidence and 'file' in of_evidence:
            path, _ = normalize_path(base_dir, of_evidence['file'])
            if path and path not in file_hashes:
                file_hashes[path] = compute_file_sha256(path)
        
        before_evidence = claim.get('before')
        if before_evidence and 'file' in before_evidence:
            path, _ = normalize_path(base_dir, before_evidence['file'])
            if path and path not in file_hashes:
                file_hashes[path] = compute_file_sha256(path)
        
        after_evidence = claim.get('after')
        if after_evidence and 'file' in after_evidence:
            path, _ = normalize_path(base_dir, after_evidence['file'])
            if path and path not in file_hashes:
                file_hashes[path] = compute_file_sha256(path)
    
    # Determine overall verdict
    has_fail = any(v['verdict'] == 'FAIL' for v in verdicts)
    has_skip = any(v['verdict'] == 'SKIP' for v in verdicts)
    
    if has_fail:
        overall_verdict = 'FAIL'
        exit_code = 1
    elif has_skip:
        overall_verdict = 'SKIP'
        exit_code = 3
    else:
        overall_verdict = 'PASS'
        exit_code = 0
    
    # Prepare seal data
    seal_data = {
        'tool': 'claimgate',
        'verdict': overall_verdict,
        'verdicts': verdicts,
        'file_hashes': file_hashes
    }
    
    if seal_file:
        try:
            with open(seal_file, 'w', encoding='utf-8') as f:
                json.dump(seal_data, f, indent=2, ensure_ascii=False)
        except:
            print("Failed to write seal file", file=sys.stderr)
            sys.exit(1)
    
    sys.exit(exit_code)

if __name__ == '__main__':
    main()