#!/usr/bin/env python3
import json
import os
import sys
import hashlib
from pathlib import Path
from typing import Any, Dict, List, Tuple, Union, Optional

def strict_eq(a: Any, b: Any) -> bool:
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    if (isinstance(a, (int, float)) and not isinstance(a, bool) and 
        isinstance(b, (int, float)) and not isinstance(b, bool)):
        return a == b
    if type(a) != type(b):
        return False
    return a == b

def resolve_pointer(data: Any, pointer: str) -> Tuple[str, Any]:
    if not pointer:
        return ("ok", data)
    
    parts = pointer.split('.')
    current = data
    
    for part in parts:
        if isinstance(current, dict):
            if part in current:
                current = current[part]
            else:
                return ("nopointer", None)
        elif isinstance(current, list):
            if part.endswith('[*]'):
                key = part[:-3]
                if key:
                    result = []
                    for item in current:
                        if isinstance(item, dict) and key in item:
                            result.append(item[key])
                    return ("ok", result)
                else:
                    return ("ok", current.copy())
            elif '[' in part and part.endswith(']'):
                key, idx_part = part.split('[', 1)
                idx = idx_part[:-1]
                if key:
                    if key not in current:
                        return ("nopointer", None)
                    current = current[key]
                if not isinstance(current, list):
                    return ("nopointer", None)
                if idx == '*':
                    return ("ok", current.copy())
                try:
                    idx_num = int(idx)
                    if 0 <= idx_num < len(current):
                        current = current[idx_num]
                    else:
                        return ("nopointer", None)
                except ValueError:
                    return ("nopointer", None)
            else:
                return ("nopointer", None)
        else:
            return ("nopointer", None)
    
    return ("ok", current)

def normalize_path(base_dir: str, path: str) -> Tuple[str, str]:
    path = path.replace('\\', '/')
    abs_base = os.path.abspath(base_dir)
    abs_path = os.path.normpath(os.path.join(abs_base, path))
    if not abs_path.startswith(abs_base):
        return ("traversal", None)
    return ("ok", abs_path)

def read_json_file(path: str) -> Tuple[str, Any]:
    try:
        with open(path, 'rb') as f:
            content = f.read()
            if content.startswith(b'\xef\xbb\xbf'):
                content = content[3:]
            try:
                data = json.loads(content.decode('utf-8'))
                return ("ok", data)
            except json.JSONDecodeError:
                return ("badjson", None)
    except FileNotFoundError:
        return ("missing", None)
    except OSError:
        return ("missing", None)

def apply_where(data: Any, where: Dict[str, Any]) -> Tuple[str, Any]:
    if not isinstance(where, dict):
        return ("badwhere", None)
    if 'op' not in where or 'field' not in where:
        return ("badwhere", None)
    op = where['op']
    if op not in ['eq', 'gte', 'lte', 'gt', 'lt']:
        return ("badwhere", None)
    
    if not isinstance(data, list):
        return ("where-not-list", None)
    
    field = where['field']
    filtered = []
    has_field = False
    
    for item in data:
        if isinstance(item, dict) and field in item:
            has_field = True
            value = item[field]
            if op == 'eq':
                if strict_eq(value, where.get('value')):
                    filtered.append(item)
            elif isinstance(value, (int, float)):
                target = where.get('value')
                if not isinstance(target, (int, float)):
                    continue
                if op == 'gte' and value >= target:
                    filtered.append(item)
                elif op == 'lte' and value <= target:
                    filtered.append(item)
                elif op == 'gt' and value > target:
                    filtered.append(item)
                elif op == 'lt' and value < target:
                    filtered.append(item)
    
    if not has_field:
        return ("nofield", None)
    
    return ("ok", filtered)

def apply_select(data: Any, select: Dict[str, Any]) -> Tuple[str, Any]:
    if not isinstance(select, dict) or 'field' not in select or 'value' not in select:
        return ("badselect", None)
    if not isinstance(data, list):
        return ("badselect", None)
    
    field = select['field']
    target = select['value']
    matched = []
    
    for item in data:
        if isinstance(item, dict) and field in item and strict_eq(item[field], target):
            matched.append(item)
    
    if len(matched) == 0:
        return ("select-miss", None)
    if len(matched) > 1:
        return ("select-ambiguous", None)
    
    item = matched[0]
    if 'pick' in select:
        pick = select['pick']
        if pick not in item:
            return ("pick-missing", None)
        return ("ok", item[pick])
    else:
        return ("ok", item)

def apply_aggregate(data: Any, aggregate: str) -> Tuple[str, Any]:
    if aggregate not in ['sum', 'mean', 'max', 'min', 'count', 'len']:
        return ("badagg", None)
    
    if not isinstance(data, list):
        data = [data]
    
    if aggregate in ['sum', 'mean', 'max', 'min']:
        numeric_data = [x for x in data if isinstance(x, (int, float))]
        if not numeric_data:
            return ("noaggdata", None)
        if aggregate == 'sum':
            return ("ok", sum(numeric_data))
        elif aggregate == 'mean':
            return ("ok", sum(numeric_data) / len(numeric_data))
        elif aggregate == 'max':
            return ("ok", max(numeric_data))
        elif aggregate == 'min':
            return ("ok", min(numeric_data))
    else:  # count or len
        return ("ok", len(data))

def get_value(cdir: str, ev: Dict[str, Any], claim: Dict[str, Any]) -> Tuple[str, Any]:
    if not isinstance(ev, dict) or 'file' not in ev or not ev['file']:
        return ("no-evidence", None)
    
    status, path = normalize_path(cdir, ev['file'])
    if status != "ok":
        return (status, None)
    
    status, data = read_json_file(path)
    if status != "ok":
        return (status, None)
    
    pointer = ev.get('pointer', "")
    status, value = resolve_pointer(data, pointer)
    if status != "ok":
        return (status, None)
    
    if 'where' in ev:
        status, value = apply_where(value, ev['where'])
        if status != "ok":
            return (status, None)
    
    if 'select' in ev:
        status, value = apply_select(value, ev['select'])
        if status != "ok":
            return (status, None)
    
    if 'aggregate' in ev:
        status, value = apply_aggregate(value, ev['aggregate'])
        if status != "ok":
            return (status, None)
    
    return ("ok", value)

def evaluate_claim(cdir: str, claim: Dict[str, Any]) -> Tuple[str, str]:
    op = claim.get('op')
    if op not in ['eq', 'exists', 'gte', 'lte', 'approx_rel', 'sum_eq', 'count_eq', 
                 'count_where', 'select', 'pct_of', 'delta_pct']:
        return ("FAIL", "unknown-op")
    
    if op in ['delta_pct']:
        if 'before' not in claim or 'after' not in claim or not isinstance(claim['before'], dict) or not isinstance(claim['after'], dict):
            return ("FAIL", "no-evidence")
        if 'file' not in claim['before'] or 'file' not in claim['after']:
            return ("FAIL", "no-evidence")
    elif op in ['pct_of']:
        if 'evidence' not in claim or 'of' not in claim or not isinstance(claim['of'], dict):
            return ("FAIL", "no-evidence")
        if 'file' not in claim['evidence'] or 'file' not in claim['of']:
            return ("FAIL", "no-evidence")
    else:
        if 'evidence' not in claim or not isinstance(claim['evidence'], dict):
            return ("FAIL", "no-evidence")
        if 'file' not in claim['evidence']:
            return ("FAIL", "no-evidence")
    
    if op == 'delta_pct':
        s1, before = get_value(cdir, claim['before'], claim)
        if s1 != "ok":
            return ("SKIP", f"before-{s1}")
        s2, after = get_value(cdir, claim['after'], claim)
        if s2 != "ok":
            return ("SKIP", f"after-{s2}")
        if not isinstance(before, (int, float)) or not isinstance(after, (int, float)):
            return ("SKIP", "delta-not-numeric")
        if before == 0:
            return ("SKIP", "before-zero")
        tol = claim.get('tol', 0.002)
        delta = (after - before) / before * 100
        expect = claim['expect']
        if abs(delta - expect) <= abs(expect) * tol:
            return ("PASS", "within-tol")
        else:
            return ("FAIL", "beyond-tol")
    
    elif op == 'pct_of':
        s1, part = get_value(cdir, claim['evidence'], claim)
        if s1 != "ok":
            return ("SKIP", s1)
        if isinstance(part, list):
            part = len(part)
        if not isinstance(part, (int, float)):
            return ("FAIL", "compare-not-numeric")
        
        of_claim = claim['of'].copy()
        if 'aggregate' not in of_claim:
            of_claim['aggregate'] = 'sum'
        s2, total = get_value(cdir, of_claim, claim)
        if s2 != "ok":
            return ("SKIP", f"denominator-{s2}")
        if not isinstance(total, (int, float)) or total == 0:
            return ("SKIP", "denominator-zero")
        
        p = part / total * 100
        tol = claim.get('tol', 0.002)
        expect = claim['expect']
        if abs(p - expect) <= abs(expect) * tol:
            return ("PASS", "within-tol")
        else:
            return ("FAIL", "beyond-tol")
    
    else:
        if op == 'count_where':
            ev = claim['evidence'].copy()
            ev['aggregate'] = 'count'
            status, value = get_value(cdir, ev, claim)
        else:
            status, value = get_value(cdir, claim['evidence'], claim)
        
        if status != "ok":
            return ("SKIP", status)
        
        if op == 'eq':
            if strict_eq(value, claim['expect']):
                return ("PASS", "eq-match")
            else:
                return ("FAIL", "eq-mismatch")
        elif op == 'exists':
            return ("PASS", "resolved")
        elif op in ['gte', 'lte']:
            if not isinstance(value, (int, float)):
                return ("FAIL", "not-numeric")
            expect = claim['expect']
            if (op == 'gte' and value >= expect) or (op == 'lte' and value <= expect):
                return ("PASS", f"{op}-ok")
            else:
                return ("FAIL", f"{op}-violated")
        elif op == 'approx_rel':
            if not isinstance(value, (int, float)) or 'tol' not in claim:
                return ("FAIL", "not-numeric-or-no-tol")
            tol = claim['tol']
            expect = claim['expect']
            if abs(value - expect) <= abs(expect) * tol:
                return ("PASS", "within-tol")
            else:
                return ("FAIL", "beyond-tol")
        elif op in ['sum_eq', 'count_eq']:
            if not isinstance(value, (int, float)):
                return ("FAIL", "agg-not-numeric")
            if value == claim['expect']:
                return ("PASS", f"{op}-ok")
            else:
                return ("FAIL", f"{op}-mismatch")
        elif op == 'count_where':
            if not isinstance(value, (int, float)):
                return ("FAIL", "agg-not-numeric")
            if value == claim['expect']:
                return ("PASS", "count_where-ok")
            else:
                return ("FAIL", "count_where-mismatch")
        elif op == 'select':
            expect = claim['expect']
            if isinstance(expect, str):
                if strict_eq(value, expect):
                    return ("PASS", "eq-match")
                else:
                    return ("FAIL", "eq-mismatch")
            elif isinstance(expect, (int, float)):
                if not isinstance(value, (int, float)):
                    return ("FAIL", "compare-not-numeric")
                tol = claim.get('tol', 0.001)
                if abs(value - expect) <= abs(expect) * tol:
                    return ("PASS", "within-tol")
                else:
                    return ("FAIL", "beyond-tol")
            else:
                if not isinstance(value, (int, float)):
                    return ("FAIL", "compare-not-numeric")
                tol = 0.001
                if abs(value - expect) <= abs(expect) * tol:
                    return ("PASS", "within-tol")
                else:
                    return ("FAIL", "beyond-tol")

def compute_file_sha256(path: str) -> str:
    try:
        with open(path, 'rb') as f:
            return hashlib.sha256(f.read()).hexdigest()
    except:
        return ""

def main():
    if len(sys.argv) < 3 or sys.argv[1] != 'check':
        print("Usage: python impl.py check <claims.json> --seal <out.json>")
        sys.exit(1)
    
    claims_file = sys.argv[2]
    seal_file = None
    if len(sys.argv) > 4 and sys.argv[3] == '--seal':
        seal_file = sys.argv[4]
    
    try:
        with open(claims_file, 'r', encoding='utf-8') as f:
            claims_data = json.load(f)
    except:
        print("Failed to read claims file", file=sys.stderr)
        sys.exit(1)
    
    cdir = os.path.dirname(os.path.abspath(claims_file))
    subject = claims_data.get('subject', '')
    claims = claims_data.get('claims', [])
    
    verdicts = []
    has_fail = False
    has_skip = False
    
    referenced_files = set()
    
    for claim in claims:
        verdict, reason = evaluate_claim(cdir, claim)
        if verdict == "FAIL":
            has_fail = True
        elif verdict == "SKIP":
            has_skip = True
        
        recomputed = None
        if 'evidence' in claim and isinstance(claim['evidence'], dict) and 'file' in claim['evidence']:
            path = os.path.join(cdir, claim['evidence']['file'])
            referenced_files.add(path)
        
        verdicts.append({
            'id': claim.get('id'),
            'verdict': verdict,
            'reason': reason,
            'recomputed': recomputed,
            'expect': claim.get('expect')
        })
    
    seal_data = {
        'tool': 'claimgate',
        'verdict': 'PASS' if not has_fail and not has_skip else 'FAIL' if has_fail else 'SKIP',
        'verdicts': verdicts,
        'sha256': {}
    }
    
    for path in referenced_files:
        if os.path.exists(path):
            seal_data['sha256'][os.path.relpath(path, cdir)] = compute_file_sha256(path)
    
    if seal_file:
        try:
            with open(seal_file, 'w', encoding='utf-8') as f:
                json.dump(seal_data, f, indent=2)
        except:
            print("Failed to write seal file", file=sys.stderr)
    
    if has_fail:
        sys.exit(1)
    elif has_skip:
        sys.exit(3)
    else:
        sys.exit(0)

if __name__ == '__main__':
    main()