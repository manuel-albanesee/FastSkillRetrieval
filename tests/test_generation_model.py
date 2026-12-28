"""Exhaustive model of generation publication: staging -> validated -> active -> retired.

Two writers and two readers, every interleaving, a writer may be killed between any two steps.
Abstractions: a generation is complete or not; publication is "read the pointer, then replace it" as
in ``index_generations._activate``; a reader reads the pointer, then the index, then the
definitions.
The grace period is the assumption that a retired generation expires only when no reader holds it.
Limits: one publication per writer, one read event per reader, no time beyond that expiry. It checks
the protocol, not the filesystem: each counterexample names the test in test_index_generations.py
that exercises the guard it removes on real files.
"""

from collections import deque
from typing import NamedTuple

import pytest
import test_index_generations as filesystem

FIRST = "g0"


class Generation(NamedTuple):
    name: str
    state: str  # staging | built | validated | active | previous | retired | expired
    broken: bool = False  # incomplete on disk, whatever the protocol believes


class Writer(NamedTuple):
    step: str = "idle"  # idle -> locked -> built -> checked -> read -> switched -> done
    seen: tuple = ()  # pointer read just before replacing it


class Reader(NamedTuple):
    step: str = "start"  # start -> resolved -> indexed -> done
    pinned: str = ""
    index: str = ""


class World(NamedTuple):
    disk: tuple = (Generation(FIRST, "active"),)
    pointer: tuple = (FIRST, "", ())  # active, previous, retired
    lock: int = -1
    writers: tuple = (Writer(), Writer())
    readers: tuple = (Reader(), Reader())


def _set(items: tuple, index: int, value) -> tuple:
    return items[:index] + (value,) + items[index + 1 :]


def _state(world, name):
    return next((g.state for g in world.disk if g.name == name), None)


def _mark(world, name, state):
    disk = tuple(g._replace(state=state) if g.name == name else g for g in world.disk)
    return world._replace(disk=disk)


def _spoil(world, name):
    disk = tuple(g._replace(broken=True) if g.name == name else g for g in world.disk)
    return world._replace(disk=disk)


def _collect(world, grace):
    """Remove whatever the pointer does not protect, unfinished directories included."""
    active, previous, retired = world.pointer
    keep = {active, previous}
    if grace:
        keep |= {name for name in retired if _state(world, name) != "expired"}
    return world._replace(disk=tuple(g for g in world.disk if g.name in keep))


def writer_moves(world, number, rules):
    writer, mine = world.writers[number], f"g{number + 1}"

    def step(after, **changes):
        return after._replace(writers=_set(after.writers, number, writer._replace(**changes)))

    def release(after):
        return after._replace(lock=-1) if after.lock == number else after

    if writer.step in ("locked", "built", "checked", "read", "switched"):
        yield f"w{number} is killed", step(release(world), step="done")
    if writer.step == "idle" and (world.lock == -1 or not rules["lock"]):
        after = _collect(world, rules["grace"])
        after = after._replace(disk=after.disk + (Generation(mine, "staging"),))
        yield (
            f"w{number} locks, cleans and stages",
            step(after._replace(lock=number if rules["lock"] else -1), step="locked"),
        )
    elif writer.step == "locked":
        built = _mark(world, mine, "built")
        yield f"w{number} builds", step(built, step="built")
        yield f"w{number} builds a broken index", step(_spoil(built, mine), step="built")
    elif writer.step == "built":
        if rules["validate"] and any(g.name == mine and g.broken for g in world.disk):
            yield f"w{number} rejects its build", step(release(world), step="done")
        else:
            yield f"w{number} validates", step(_mark(world, mine, "validated"), step="checked")
    elif writer.step == "checked":
        yield f"w{number} reads the pointer", step(world, step="read", seen=world.pointer)
    elif writer.step == "read":
        active, _, retired = writer.seen
        retired = tuple(sorted({*retired, active} - {mine}))
        after = _mark(world, mine, "active") if _state(world, mine) else world
        after = _mark(after, active, "previous")
        for name in retired:
            if name != active and _state(after, name) == "previous":
                after = _mark(after, name, "retired")
        yield (
            f"w{number} replaces the pointer",
            step(after._replace(pointer=(mine, active, retired)), step="switched"),
        )
    elif writer.step == "switched":
        yield (
            f"w{number} cleans and unlocks",
            step(release(_collect(world, rules["grace"])), step="done"),
        )


def reader_moves(world, number, rules):
    reader = world.readers[number]

    def step(after, **changes):
        return after._replace(readers=_set(after.readers, number, reader._replace(**changes)))

    if reader.step == "start":
        yield f"r{number} resolves", step(world, step="resolved", pinned=world.pointer[0])
    elif reader.step == "resolved":
        yield f"r{number} reads the index", step(world, step="indexed", index=reader.pinned)
    elif reader.step == "indexed":
        source = reader.pinned if rules["pin"] else world.pointer[0]
        yield (
            f"r{number} reads the definitions",
            step(world, step="done", index=reader.index + ">" + source),
        )


def moves(world, rules):
    for number in range(2):
        yield from writer_moves(world, number, rules)
        yield from reader_moves(world, number, rules)
    held = {r.pinned for r in world.readers if r.step in ("resolved", "indexed")}
    for generation in world.disk:
        if generation.state == "retired" and generation.name not in held:
            yield (
                f"{generation.name} outlives the grace period",
                _mark(world, generation.name, "expired"),
            )


def violation(world):
    state = _state(world, world.pointer[0])
    if state != "active":
        return f"the pointer selects a {state or 'removed'} generation"
    if any(g.broken and g.name == world.pointer[0] for g in world.disk):
        return "an unvalidated generation was published"
    for reader in world.readers:
        if reader.step in ("resolved", "indexed") and _state(world, reader.pinned) is None:
            return "a generation in use was removed"
        if reader.step == "done":
            index, source = reader.index.split(">")
            if index != source:
                return "a reader mixed two generations"
    return None


def explore(**disabled):
    """Shortest trace to a violated invariant, or None; and the number of states visited."""
    rules = {"lock": True, "grace": True, "validate": True, "pin": True, **disabled}
    start = World()
    queue, traces = deque([start]), {start: ()}
    while queue:
        world = queue.popleft()
        for label, after in moves(world, rules):
            if after in traces:
                continue
            traces[after] = traces[world] + (label,)
            problem = violation(after)
            if problem:
                return (problem, traces[after]), len(traces)
            queue.append(after)
    return None, len(traces)


def test_the_protocol_has_no_violating_interleaving():
    found, states = explore()
    assert found is None, found
    assert states > 1000


COUNTEREXAMPLES = {
    # guard removed -> (filesystem tests that exercise it)
    "lock": (
        "test_second_writer_waits_a_bounded_time_and_a_dead_one_frees_the_lock",
        "test_two_concurrent_writers_publish_one_after_the_other",
    ),
    "grace": ("test_only_generations_retired_past_the_grace_period_are_removed",),
    "validate": ("test_a_generation_that_does_not_validate_is_never_published",),
    "pin": (
        "test_concurrent_readers_never_mix_two_versions",
        "test_hook_reads_one_whole_generation_while_the_next_is_built",
    ),
}


@pytest.mark.parametrize("guard", COUNTEREXAMPLES)
def test_removing_a_guard_yields_a_counterexample(guard):
    found, _ = explore(**{guard: False})
    assert found, f"the model does not need {guard}"
    print(guard, found[0], " / ".join(found[1]), sep=": ")
    for name in COUNTEREXAMPLES[guard]:
        assert callable(getattr(filesystem, name))
