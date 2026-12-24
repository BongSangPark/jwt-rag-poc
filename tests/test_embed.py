from embed import embed_passages, embed_query


def test_korean_query_is_closer_to_related_passage():
    query = embed_query("연차 휴가는 며칠이야?")
    related, unrelated = embed_passages(
        ["1년 이상 근속자는 연 15일의 연차를 받는다.", "시리즈 C 투자 목표 금액은 300억 원이다."]
    )
    assert len(query) == 384
    assert sum(a * b for a, b in zip(query, related)) > sum(a * b for a, b in zip(query, unrelated))
