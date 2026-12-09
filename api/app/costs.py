"""Module Coûts : calcul des montants prévus et réels d'une intervention.

Deux sources de coût, additionnées :

- les dépenses saisies sur une tâche, une phase ou un jalon (matériel, licences, sous-traitance…),
  prévues (cost_planned) et réelles (cost_actual) ;
- la main-d'œuvre, calculée seulement sur les tâches qui n'ont pas de sous-tâches, pour ne pas
  compter deux fois le même temps : durée prévue (une heure par défaut, comme la chronologie)
  × taux horaire de chaque personne affectée pour le prévu. Chaque personne affectée est comptée
  sur toute la durée de la tâche, comme dans la vue Charge.
- le réel de la main-d'œuvre vient de la feuille de temps (table time_entry), seule source du
  temps passé : chaque saisie compte au taux de la personne qui l'a faite. Une tâche terminée sans
  aucune saisie peut compter son temps prévu (réglage du module).

Les totaux d'une phase ou d'une tâche maître reprennent ses propres dépenses plus celles de tout
ce qui est rangé dessous. Le total de l'intervention est la somme de toutes les tâches.

Rien ici ne lit la base : la collecte est faite par l'appelant, ce qui garde le calcul testable.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from .custom import CostModule
from .models import NodeStatus, PlanNode
from .schedule import DEFAULT_MIN


@dataclass
class NodeCost:
    fixed_planned: float = 0.0
    fixed_actual: float = 0.0
    labour_planned: float = 0.0
    labour_actual: float = 0.0
    hours_planned: float = 0.0
    hours_actual: float = 0.0
    # Le temps réel vient de la durée prévue (tâche terminée sans aucune saisie)
    hours_assumed: bool = False
    # Une personne affectée n'a pas de taux (et aucun taux par défaut n'est réglé)
    missing_rate: bool = False
    # Cumuls : la tâche et tout ce qui est rangé dessous
    planned_total: float = 0.0
    actual_total: float = 0.0
    forecast_total: float = 0.0

    @property
    def planned(self) -> float:
        return self.fixed_planned + self.labour_planned

    @property
    def actual(self) -> float:
        return self.fixed_actual + self.labour_actual


@dataclass
class PersonCost:
    user_id: uuid.UUID
    rate: float | None
    hours_planned: float = 0.0
    hours_actual: float = 0.0
    planned: float = 0.0
    actual: float = 0.0


@dataclass
class Summary:
    nodes: dict[uuid.UUID, NodeCost]
    people: dict[uuid.UUID, PersonCost]
    budget: float | None
    planned: float = 0.0
    actual: float = 0.0
    forecast: float = 0.0
    fixed_planned: float = 0.0
    fixed_actual: float = 0.0
    labour_planned: float = 0.0
    labour_actual: float = 0.0
    missing_rates: list[uuid.UUID] = field(default_factory=list)

    @property
    def variance(self) -> float:
        """Écart réel - prévu : positif = on dépense plus que prévu."""
        return self.actual - self.planned

    @property
    def remaining(self) -> float | None:
        return None if self.budget is None else self.budget - self.actual

    @property
    def consumed_pct(self) -> int | None:
        if not self.budget:
            return None
        return round(100 * self.actual / self.budget)

    def state(self, warn_pct: int) -> str:
        """sans_budget, ok, attention (seuil atteint ou prévu > budget), depasse (réel ou prévision > budget)."""
        if self.budget is None:
            return "sans_budget"
        if self.actual > self.budget + 0.005 or self.forecast > self.budget + 0.005:
            return "depasse"
        if self.planned > self.budget + 0.005 or (self.budget > 0 and 100 * self.actual / self.budget >= warn_pct):
            return "attention"
        return "ok"


def money(v: float) -> float:
    return round(v + 0.0, 2)


def compute(
    nodes: list[PlanNode],
    rates: dict[uuid.UUID, float | None],
    cfg: CostModule,
    budget: float | None = None,
    spent: dict[uuid.UUID, dict[uuid.UUID, int]] | None = None,
) -> Summary:
    """spent : minutes saisies dans la feuille de temps, par tâche puis par personne."""
    ids = {n.id for n in nodes}
    kids: dict[uuid.UUID | None, list[PlanNode]] = defaultdict(list)
    for n in nodes:
        kids[n.parent_id if n.parent_id in ids else None].append(n)

    people: dict[uuid.UUID, PersonCost] = {}
    own: dict[uuid.UUID, NodeCost] = {}
    missing: set[uuid.UUID] = set()
    spent = spent or {}

    def rate_of(uid: uuid.UUID, hours: float, c: NodeCost) -> float:
        rate = rates.get(uid)
        if rate is None:
            rate = cfg.default_rate
        if rate is None:
            if hours:
                c.missing_rate = True
                missing.add(uid)
            return 0.0
        return rate

    def person(uid: uuid.UUID) -> PersonCost:
        return people.setdefault(uid, PersonCost(user_id=uid, rate=rates.get(uid)))

    for n in nodes:
        c = NodeCost(fixed_planned=float(n.cost_planned or 0), fixed_actual=float(n.cost_actual or 0))
        logged = spent.get(n.id, {})
        leaf = not kids.get(n.id)
        if leaf:
            # Même durée que la chronologie : sans durée saisie, une heure pour une tâche, rien pour un jalon.
            minutes = n.duration_min if n.duration_min is not None else DEFAULT_MIN.get(n.kind, 60)
            each = minutes / 60
            # Comme la feuille de temps : la durée compte pour chaque personne affectée (une au moins).
            c.hours_planned = each * max(1, len(n.assignees))
            assume = not logged and cfg.done_counts_planned and n.status == NodeStatus.termine and each > 0
            c.hours_assumed = assume
            for a in n.assignees:
                rate = rate_of(a.user_id, each, c)
                c.labour_planned += each * rate
                p = person(a.user_id)
                p.hours_planned += each
                p.planned += each * rate
                if assume:
                    c.hours_actual += each
                    c.labour_actual += each * rate
                    p.hours_actual += each
                    p.actual += each * rate
            if assume and not n.assignees:
                c.hours_actual = c.hours_planned
        # Le réel vient de la feuille de temps : chaque saisie au taux de la personne qui l'a faite.
        for uid, mins in logged.items():
            hours = mins / 60
            rate = rate_of(uid, hours, c)
            c.hours_actual += hours
            c.labour_actual += hours * rate
            p = person(uid)
            p.hours_actual += hours
            p.actual += hours * rate
        own[n.id] = c

    done: set[uuid.UUID] = set()

    def roll(n: PlanNode) -> NodeCost:
        c = own[n.id]
        if n.id in done:
            return c
        done.add(n.id)
        c.planned_total, c.actual_total = c.planned, c.actual
        # Prévision à terminaison : ce qui est fini compte pour ce qu'il a coûté, le reste pour
        # le plus grand du prévu et du déjà dépensé.
        finished = n.status == NodeStatus.termine
        c.forecast_total = c.actual if finished else max(c.planned, c.actual)
        for k in kids.get(n.id, []):
            kc = roll(k)
            c.planned_total += kc.planned_total
            c.actual_total += kc.actual_total
            c.forecast_total += kc.forecast_total
        return c

    s = Summary(nodes=own, people=people, budget=budget, missing_rates=sorted(missing, key=str))
    for n in kids.get(None, []):
        c = roll(n)
        s.planned += c.planned_total
        s.actual += c.actual_total
        s.forecast += c.forecast_total
    for c in own.values():
        s.fixed_planned += c.fixed_planned
        s.fixed_actual += c.fixed_actual
        s.labour_planned += c.labour_planned
        s.labour_actual += c.labour_actual
    return s


def node_dict(c: NodeCost) -> dict[str, Any]:
    return {
        "fixed_planned": money(c.fixed_planned),
        "fixed_actual": money(c.fixed_actual),
        "labour_planned": money(c.labour_planned),
        "labour_actual": money(c.labour_actual),
        "hours_planned": round(c.hours_planned, 2),
        "hours_actual": round(c.hours_actual, 2),
        "hours_assumed": c.hours_assumed,
        "missing_rate": c.missing_rate,
        "planned": money(c.planned),
        "actual": money(c.actual),
        "planned_total": money(c.planned_total),
        "actual_total": money(c.actual_total),
        "forecast_total": money(c.forecast_total),
    }


def totals_dict(s: Summary, warn_pct: int) -> dict[str, Any]:
    return {
        "budget": None if s.budget is None else money(s.budget),
        "planned": money(s.planned),
        "actual": money(s.actual),
        "forecast": money(s.forecast),
        "variance": money(s.variance),
        "remaining": None if s.remaining is None else money(s.remaining),
        "consumed_pct": s.consumed_pct,
        "fixed_planned": money(s.fixed_planned),
        "fixed_actual": money(s.fixed_actual),
        "labour_planned": money(s.labour_planned),
        "labour_actual": money(s.labour_actual),
        "state": s.state(warn_pct),
    }


SYMBOLS = {"EUR": "€", "USD": "$", "GBP": "£", "CHF": "CHF", "CAD": "$ CA", "JPY": "¥", "AUD": "$ AU"}
NO_DECIMALS = {"XOF", "XAF", "JPY"}


def fmt(value: float | None, currency: str, lang: str = "fr") -> str:
    """Montant lisible pour les fichiers exportés et le rapport : 12 345,50 € (fr), €12,345.50 (en)."""
    if value is None:
        return "—"
    digits = 0 if currency in NO_DECIMALS else 2
    sym = SYMBOLS.get(currency, currency)
    neg = value < 0
    text = f"{abs(value):,.{digits}f}"
    if lang == "en":
        out = f"{sym}{text}" if sym in ("€", "$", "£", "¥") else f"{text} {sym}"
    else:
        text = text.replace(",", " ").replace(".", ",")
        out = f"{text} {sym}"
    return f"-{out}" if neg else out


def phases(nodes: list[PlanNode], s: Summary) -> list[tuple[PlanNode, NodeCost]]:
    """Lignes « par phase » : le premier niveau de la carte, ou les enfants d'une racine unique
    (même règle que le rapport)."""
    ids = {n.id for n in nodes}
    kids: dict[uuid.UUID | None, list[PlanNode]] = defaultdict(list)
    for n in nodes:
        kids[n.parent_id if n.parent_id in ids else None].append(n)
    for k in kids.values():
        k.sort(key=lambda n: (n.position, n.title))
    tops = kids.get(None, [])
    while len(tops) == 1 and len(kids.get(tops[0].id, [])) >= 2:
        tops = kids[tops[0].id]
    return [(n, s.nodes[n.id]) for n in tops]


def report_block(
    nodes: list[PlanNode], s: Summary, cfg: CostModule, names: dict[uuid.UUID, str], with_nodes: bool = False
) -> dict[str, Any]:
    """Partie « Coûts » du rapport et des exports (with_nodes : le détail par tâche, pour les classeurs)."""
    out = {
        "currency": cfg.currency,
        "totals": totals_dict(s, cfg.warn_pct),
        "phases": [
            {
                "title": n.title,
                "planned": money(c.planned_total),
                "actual": money(c.actual_total),
                "forecast": money(c.forecast_total),
                "variance": money(c.actual_total - c.planned_total),
            }
            for n, c in phases(nodes, s)
        ],
        "people": [
            {
                "name": names.get(p.user_id, "?"),
                "hours_planned": round(p.hours_planned, 2),
                "hours_actual": round(p.hours_actual, 2),
                "planned": money(p.planned),
                "actual": money(p.actual),
            }
            for p in sorted(s.people.values(), key=lambda p: -p.planned)
        ],
        "missing_rates": [names.get(u, "?") for u in s.missing_rates],
    }
    if with_nodes:
        out["nodes"] = {n.id: node_dict(s.nodes[n.id]) for n in nodes}
    return out
