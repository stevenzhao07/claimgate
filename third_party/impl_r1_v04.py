#!/usr/bin/env python3
import json
import sys
import os
import hashlib
import math
from typing import Dict, List, Any, Optional, Union, Tuple
from pathlib import Path

class ClaimGate:
    def __init__(self, claims_file: str, evidence_root: str):
        self.claims_file = claims_file
        self.evidence_root = evidence_root
        self.claims_data = self._load_claims()
        self.evidence_hashes: Dict[str, str] = {}
        self.verdicts: List[Dict[str, Any]] = []

    def _load_claims(self) -> Dict[str, Any]:
        try:
            with open(self.claims_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except json.JSONDecodeError:
            print("Invalid claims JSON", file=sys.stderr)
            sys.exit(1)

    def _normalize_path(self, path: str) -> str:
        path = path.replace('\\', '/')
        parts = []
        for part in path.split('/'):
            if part == '..':
                if parts:
                    parts.pop()
                else:
                    return ''  # Traversal attempt
            elif part not in ('.', ''):
                parts.append(part)
        return '/'.join(parts)

    def _check_path_safety(self, file_path: str) -> Optional[str]:
        if '\x00' in file_path:
            return 'missing'
        normalized = self._normalize_path(file_path)
        if not normalized or normalized.startswith('/') or ':' in normalized or '\\' in normalized:
            return 'traversal'
        full_path = os.path.join(self.evidence_root, normalized)
        if not os.path.abspath(full_path).startswith(os.path.abspath(self.evidence_root)):
            return 'traversal'
        return None

    def _get_evidence_hash(self, file_path: str) -> str:
        if file_path in self.evidence_hashes:
            return self.evidence_hashes[file_path]
        try:
            with open(os.path.join(self.evidence_root, file_path), 'rb') as f:
                content = f.read()
                sha256 = hashlib.sha256(content).hexdigest()
                self.evidence_hashes[file_path] = sha256
                return sha256
        except (IOError, OSError):
            return ''

    def _load_evidence(self, file_path: str) -> Tuple[Optional[Any], str]:
        safety = self._check_path_safety(file_path)
        if safety:
            return None, safety
        
        try:
            with open(os.path.join(self.evidence_root, file_path), 'r', encoding='utf-8') as f:
                try:
                    content = f.read()
                    self._get_evidence_hash(file_path)
                    return json.loads(content), 'resolved'
                except json.JSONDecodeError:
                    return None, 'badjson'
        except (IOError, OSError):
            return None, 'missing'

    def _resolve_pointer(self, data: Any, pointer: str) -> Tuple[Any, str]:
        if not pointer:
            return data, 'resolved'
        
        parts = pointer.split('.')
        current = data
        for part in parts:
            if '[' in part:
                base, idx = part.split('[', 1)
                idx = idx.rstrip(']')
                if base:
                    try:
                        current = current[base]
                    except (KeyError, TypeError):
                        return None, 'nopointer'
                
                if idx == '*':
                    if not isinstance(current, list):
                        return None, 'nopointer'
                    result = []
                    for item in current:
                        result.append(item)
                    current = result
                else:
                    try:
                        idx_num = int(idx)
                        current = current[idx_num]
                    except (ValueError, IndexError, TypeError):
                        return None, 'nopointer'
            else:
                try:
                    current = current[part]
                except (KeyError, TypeError):
                    return None, 'nopointer'
        return current, 'resolved'

    def _apply_where(self, data: Any, where: Dict[str, Any]) -> Tuple[Any, str]:
        if not isinstance(data, list):
            return None, 'where-not-list'
        
        field = where.get('field')
        op = where.get('op')
        value = where.get('value')
        
        if not field or not op or 'value' not in where:
            return None, 'badwhere'
        
        if op not in {'eq', 'gte', 'lte', 'gt', 'lt'}:
            return None, 'badwhere'
        
        filtered = []
        for item in data:
            if not isinstance(item, dict):
                continue
            if field not in item:
                return None, 'nofield'
            
            item_value = item[field]
            if op == 'eq':
                if item_value == value:
                    filtered.append(item)
            elif op == 'gte':
                if not isinstance(item_value, (int, float)) or not isinstance(value, (int, float)):
                    return None, 'compare-not-numeric'
                if item_value >= value:
                    filtered.append(item)
            elif op == 'lte':
                if not isinstance(item_value, (int, float)) or not isinstance(value, (int, float)):
                    return None, 'compare-not-numeric'
                if item_value <= value:
                    filtered.append(item)
            elif op == 'gt':
                if not isinstance(item_value, (int, float)) or not isinstance(value, (int, float)):
                    return None, 'compare-not-numeric'
                if item_value > value:
                    filtered.append(item)
            elif op == 'lt':
                if not isinstance(item_value, (int, float)) or not isinstance(value, (int, float)):
                    return None, 'compare-not-numeric'
                if item_value < value:
                    filtered.append(item)
        
        return filtered, 'resolved'

    def _apply_select(self, data: Any, select: Dict[str, Any]) -> Tuple[Any, str]:
        if not isinstance(data, list):
            return None, 'select-miss'
        
        field = select.get('field')
        value = select.get('value')
        pick = select.get('pick')
        
        if not field or 'value' not in select:
            return None, 'badselect'
        
        matched = []
        for item in data:
            if isinstance(item, dict) and field in item and item[field] == value:
                matched.append(item)
        
        if len(matched) == 0:
            return None, 'select-miss'
        if len(matched) > 1:
            return None, 'select-ambiguous'
        
        item = matched[0]
        if pick:
            if pick not in item:
                return None, 'pick-missing'
            return item[pick], 'resolved'
        return item, 'resolved'

    def _apply_aggregate(self, data: Any, aggregate: str) -> Tuple[Any, str]:
        if aggregate == 'sum':
            if not isinstance(data, list):
                return None, 'badagg'
            total = 0.0
            for item in data:
                if not isinstance(item, (int, float)):
                    return None, 'agg-not-numeric'
                total += item
            return total, 'resolved'
        elif aggregate == 'mean':
            if not isinstance(data, list):
                return None, 'badagg'
            if not data:
                return None, 'noaggdata'
            total = 0.0
            count = 0
            for item in data:
                if not isinstance(item, (int, float)):
                    return None, 'agg-not-numeric'
                total += item
                count += 1
            return total / count, 'resolved'
        elif aggregate == 'max':
            if not isinstance(data, list) or not data:
                return None, 'badagg'
            max_val = None
            for item in data:
                if not isinstance(item, (int, float)):
                    return None, 'agg-not-numeric'
                if max_val is None or item > max_val:
                    max_val = item
            return max_val, 'resolved'
        elif aggregate == 'min':
            if not isinstance(data, list) or not data:
                return None, 'badagg'
            min_val = None
            for item in data:
                if not isinstance(item, (int, float)):
                    return None, 'agg-not-numeric'
                if min_val is None or item < min_val:
                    min_val = item
            return min_val, 'resolved'
        elif aggregate in ('count', 'len'):
            if not isinstance(data, list):
                return None, 'badagg'
            return len(data), 'resolved'
        else:
            return None, 'badagg'

    def _resolve_evidence(self, evidence: Dict[str, Any], prefix: str = '') -> Tuple[Any, str]:
        file_path = evidence.get('file')
        if not file_path:
            return None, 'no-evidence'
        
        evidence_data, reason = self._load_evidence(file_path)
        if reason != 'resolved':
            return None, f'{prefix}{reason}' if prefix else reason
        
        pointer = evidence.get('pointer', '')
        if pointer is None:
            pointer = ''
        
        data, reason = self._resolve_pointer(evidence_data, pointer)
        if reason != 'resolved':
            return None, f'{prefix}{reason}' if prefix else reason
        
        # Check top-level where/select first
        where = evidence.get('where', evidence.get('evidence', {}).get('where'))
        if where:
            data, reason = self._apply_where(data, where)
            if reason != 'resolved':
                return None, f'{prefix}{reason}' if prefix else reason
        
        select = evidence.get('select', evidence.get('evidence', {}).get('select'))
        if select:
            data, reason = self._apply_select(data, select)
            if reason != 'resolved':
                return None, f'{prefix}{reason}' if prefix else reason
        
        aggregate = evidence.get('aggregate', evidence.get('evidence', {}).get('aggregate'))
        if aggregate:
            data, reason = self._apply_aggregate(data, aggregate)
            if reason != 'resolved':
                return None, f'{prefix}{reason}' if prefix else reason
        
        return data, 'resolved'

    def _check_eq(self, claim: Dict[str, Any], actual: Any) -> Tuple[str, str]:
        expect = claim.get('expect')
        if isinstance(expect, bool) or isinstance(actual, bool):
            if expect == actual:
                return 'PASS', 'eq-match'
            else:
                return 'FAIL', 'eq-mismatch'
        elif isinstance(expect, (int, float)) and isinstance(actual, (int, float)):
            if expect == actual:
                return 'PASS', 'eq-match'
            else:
                return 'FAIL', 'eq-mismatch'
        else:
            if expect == actual:
                return 'PASS', 'eq-match'
            else:
                return 'FAIL', 'eq-mismatch'

    def _check_gte(self, claim: Dict[str, Any], actual: Any) -> Tuple[str, str]:
        if not isinstance(actual, (int, float)):
            return 'FAIL', 'not-numeric'
        expect = claim.get('expect')
        if not isinstance(expect, (int, float)):
            return 'FAIL', 'compare-not-numeric'
        if actual >= expect:
            return 'PASS', 'gte-ok'
        else:
            return 'FAIL', 'gte-violated'

    def _check_lte(self, claim: Dict[str, Any], actual: Any) -> Tuple[str, str]:
        if not isinstance(actual, (int, float)):
            return 'FAIL', 'not-numeric'
        expect = claim.get('expect')
        if not isinstance(expect, (int, float)):
            return 'FAIL', 'compare-not-numeric'
        if actual <= expect:
            return 'PASS', 'lte-ok'
        else:
            return 'FAIL', 'lte-violated'

    def _check_approx_rel(self, claim: Dict[str, Any], actual: Any) -> Tuple[str, str]:
        if not isinstance(actual, (int, float)):
            return 'FAIL', 'not-numeric-or-no-tol'
        tol = claim.get('tol')
        if not isinstance(tol, (int, float)):
            return 'FAIL', 'not-numeric-or-no-tol'
        expect = claim.get('expect')
        if not isinstance(expect, (int, float)):
            return 'FAIL', 'compare-not-numeric'
        
        diff = abs(actual - expect)
        if expect == 0:
            if diff <= tol:
                return 'PASS', 'within-tol'
            else:
                return 'FAIL', 'beyond-tol'
        else:
            rel_diff = diff / abs(expect)
            if rel_diff <= tol:
                return 'PASS', 'within-tol'
            else:
                return 'FAIL', 'beyond-tol'

    def _check_sum_eq(self, claim: Dict[str, Any], actual: Any) -> Tuple[str, str]:
        if not isinstance(actual, (int, float)):
            return 'FAIL', 'agg-not-numeric'
        expect = claim.get('expect')
        if not isinstance(expect, (int, float)):
            return 'FAIL', 'compare-not-numeric'
        if actual == expect:
            return 'PASS', 'sum_eq-ok'
        else:
            return 'FAIL', 'sum_eq-mismatch'

    def _check_count_eq(self, claim: Dict[str, Any], actual: Any) -> Tuple[str, str]:
        if not isinstance(actual, (int, float)):
            return 'FAIL', 'agg-not-numeric'
        expect = claim.get('expect')
        if not isinstance(expect, (int, float)):
            return 'FAIL', 'compare-not-numeric'
        if actual == expect:
            return 'PASS', 'count_eq-ok'
        else:
            return 'FAIL', 'count_eq-mismatch'

    def _check_count_where(self, claim: Dict[str, Any], actual: Any) -> Tuple[str, str]:
        if not isinstance(actual, (int, float)):
            return 'FAIL', 'agg-not-numeric'
        expect = claim.get('expect')
        if not isinstance(expect, (int, float)):
            return 'FAIL', 'compare-not-numeric'
        if actual == expect:
            return 'PASS', 'count_where-ok'
        else:
            return 'FAIL', 'count_where-mismatch'

    def _check_select(self, claim: Dict[str, Any], actual: Any) -> Tuple[str, str]:
        expect = claim.get('expect')
        if isinstance(expect, str):
            if actual == expect:
                return 'PASS', 'eq-match'
            else:
                return 'FAIL', 'eq-mismatch'
        elif isinstance(expect, (int, float)) and isinstance(actual, (int, float)):
            tol = 0.001  # Default tolerance for select
            diff = abs(actual - expect)
            if expect == 0:
                if diff <= tol:
                    return 'PASS', 'within-tol'
                else:
                    return 'FAIL', 'beyond-tol'
            else:
                rel_diff = diff / abs(expect)
                if rel_diff <= tol:
                    return 'PASS', 'within-tol'
                else:
                    return 'FAIL', 'beyond-tol'
        else:
            if actual == expect:
                return 'PASS', 'eq-match'
            else:
                return 'FAIL', 'eq-mismatch'

    def _check_pct_of(self, claim: Dict[str, Any], numerator: Any) -> Tuple[str, str]:
        if not isinstance(numerator, (int, float)):
            return 'FAIL', 'not-numeric'
        
        of = claim.get('of')
        if not of:
            return 'FAIL', 'no-evidence'
        
        denominator, reason = self._resolve_evidence(of, 'denominator-')
        if reason != 'resolved':
            return 'SKIP', reason
        
        if not isinstance(denominator, (int, float)):
            return 'FAIL', 'denominator-not-numeric'
        if denominator == 0:
            return 'SKIP', 'denominator-zero'
        
        pct = (numerator / denominator) * 100
        expect = claim.get('expect')
        if not isinstance(expect, (int, float)):
            return 'FAIL', 'compare-not-numeric'
        
        tol = 0.002  # Default tolerance for pct_of
        diff = abs(pct - expect)
        if expect == 0:
            if diff <= tol:
                return 'PASS', 'within-tol'
            else:
                return 'FAIL', 'beyond-tol'
        else:
            rel_diff = diff / abs(expect)
            if rel_diff <= tol:
                return 'PASS', 'within-tol'
            else:
                return 'FAIL', 'beyond-tol'

    def _check_delta_pct(self, claim: Dict[str, Any]) -> Tuple[str, str]:
        before = claim.get('before')
        after = claim.get('after')
        if not before or not after:
            return 'FAIL', 'no-evidence'
        
        before_val, before_reason = self._resolve_evidence(before, 'before-')
        if before_reason != 'resolved':
            return 'SKIP', before_reason
        
        after_val, after_reason = self._resolve_evidence(after, 'after-')
        if after_reason != 'resolved':
            return 'SKIP', after_reason
        
        if not isinstance(before_val, (int, float)) or not isinstance(after_val, (int, float)):
            return 'SKIP', 'delta-not-numeric'
        if before_val == 0:
            return 'SKIP', 'before-zero'
        
        delta = ((after_val - before_val) / before_val) * 100
        expect = claim.get('expect')
        if not isinstance(expect, (int, float)):
            return 'FAIL', 'compare-not-numeric'
        
        tol = 0.002  # Default tolerance for delta_pct
        diff = abs(delta - expect)
        if expect == 0:
            if diff <= tol:
                return 'PASS', 'within-tol'
            else:
                return 'FAIL', 'beyond-tol'
        else:
            rel_diff = diff / abs(expect)
            if rel_diff <= tol:
                return 'PASS', 'within-tol'
            else:
                return 'FAIL', 'beyond-tol'

    def _check_exists(self, claim: Dict[str, Any], actual: Any) -> Tuple[str, str]:
        return 'PASS', 'resolved'

    def process_claim(self, claim: Dict[str, Any]) -> Dict[str, Any]:
        op = claim.get('op')
        if not op:
            return {'id': claim['id'], 'verdict': 'FAIL', 'reason': 'unknown-op'}
        
        evidence = claim.get('evidence', {})
        if not evidence and op not in ('exists', 'pct_of', 'delta_pct'):
            return {'id': claim['id'], 'verdict': 'FAIL', 'reason': 'no-evidence'}
        
        if op == 'pct_of':
            numerator, reason = self._resolve_evidence(evidence)
            if reason != 'resolved':
                return {'id': claim['id'], 'verdict': 'SKIP', 'reason': reason}
            verdict, reason = self._check_pct_of(claim, numerator)
            return {'id': claim['id'], 'verdict': verdict, 'reason': reason, 'recomputed': numerator, 'expect': claim.get('expect')}
        elif op == 'delta_pct':
            verdict, reason = self._check_delta_pct(claim)
            return {'id': claim['id'], 'verdict': verdict, 'reason': reason, 'expect': claim.get('expect')}
        else:
            actual, reason = self._resolve_evidence(evidence)
            if reason != 'resolved':
                return {'id': claim['id'], 'verdict': 'SKIP', 'reason': reason}
            
            if op == 'eq':
                verdict, reason = self._check_eq(claim, actual)
            elif op == 'gte':
                verdict, reason = self._check_gte(claim, actual)
            elif op == 'lte':
                verdict, reason = self._check_lte(claim, actual)
            elif op == 'approx_rel':
                verdict, reason = self._check_approx_rel(claim, actual)
            elif op == 'sum_eq':
                verdict, reason = self._check_sum_eq(claim, actual)
            elif op == 'count_eq':
                verdict, reason = self._check_count_eq(claim, actual)
            elif op == 'count_where':
                verdict, reason = self._check_count_where(claim, actual)
            elif op == 'select':
                verdict, reason = self._check_select(claim, actual)
            elif op == 'exists':
                verdict, reason = self._check_exists(claim, actual)
            else:
                return {'id': claim['id'], 'verdict': 'FAIL', 'reason': 'unknown-op'}
            
            return {'id': claim['id'], 'verdict': verdict, 'reason': reason, 'recomputed': actual, 'expect': claim.get('expect')}

    def process_all_claims(self):
        for claim in self.claims_data['claims']:
            result = self.process_claim(claim)
            self.verdicts.append(result)

    def get_seal_data(self) -> Dict[str, Any]:
        return {
            'tool': 'claimgate',
            'subject': self.claims_data.get('subject', ''),
            'verdict': self.get_overall_verdict(),
            'verdicts': self.verdicts,
            'evidence_hashes': self.evidence_hashes
        }

    def get_overall_verdict(self) -> str:
        has_fail = any(v['verdict'] == 'FAIL' for v in self.verdicts)
        has_skip = any(v['verdict'] == 'SKIP' for v in self.verdicts)
        
        if has_fail:
            return 'FAIL'
        elif has_skip:
            return 'SKIP'
        else:
            return 'PASS'

    def get_exit_code(self) -> int:
        overall = self.get_overall_verdict()
        if overall == 'FAIL':
            return 1
        elif overall == 'SKIP':
            return 3
        else:
            return 0

def main():
    if len(sys.argv) < 3 or sys.argv[1] != 'check':
        print(f"Usage: {sys.argv[0]} check <claims.json> [--seal <out.json>]", file=sys.stderr)
        sys.exit(1)
    
    claims_file = sys.argv[2]
    seal_file = None
    if '--seal' in sys.argv:
        seal_idx = sys.argv.index('--seal')
        if seal_idx + 1 < len(sys.argv):
            seal_file = sys.argv[seal_idx + 1]
    
    evidence_root = os.path.dirname(os.path.abspath(claims_file))
    gate = ClaimGate(claims_file, evidence_root)
    gate.process_all_claims()
    
    if seal_file:
        with open(seal_file, 'w', encoding='utf-8') as f:
            json.dump(gate.get_seal_data(), f, ensure_ascii=False, indent=2)
    
    sys.exit(gate.get_exit_code())

if __name__ == '__main__':
    main()