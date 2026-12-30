from app.services.memory_service import cosine_similarity, lexical_similarity, _heuristic_extract


def test_cosine_similarity_identical_vectors():
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == 1.0


def test_cosine_similarity_orthogonal_vectors():
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == 0.0


def test_cosine_similarity_missing_vectors():
    assert cosine_similarity(None, [1.0, 0.0]) == 0.0


def test_lexical_similarity_detects_overlap():
    assert lexical_similarity("I enjoy concise explanations", "concise explanations are useful") > 0


def test_heuristic_extract_only_explicit_memory_instruction():
    extracted = _heuristic_extract("Remember that I prefer concise explanations.")
    assert len(extracted) == 1
    assert extracted[0]["content"] == "I prefer concise explanations"
    assert _heuristic_extract("What is semantic retrieval?") == []
