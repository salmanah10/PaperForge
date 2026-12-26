"""Choose questions from the question bank to match a blueprint.

For each question type the teacher asked for, the assembler:
  1. splits the requested count by difficulty (easy / medium / hard percentages),
  2. splits it by topic weightage,
  3. picks the questions that fit these targets best.
"""
import random

from questions.models import Question

from .models import SECTION_ORDER

DIFFICULTIES = [Question.EASY, Question.MEDIUM, Question.HARD]


def largest_remainder(total, weights):
    """Split a whole number `total` in proportion to `weights` (no rounding drift)."""
    keys = list(weights)
    if total <= 0 or not keys:
        return {k: 0 for k in keys}
    values = {k: max(float(weights[k]), 0.0) for k in keys}
    if sum(values.values()) == 0:
        values = {k: 1.0 for k in keys}
    scale = sum(values.values())
    raw = {k: total * values[k] / scale for k in keys}
    result = {k: int(raw[k]) for k in keys}
    leftover = total - sum(result.values())
    for k in sorted(keys, key=lambda k: (-(raw[k] - result[k]), str(k)))[:leftover]:
        result[k] += 1
    return result


def _topic_weights(course, candidates):
    weights = {t.id: t.weightage for t in course.topics.all()}
    present = {q.topic_id for q in candidates}
    known = [weights[i] for i in present if i in weights]
    average = (sum(known) / len(known)) if known else 1
    return {i: weights.get(i, average) for i in present}


def _flow_assignment(difficulty_targets, topic_targets, cells):
    """How many questions to take from each (difficulty, topic) cell.

    This is a small max-flow problem: source -> difficulty -> topic -> sink.
    Each difficulty can supply its target, each topic can receive its target,
    and a cell can give at most as many questions as it contains. The flow
    satisfies both targets together whenever that is possible.
    """
    residual = {}

    def add_edge(u, v, capacity):
        residual.setdefault(u, {})
        residual.setdefault(v, {})
        residual[u][v] = residual[u].get(v, 0) + capacity
        residual[v].setdefault(u, 0)

    source, sink = "source", "sink"
    for d, amount in difficulty_targets.items():
        add_edge(source, ("d", d), amount)
    for t, amount in topic_targets.items():
        add_edge(("t", t), sink, amount)
    for (d, t), questions in cells.items():
        if questions and d in difficulty_targets and t in topic_targets:
            add_edge(("d", d), ("t", t), len(questions))

    while True:  # Edmonds-Karp: repeatedly push flow along a shortest path
        parent, queue = {source: None}, [source]
        for u in queue:
            for v, capacity in residual.get(u, {}).items():
                if capacity > 0 and v not in parent:
                    parent[v] = u
                    queue.append(v)
        if sink not in parent:
            break
        bottleneck, v = float("inf"), sink
        while parent[v] is not None:
            bottleneck = min(bottleneck, residual[parent[v]][v])
            v = parent[v]
        v = sink
        while parent[v] is not None:
            residual[parent[v]][v] -= bottleneck
            residual[v][parent[v]] += bottleneck
            v = parent[v]

    assignment = {}
    for (d, t), questions in cells.items():
        edge = residual.get(("d", d), {})
        if ("t", t) in edge:
            used = len(questions) - edge[("t", t)]
            if used > 0:
                assignment[(d, t)] = used
    return assignment


def pick(course, candidates, take, split, rng):
    difficulty_targets = largest_remainder(take, {d: split.get(d, 0) for d in DIFFICULTIES})
    topic_targets = largest_remainder(take, _topic_weights(course, candidates))

    cells = {}
    for q in candidates:
        cells.setdefault((q.difficulty, q.topic_id), []).append(q)
    for questions in cells.values():
        rng.shuffle(questions)

    chosen = []
    for (d, t), amount in _flow_assignment(difficulty_targets, topic_targets, cells).items():
        chosen += cells[(d, t)][:amount]
        cells[(d, t)] = cells[(d, t)][amount:]

    # If both targets cannot be met together, fill the rest: difficulty first, then topic.
    difficulty_left = dict(difficulty_targets)
    topic_left = dict(topic_targets)
    for q in chosen:
        difficulty_left[q.difficulty] = difficulty_left.get(q.difficulty, 0) - 1
        topic_left[q.topic_id] = topic_left.get(q.topic_id, 0) - 1
    pool = [q for questions in cells.values() for q in questions]
    while len(chosen) < take and pool:
        best = max(
            pool,
            key=lambda q: (
                (2 if difficulty_left.get(q.difficulty, 0) > 0 else 0)
                + (1 if topic_left.get(q.topic_id, 0) > 0 else 0)
                + rng.random() * 0.1
            ),
        )
        pool.remove(best)
        chosen.append(best)
        difficulty_left[best.difficulty] = difficulty_left.get(best.difficulty, 0) - 1
        topic_left[best.topic_id] = topic_left.get(best.topic_id, 0) - 1

    chosen.sort(key=lambda q: (DIFFICULTIES.index(q.difficulty), q.id))  # easy to hard
    return chosen


def assemble(course, counts, split, seed=None):
    """Return (selected, shortages).

    counts: {qtype: how many}; split: {"easy": %, "medium": %, "hard": %}.
    selected: {qtype: [Question, ...]}; shortages: [(qtype, wanted, available)].
    """
    rng = random.Random(seed)
    selected, shortages = {}, []
    for qtype in SECTION_ORDER:
        wanted = counts.get(qtype, 0)
        if wanted <= 0:
            continue
        candidates = list(course.questions.filter(qtype=qtype).select_related("topic"))
        take = min(wanted, len(candidates))
        if take < wanted:
            shortages.append((qtype, wanted, len(candidates)))
        if take:
            selected[qtype] = pick(course, candidates, take, split, rng)
    return selected, shortages


def swap_candidate(item, rng=None):
    """Another question of the same type that is not yet in the paper (same difficulty first)."""
    rng = rng or random.Random()
    used = set(item.paper.items.values_list("question_id", flat=True))
    options = list(
        Question.objects.filter(course=item.paper.course, qtype=item.question.qtype).exclude(id__in=used)
    )
    if not options:
        return None
    same = [q for q in options if q.difficulty == item.question.difficulty]
    same_topic = [q for q in same if q.topic_id == item.question.topic_id]
    return rng.choice(same_topic or same or options)
