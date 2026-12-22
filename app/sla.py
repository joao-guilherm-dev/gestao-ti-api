"""Metas de SLA por prioridade, em tempo corrido (24x7)."""

from datetime import timedelta

# prioridade: (horas para a primeira resposta, horas para resolver)
SLA_HOURS = {
    "critica": (1, 4),
    "alta": (4, 8),
    "media": (8, 24),
    "baixa": (24, 72),
}

# Mudanças de status permitidas. "fechado" é final.
TRANSITIONS = {
    "aberto": {"em_andamento", "aguardando", "resolvido"},
    "em_andamento": {"aguardando", "resolvido"},
    "aguardando": {"em_andamento", "resolvido"},
    "resolvido": {"em_andamento", "fechado"},
    "fechado": set(),
}

# Status em que o relógio de resolução para.
CLOCK_STOPPED = {"aguardando", "resolvido"}
OPEN = ("aberto", "em_andamento", "aguardando")


def targets(priority: str) -> tuple[timedelta, timedelta]:
    response, resolution = SLA_HOURS[priority]
    return timedelta(hours=response), timedelta(hours=resolution)
