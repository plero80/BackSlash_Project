from backslash_backend.domain import State, StateGraph


def test_transition_is_stored_in_reverse_without_changing_traversal_status():
    source: State = ("a", 0b01)
    target: State = ("b", 0b11)
    state_graph = StateGraph()

    state_graph.add_transition(source, target)

    assert state_graph.reverse_adj == {target: {source}}
    assert state_graph.visited == set()
    assert state_graph.accepting == set()


def test_same_node_with_different_masks_has_distinct_states_and_predecessors():
    plain = ("a", 0)
    vulnerable = ("b", 1)
    without_match = ("x", 0)
    with_match = ("x", 1)
    state_graph = StateGraph()
    state_graph.visited.update({plain, vulnerable, without_match, with_match})
    state_graph.add_transition(plain, without_match)
    state_graph.add_transition(vulnerable, with_match)
    state_graph.accepting.add(with_match)

    assert len(state_graph.visited) == 4
    assert state_graph.reverse_adj[without_match] == {plain}
    assert state_graph.reverse_adj[with_match] == {vulnerable}
    assert without_match not in state_graph.accepting


def test_transition_to_already_visited_state_keeps_every_predecessor():
    left = ("left", 1)
    right = ("right", 1)
    target = ("merge", 1)
    state_graph = StateGraph()
    state_graph.visited.update({left, right, target})
    state_graph.add_transition(left, target)

    state_graph.add_transition(right, target)

    assert state_graph.reverse_adj[target] == {left, right}
    assert state_graph.visited == {left, right, target}


def test_cycles_self_loops_and_duplicate_transitions_are_preserved_correctly():
    first = ("a", 1)
    second = ("b", 1)
    state_graph = StateGraph()
    state_graph.add_transition(first, second)
    state_graph.add_transition(second, first)
    state_graph.add_transition(first, first)
    state_graph.add_transition(first, second)

    assert state_graph.reverse_adj == {second: {first}, first: {first, second}}


def test_accepting_isolated_state_does_not_require_any_transitions():
    isolated = ("isolated", 0)
    state_graph = StateGraph()
    state_graph.visited.add(isolated)
    state_graph.accepting.add(isolated)

    assert state_graph.visited == {isolated}
    assert state_graph.accepting == {isolated}
    assert state_graph.reverse_adj.get(isolated, set()) == set()


def test_query_instances_have_independent_collections_and_predecessor_sets():
    first = StateGraph()
    second = StateGraph()
    target = ("shared-node", 1)
    first.visited.add(target)
    first.accepting.add(target)
    first.add_transition(("first", 0), target)
    second.add_transition(("second", 0), target)

    assert second.visited == set()
    assert second.accepting == set()
    assert first.reverse_adj[target] == {("first", 0)}
    assert second.reverse_adj[target] == {("second", 0)}
    assert first.reverse_adj[target] is not second.reverse_adj[target]
