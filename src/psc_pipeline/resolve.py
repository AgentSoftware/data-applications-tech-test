"""Follow ownership chains into control levels (spec sections 4, 5 and 6).

For each company, a breadth-first walk up the corporate PSC edges visits every company at most
once, so cycles end on their own. Level n holds what is registered against the companies first
reached after n hops. Each person appears once, at the lowest level where they're found.
"""

from __future__ import annotations

from collections.abc import Iterator

from psc_pipeline.classify import CompanyPSCs
from psc_pipeline.normalise import PersonIndex, identity
from psc_pipeline.quality import Quality

SAFETY_CAP = 50  # not a depth limit: real chains reach 22. Only stops a runaway walk.


def parent_graph(companies: dict[str, CompanyPSCs]) -> dict[str, list[str]]:
    """company -> sorted, de-duplicated parent companies it can be followed to."""
    return {c: sorted({e.parent for e in co.edges}) for c, co in companies.items()}


def cyclic_companies(graph: dict[str, list[str]]) -> set[str]:
    """Companies that sit on an ownership cycle, including ones that own themselves.

    Tarjan's strongly-connected-components algorithm, written iteratively so long chains can't
    hit Python's recursion limit.
    """
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    cyclic: set[str] = set()
    counter = 0

    for root in graph:
        if root in index:
            continue
        work = [(root, iter(graph.get(root, ())))]
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        while work:
            node, children = work[-1]
            advanced = False
            for child in children:
                if child not in index:
                    index[child] = low[child] = counter
                    counter += 1
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(graph.get(child, ()))))
                    advanced = True
                    break
                if child in on_stack:
                    low[node] = min(low[node], index[child])
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                component = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.append(member)
                    if member == node:
                        break
                if len(component) > 1 or node in graph.get(node, ()):
                    cyclic.update(component)
    return cyclic


def _via(company: str, x: dict) -> dict:
    """The control relationship with one company: natures of control are per company."""
    return {
        "company_number": company,
        "natures_of_control": list(x.get("natures_of_control") or []),
        "notified_on": x.get("notified_on"),
    }


def _entry(x: dict, company: str, route: list[str]) -> dict:
    """An output entry: the subject's details, plus via (per company) and one shortest path."""
    out = {k: v for k, v in x.items() if k not in ("natures_of_control", "notified_on")}
    out["via"] = [_via(company, x)]
    out["path"] = route
    return out


def resolve_company(
    start: str,
    companies: dict[str, CompanyPSCs],
    graph: dict[str, list[str]],
    cyclic: set[str],
    snapshot_date: str,
    cap: int = SAFETY_CAP,
) -> tuple[dict, dict]:
    """Build the output record for one company. Returns (record, stats for the quality report)."""
    levels: list[dict] = []
    statements: list[dict] = []
    exemptions: list[dict] = []
    found = PersonIndex()  # person -> (level first found, output entry)
    path: dict[str, list[str]] = {start: [start]}
    stats = {"multi_via": 0, "seen_at_lower_level": 0, "depth": 0}

    frontier = [start]
    level = 0
    while frontier and level <= cap:
        entry = {"level": level, "persons": [], "non_person_controllers": [], "unresolved": []}
        for company in frontier:
            co, route = companies[company], path[company]
            for person in co.persons.values():
                out = _entry(person, company, route)
                seen = found.match_or_add(identity(person), (level, out))
                if seen is not None:
                    first_level, out = seen
                    if first_level == level:
                        # Same person through another company at this level: keep that
                        # company's own control details alongside the first (candidate decision).
                        out["via"].append(_via(company, person))
                        out["source_records"] = out["source_records"] + person["source_records"]
                        out["flags"] = sorted(set(out["flags"]) | set(person["flags"]))
                        stats["multi_via"] += 1
                    else:
                        stats["seen_at_lower_level"] += 1
                    continue
                entry["persons"].append(out)
            for x in co.non_person_controllers:
                entry["non_person_controllers"].append(_entry(x, company, route))
            for x in co.unresolved:
                entry["unresolved"].append(_entry(x, company, route))
            statements += [{**s, "company_number": company, "level": level} for s in co.statements]
            exemptions += [{**e, "company_number": company, "level": level} for e in co.exemptions]
        if entry["persons"] or entry["non_person_controllers"] or entry["unresolved"]:
            levels.append(entry)

        next_frontier = []
        for company in frontier:
            for parent in graph[company]:
                if parent not in path:
                    path[parent] = path[company] + [parent]
                    next_frontier.append(parent)
        if next_frontier:
            stats["depth"] = level + 1
        frontier = next_frontier
        level += 1

    record = {
        "company_number": start,
        "snapshot_date": snapshot_date,
        "levels": levels,
        "statements": statements,
        "exemptions": exemptions,
        "cycle_detected": not cyclic.isdisjoint(path),
        "truncated": bool(frontier),
    }
    return record, stats


def resolve_all(
    companies: dict[str, CompanyPSCs], snapshot_date: str, quality: Quality
) -> Iterator[dict]:
    graph = parent_graph(companies)
    cyclic = cyclic_companies(graph)
    quality.resolution["companies_on_a_cycle"] = len(cyclic)
    quality.resolution["self_owning_companies"] = sum(1 for c, ps in graph.items() if c in ps)
    for company in sorted(companies):
        record, stats = resolve_company(company, companies, graph, cyclic, snapshot_date)
        quality.resolution["records"] += 1
        quality.resolution["responses_with_cycle"] += record["cycle_detected"]
        quality.resolution["responses_truncated"] += record["truncated"]
        quality.resolution["person_found_via_several_companies_same_level"] += stats["multi_via"]
        quality.resolution["person_also_found_at_higher_level"] += stats["seen_at_lower_level"]
        quality.max_depth = max(quality.max_depth, stats["depth"])
        yield record
