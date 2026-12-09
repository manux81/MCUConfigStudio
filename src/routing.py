"""Bounded, transactional route planning; not a hardware validator."""
from dataclasses import dataclass

@dataclass(frozen=True)
class PlanResult:
    ok: bool
    assignments: dict
    reason: str = ''
    visited: int = 0


def solve(project, requirements, keep_current=True, node_limit=25000):
    """requirements: mapping (peripheral, signal) -> candidate routes.

    Existing manual assignments, locked pads, GPIO and pads with custom labels or
    electrical settings stay fixed. Only required, unadorned routes may move.
    The caller commits the solution. The project is restored on every exit.
    """
    original = project.assignments.copy()
    existing_issues = project.issues()
    if existing_issues:
        details = '\n'.join(f'- {pad}: {message}' for pad,message in existing_issues)
        return PlanResult(False, original, 'Resolve existing routing conflicts first; no changes applied\n'+details)
    choices = {k: list(v) for k,v in requirements.items()}
    route_keys = {}
    for key, rows in choices.items():
        for r in rows: route_keys.setdefault(r.name, set()).add(key)
    protected = set(project.locked) | {p for p,v in project.labels.items() if v} | {p for p,v in project.pin_options.items() if v}
    fixed = {p:n for p,n in original.items() if keep_current or p in protected or n not in route_keys or project.db.routes[n].signal.startswith('GPIO')}
    pending = [k for k in choices if not any(n in {r.name for r in choices[k]} for n in fixed.values())]
    for k in pending:
        choices[k] = sorted(choices[k], key=lambda r: (original.get(r.pin)!=r.name,))
    visited = 0
    limit_hit = False
    best_failure = None
    def explain(key, rejected):
        """Explain one failed search branch, without treating tentative routes as fixed."""
        lines = [f'{key[0]}_{key[1]}:']
        hints = set()
        if not choices[key]:
            return lines+['  No candidate route in the selected device/package database.'], hints
        for r in choices[key][:12]:
            reasons = []
            if r.pin in project.locked:
                reasons.append('pad locked');hints.add('Unlock a pad only if the board wiring permits it.')
            if project.labels.get(r.pin):
                reasons.append('custom label: '+project.labels[r.pin])
                hints.add('Review custom labels and electrical settings that protect pads from relocation.')
            if project.pin_options.get(r.pin):
                reasons.append('custom electrical settings')
                hints.add('Review custom labels and electrical settings that protect pads from relocation.')
            occupied = project.assignments.get(r.pin)
            if occupied:
                signal = project.db.routes[occupied].logical_signal
                if r.pin in fixed:
                    reasons.append('occupied by '+signal+' (fixed assignment)')
                    if keep_current and r.pin not in protected and occupied in route_keys:
                        hints.add('Disable Keep Current Signals Placement to allow eligible routes to move.')
                    else:
                        hints.add('Review the fixed peripheral/GPIO assignment or reduce the required signals.')
                else:
                    reasons.append('required by '+signal+' in this attempted placement')
            reasons.extend(rejected.get(r.name, ()))
            lines.append(f'  {r.pin} [{r.name}]: '+('; '.join(reasons) or 'competes for pins needed by other required signals'))
        if len(choices[key])>12:lines.append(f'  … {len(choices[key])-12} additional candidate routes omitted.')
        return lines,hints

    def remember_failure(todo, key, rejected):
        nonlocal best_failure
        if best_failure is None or len(todo)<best_failure[0]:
            lines,hints=explain(key,rejected)
            best_failure=(len(todo),lines,hints)

    def available(k):
        return [r for r in choices[k] if r.pin not in project.assignments and r.pin not in protected]
    def visit(todo):
        nonlocal visited,limit_hit
        if not todo: return True
        if visited>=node_limit:
            limit_hit=True; return False
        key=min(todo,key=lambda k:len(available(k)))
        rejected={}
        for r in available(key):
            if visited>=node_limit:
                limit_hit=True; return False
            visited+=1
            project.assignments[r.pin]=r.name
            issues=project.issues()
            if issues:
                rejected[r.name]=[f'{pad}: {message}' for pad,message in issues]
            elif visit([k for k in todo if k!=key]): return True
            project.assignments.pop(r.pin,None)
        remember_failure(todo,key,rejected)
        return False
    try:
        project.assignments=fixed.copy()
        if visit(pending): return PlanResult(True,project.assignments.copy(),visited=visited)
        detail='Search limit reached; no changes applied' if limit_hit else 'No conflict-free placement; no changes applied'
        if best_failure:
            detail+='\n\nExample blocking requirement from an attempted placement:\n'+'\n'.join(best_failure[1])
            if best_failure[2]:detail+='\n\nPossible actions:\n'+'\n'.join('- '+hint for hint in sorted(best_failure[2]))
        if limit_hit:detail+='\nThe search stopped at its node limit; this does not prove that no valid placement exists.'
        return PlanResult(False,original,detail,visited)
    finally:
        project.assignments=original
