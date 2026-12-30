from __future__ import annotations

import random

import pytest

from app.services.chunking import MAX, TARGET, TINY, estimate_tokens, split_markdown


def _bodies(text: str) -> list[str]:
    return [text[c.start : c.end].strip() for c in split_markdown(text)]


def _sentence(i: int, size: int = 40) -> str:
    return f"第{i}句" + "内容" * ((size - 6) // 2) + "。"


def test_short_notes_stay_whole():
    assert split_markdown("") == split_markdown(" \n\n ") == []
    assert _bodies("一\n\n二\n\n# 标题\n\n三") == ["一\n\n二\n\n# 标题\n\n三"]


def test_one_word_paragraphs_join_their_neighbours():
    text = "\n\n".join(["好"] * 30 + [_sentence(i) for i in range(30)] + ["完"])
    sizes = [estimate_tokens(body) for body in _bodies(text)]
    assert min(sizes) > TARGET / 2 and max(sizes) <= MAX


def test_long_paragraph_is_cut_between_sentences_and_evenly():
    text = "".join(_sentence(i) for i in range(17))
    bodies = _bodies(text)
    assert len(bodies) == 2
    assert all(body.endswith("。") for body in bodies)
    # Not one full chunk plus a stump.
    small, large = sorted(estimate_tokens(body) for body in bodies)
    assert small > large * 0.8
    # The sentence before the cut is repeated for context.
    assert split_markdown(text)[1].lead == bodies[0].split("。")[-2] + "。"


@pytest.mark.parametrize(
    "tricky",
    ["Version 3.14 is out.", "See https://a.example/x?y=1.2 now.", "Ask Dr. Smith, e.g. today.",
     "他说：“真的吗？”然后笑了。", "等等……好吧！"],
)
def test_sentences_are_not_torn_apart(tricky):
    filler = "Plain words fill this up to a sensible length for the test. "
    text = "".join(f"{filler * 3}{tricky} " for _ in range(24))
    bodies = _bodies(text)
    assert len(bodies) > 1
    for body in bodies:
        assert body.endswith((filler.strip(), tricky, "？”", "……"))
        assert not body.startswith(("14", "2 ", "Smith", "g.", "”", "y="))


def test_sections_decide_the_cuts_and_give_context():
    section = "".join(_sentence(i) for i in range(8))
    text = f"# 总览\n\n## 甲\n\n{section}\n\n## 乙\n\n### 细节\n\n{section}\n\n## 丙\n\n短。\n"
    chunks = split_markdown(text)
    bodies = _bodies(text)
    assert [body.split("\n")[0] for body in bodies] == ["# 总览", "## 乙"]
    # A tiny last section joins the one before it instead of standing alone.
    assert bodies[1].endswith("短。")
    assert chunks[1].headings == ("总览",)

    # A cut inside a section still tells which section it is.
    long = f"# 总览\n\n## 甲\n\n{section * 3}"
    assert split_markdown(long)[-1].headings == ("总览", "甲")


def test_code_and_tables_stay_whole_or_repeat_their_head():
    code = "```python\n" + "x = 1  # 注释。不要切\n" * 20 + "```"
    text = f"{_sentence(1) * 8}\n\n{code}\n\n{_sentence(2) * 8}"
    assert sum(code in body for body in _bodies(text)) == 1

    head = "| 名称 | 说明 |\n| --- | --- |"
    table = head + "".join(f"\n| 第{i}行 | {'说明' * 10} |" for i in range(60))
    chunks = split_markdown(table)
    assert len(chunks) > 1
    assert all(chunk.lead == head for chunk in chunks[1:])
    assert all(table[c.start : c.end].startswith("| 第") for c in chunks[1:])


def test_nested_items_keep_their_parent():
    text = "".join(
        f"- 主题{i}\n" + "".join(f"  - {_sentence(j, 60)}\n" for j in range(12)) for i in range(3)
    )
    for chunk in split_markdown(text)[1:]:
        assert chunk.lead.startswith("- 主题") or text[chunk.start :].startswith("- 主题")


def test_every_character_is_covered_once_and_sizes_hold():
    parts = [
        "# 标题\n", "## Heading\n\n", "**小结**\n", "好\n\n", "- 项目\n", "  - 子项 text here\n",
        "---\n", "```\ncode\n```\n", "| a | b |\n", _sentence(1), "One. Two! Three? ", "\n\n",
        "无标点" * 300, "word " * 500, _sentence(2, 200) + "\n", "```\nnot closed\n",
    ]
    rng = random.Random(7)
    for _ in range(150):
        text = "".join(rng.choices(parts, k=rng.randint(1, 60)))
        chunks = split_markdown(text)
        assert chunks == split_markdown(text)
        covered = 0
        for chunk in chunks:
            assert not text[covered : chunk.start].strip(" \t\n-"), "text between chunks is lost"
            assert covered <= chunk.start < chunk.end
            # Joining units adds up rounded sizes, so a little less is possible, never more.
            assert estimate_tokens(text[chunk.start : chunk.end]) <= MAX + TINY
            covered = chunk.end
        assert not text[covered:].strip(" \t\n-")
