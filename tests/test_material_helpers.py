"""Unit tests for material artifact helpers."""
from services.material_service import MaterialService
from services.quiz_service import QuizService


def test_strip_duplicate_option_prefix():
    options = QuizService._normalize_options([
        {"id": "A", "text": "A. To avoid conflict"},
        {"id": "B", "text": "B. Shared meaning and agreement"},
    ])
    assert options[0]["text"] == "To avoid conflict"
    assert options[1]["text"] == "Shared meaning and agreement"


def test_mcq_correct_answer_spreads_across_letters():
    letters = []
    for i in range(12):
        q = QuizService._normalize_question({
            "question": f"What is concept number {i} in this chapter?",
            "options": [
                {"id": "A", "text": "The accurate definition from the material"},
                {"id": "B", "text": "A common misconception"},
                {"id": "C", "text": "An unrelated detail"},
                {"id": "D", "text": "An edge case only"},
            ],
            "correct_answer": "A",
        }, i, "medium")
        assert q
        letters.append(q["correct_answer"])
    assert len(set(letters)) >= 3
    assert letters.count("A") <= 6


def test_resolve_mcq_correct_from_answer_text():
    options = [
        {"id": "A", "text": "Reinforce existing beliefs and move them to action."},
        {"id": "B", "text": "Capture attention and spark interest."},
        {"id": "C", "text": "Build credibility and gently persuade."},
        {"id": "D", "text": "Reduce hostility and find common ground."},
    ]
    assert QuizService.resolve_mcq_correct_answer(options, "Reduce hostility and find common ground.") == "D"
    assert QuizService.resolve_mcq_correct_answer(options, "R") == "A"


def test_youtube_embed_url():
    embed = MaterialService.youtube_embed_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert "youtube.com/embed/dQw4w9WgXcQ" in embed


def test_bilibili_embed_url():
    url = "https://www.bilibili.com/video/BV1xx411c7mD"
    embed = MaterialService.bilibili_embed_url(url)
    assert "player.bilibili.com" in embed
    assert "BV1xx411c7mD" in embed


def test_fill_blank_heuristic_from_material_text():
    text = (
        "操作系统负责进程调度与内存管理。"
        "其中「虚拟内存」允许程序使用超过物理内存的地址空间。"
    )
    items = MaterialService._fill_blank_from_text_heuristic(text)
    assert items
    assert any("___" in i["question"] for i in items)
    assert not any("key term for" in i["question"].lower() for i in items)


def test_rejects_low_quality_fill_blank():
    assert MaterialService._is_low_quality_fill_blank("The key term for section 1 (section 1) is ___.")
    assert MaterialService._is_low_quality_fill_blank("COMM 3590 ___ and Professional Communication")
    assert not MaterialService._is_low_quality_fill_blank("操作系统使用 ___ 实现地址转换。")


def test_dedupe_fill_blank_items():
    items = [
        {"id": "fb1", "question": "操作系统使用 ___ 实现地址转换。", "answers": ["虚拟内存"]},
        {"id": "fb2", "question": "操作系统使用 ___ 实现地址转换。", "answers": ["虚拟内存"]},
        {"id": "fb3", "question": "在多道程序设计中，进程调度由 ___ 负责完成资源分配。", "answers": ["操作系统"]},
    ]
    deduped = MaterialService._dedupe_fill_blank_items(items)
    assert len(deduped) == 2
    assert deduped[0]["id"] == "fb1"
    assert deduped[1]["id"] == "fb2"


def test_meaningful_video_title():
    assert MaterialService._is_meaningful_video_title("《商务沟通与谈判》—浙江工商大学")
    assert not MaterialService._is_meaningful_video_title("BV1xx411c7mD")
    assert not MaterialService._is_meaningful_video_title("!!!@@@###")


def test_rejects_low_quality_mcq():
    bad = QuizService._normalize_question({
        "question": "The ___________ is the total market value of a firm minus its book value of debt and cash.",
        "options": [
            {"id": "A", "text": "A"},
            {"id": "B", "text": "B"},
            {"id": "C", "text": "Option C"},
            {"id": "D", "text": "Option D"},
        ],
        "correct_answer": "A",
    }, 0, "medium")
    assert bad is None

    good = QuizService._normalize_question({
        "question": "What is enterprise value in corporate finance?",
        "options": [
            {"id": "A", "text": "Market cap plus net debt"},
            {"id": "B", "text": "Book value of assets"},
            {"id": "C", "text": "Total revenue minus expenses"},
            {"id": "D", "text": "Cash flow from operations"},
        ],
        "correct_answer": "A",
    }, 0, "medium")
    assert good is not None
    correct = good["correct_answer"]
    correct_text = next(o["text"] for o in good["options"] if o["id"] == correct)
    assert correct_text == "Market cap plus net debt"


def test_knowledge_heuristic_splits_text():
    text = "第一章 绪论\n\n进程是程序的执行实例。\n\n线程共享进程的地址空间。"
    doc = MaterialService._knowledge_from_text_heuristic(text, "notes.txt")
    assert doc["sections"]
    assert any(doc["sections"][0]["points"])
