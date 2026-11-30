def resolve(root, pointer, aggregate=None, select=None, where=None):
    def resolve_pointer(root, pointer):
        if pointer == "": return ("ok", root)
        segments = pointer.split('.')
        cur = [root]
        wild = False
        for seg in segments:
            name = seg.split('[')[0] if '[' in seg else seg
            steps = []
            if '[' in seg:
                steps = [f"[{x}]" for x in seg[len(name)+1:-1].split('][')]
            nxt = []
            for v in cur:
                if name != "":
                    if not (isinstance(v, dict) and name in v):
                        continue
                    v = v[name]
                alive = True
                for st in steps:
                    if st == "[*]":
                        wild = True
                        if not isinstance(v, list):
                            alive = False
                            break
                        if len(v) == 0:
                            alive = False
                            break
                        nxt.extend(v)
                        v = None
                        alive = False
                        break
                    else:
                        i = int(st[1:-1])
                        if not (isinstance(v, list) and 0 <= i < len(v)):
                            alive = False
                            break
                        v = v[i]
                if alive:
                    nxt.append(v)
            cur = nxt
        if not cur:
            return ("ok", []) if wild else ("nopointer", None)
        return ("ok", cur[0] if (len(cur) == 1 and not wild) else cur)

    status, value = resolve_pointer(root, pointer)
    if status != "ok":
        return (status, None)
    
    # Apply where
    if where is not None:
        if not isinstance(where, dict) or 'op' not in where or 'field' not in where:
            return ("badwhere", None)
        if where['op'] not in {'eq', 'gte', 'lte', 'gt', 'lt'}:
            return ("badwhere", None)
        if not isinstance(value, list):
            return ("where-not-list", None)
        
        field = where['field']
        op = where['op']
        target = where.get('value')
        filtered = []
        has_field = False
        
        for item in value:
            if not isinstance(item, dict):
                continue
            if field not in item:
                continue
            has_field = True
            item_value = item[field]
            
            if op == 'eq':
                if item_value == target:
                    filtered.append(item)
            elif op in {'gte', 'lte', 'gt', 'lt'}:
                if not isinstance(item_value, (int, float)) or isinstance(item_value, bool):
                    continue
                if not isinstance(target, (int, float)) or isinstance(target, bool):
                    continue
                if op == 'gte' and item_value >= target:
                    filtered.append(item)
                elif op == 'lte' and item_value <= target:
                    filtered.append(item)
                elif op == 'gt' and item_value > target:
                    filtered.append(item)
                elif op == 'lt' and item_value < target:
                    filtered.append(item)
        
        if not has_field:
            return ("nofield", None)
        value = filtered
    
    # Apply select
    if select is not None:
        if not isinstance(select, dict) or 'field' not in select or 'value' not in select:
            return ("badselect", None)
        if not isinstance(value, list):
            return ("badselect", None)
        
        field = select['field']
        target = select['value']
        pick = select.get('pick')
        matched = []
        
        for item in value:
            if not isinstance(item, dict):
                continue
            if field not in item:
                continue
            if item[field] == target:
                matched.append(item)
        
        if not matched:
            return ("select-miss", None)
        if len(matched) > 1:
            return ("select-ambiguous", None)
        
        selected = matched[0]
        if pick is not None:
            if pick not in selected:
                return ("pick-missing", None)
            value = selected[pick]
        else:
            value = selected
    
    # Apply aggregate
    if aggregate is not None:
        if aggregate not in {'sum', 'mean', 'max', 'min', 'count', 'len'}:
            return ("badagg", None)
        
        if not isinstance(value, list):
            value = [value]
        
        if aggregate in {'sum', 'mean', 'max', 'min'}:
            numeric_values = []
            for item in value:
                if isinstance(item, (int, float)) and not isinstance(item, bool):
                    numeric_values.append(item)
            if not numeric_values:
                return ("noaggdata", None)
            
            if aggregate == 'sum':
                value = sum(numeric_values)
            elif aggregate == 'mean':
                value = sum(numeric_values) / len(numeric_values)
            elif aggregate == 'max':
                value = max(numeric_values)
            elif aggregate == 'min':
                value = min(numeric_values)
        else:  # count or len
            value = len(value)
    
    return ("ok", value)
