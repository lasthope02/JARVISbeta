"""Routine personali: una frase che fa partire più azioni.

Esempi a voce:
  «Jarvis, quando dico si gioca, apri Steam, apri Discord e metti musica lofi»
  «Crea una routine chiamata buongiorno: dammi il report, metti musica jazz»
  «Si gioca»                    → esegue la routine
  «Quali routine ho?»           · «Elimina la routine si gioca»

Le routine stanno in data/routines.json; il cervello può crearle anche con gli strumenti create_routine/list_routines/delete_routine.
"""
from __future__ import annotations

import re

import config
from tools import Store, tool

store = Store(config.DATA / "routines.json", {"routines": []})

VERBS = (r"apri|chiudi|metti|alza|abbassa|imposta|avvia|blocca|cerca|riproduci|attiva|disattiva|spegni|fammi|manda|scrivi|"
         r"ricordami|leggi|leggimi|dammi|dimmi|raccontami|spiegami|trovami|mostra|mostrami|controlla|chiama|guarda|calcola|traduci|"
         r"vai|passa|accendi|fai|cercami|silenzia|riprendi|ferma|scarica|invia|prenota")
SPLIT = re.compile(r"\s*(?:[,;]|\be poi\b|\bpoi\b|\bdopodiche\b|\bdopo\b|\be\b(?=\s+(?:" + VERBS + r")\b))\s*", re.I)


def split_actions(text: str) -> list[str]:
    """«apri Steam, apri Discord e metti musica» → ["apri Steam", "apri Discord", "metti musica"].
    «apri Discord e WhatsApp» → ["apri Discord", "apri WhatsApp"]."""
    parts = [p.strip(" .!") for p in SPLIT.split(text) if p and p.strip(" .!")]
    out = []
    for p in parts:
        m = re.fullmatch(r"(apri|chiudi|avvia)\s+(.+?)\s+e\s+(.+)", p, re.I)
        if m and len(m.group(3).split()) <= 3 and not re.search(r"\b(" + VERBS + r")\b", m.group(3), re.I):
            out += [f"{m.group(1)} {m.group(2)}", f"{m.group(1)} {m.group(3)}"]
        else:
            out.append(p)
    return out


def _key(s: str) -> str:
    from commands import norm
    return norm(s)


def find(norm_text: str) -> dict | None:
    for r in store.load()["routines"]:
        k = r["key"]
        if norm_text in (k, f"routine {k}", f"avvia la routine {k}", f"avvia routine {k}", f"esegui la routine {k}",
                         f"fai partire la routine {k}", f"modalita {k}"):
            return r
    return None


@tool("create_routine", "Crea una routine personale: quando l'utente dirà la frase 'trigger', Jarvis eseguirà in ordine le azioni "
      "'steps' (frasi brevi come le direbbe l'utente: 'apri Steam', 'metti musica lofi su YouTube', 'volume al 30').",
      {"trigger": {"type": "string"}, "steps": {"type": "array", "items": {"type": "string"}}}, ["trigger", "steps"])
def create_routine(trigger: str, steps: list[str]):
    trigger = trigger.strip(" «»\"'.,:")
    steps = [s.strip() for s in steps if s and s.strip()][:12]
    if not trigger or not steps:
        return "ERRORE: servono una frase e almeno un'azione."
    key = _key(trigger)
    if len(key) < 3:
        return "ERRORE: la frase della routine è troppo corta."
    data = store.load()
    data["routines"] = [r for r in data["routines"] if r["key"] != key] + [{"trigger": trigger, "key": key, "steps": steps}]
    store.save(data)
    return f"Routine «{trigger}» salvata: {'; '.join(steps)}."


@tool("list_routines", "Elenca le routine personali dell'utente.")
def list_routines():
    rs = store.load()["routines"]
    if not rs:
        return "Nessuna routine salvata."
    return " | ".join(f"«{r['trigger']}»: {', '.join(r['steps'])}" for r in rs)


@tool("delete_routine", "Elimina una routine personale.", {"trigger": {"type": "string"}}, ["trigger"])
def delete_routine(trigger: str):
    key = _key(trigger.strip(" «»\"'"))
    data = store.load()
    before = len(data["routines"])
    data["routines"] = [r for r in data["routines"] if r["key"] != key]
    store.save(data)
    return f"Routine «{trigger}» eliminata." if len(data["routines"]) < before else f"ERRORE: nessuna routine «{trigger}»."


def parse_create(text: str) -> tuple[str, list[str]] | None:
    """Riconosce le frasi per creare una routine a voce."""
    t = text.strip()
    m = re.search(r"quando (?:ti )?dico\s+[«\"“']?(.+?)[»\"”']?\s*(?:,|:|\s-\s|\bfai\b|\ballora\b|\btu\b|\bdevi\b)\s*(.+)$", t, re.I) or \
        re.search(r"(?:crea|nuova|aggiungi|salva)\s+(?:una\s+)?routine\s+(?:chiamata\s+|di nome\s+|per\s+)?[«\"“']?(.+?)[»\"”']?\s*[:,]\s*(.+)$", t, re.I)
    if not m:
        return None
    trigger, rest = m.group(1).strip(), m.group(2).strip()
    steps = split_actions(rest)
    return (trigger, steps) if trigger and steps else None
