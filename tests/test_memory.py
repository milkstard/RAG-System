from rag.memory import MAX_CHARS, Message, standalone_question


class Recorder:
    model = "recorder"

    def __init__(self, reply="rewritten question"):
        self.reply = reply
        self.calls = []

    def chat(self, messages, think=None):
        self.calls.append((messages, think))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


HISTORY = [
    Message(role="user", content="What is the median shortfall?"),
    Message(role="assistant", content="About $213 [2]."),
]


def test_first_question_skips_the_model():
    llm = Recorder()
    assert standalone_question("And per hour?", [], llm) == "And per hour?"
    assert llm.calls == []


def test_follow_up_is_rewritten_using_history():
    llm = Recorder("  What is the median shortfall per hour?\n")
    result = standalone_question("And per hour?", HISTORY, llm)
    assert result == "What is the median shortfall per hour?"
    [(messages, think)] = llm.calls
    assert think is False
    prompt = messages[-1]["content"]
    assert "User: What is the median shortfall?" in prompt
    assert "Assistant: About $213 [2]." in prompt
    assert prompt.endswith("Last question: And per hour?")


def test_long_history_is_trimmed():
    llm = Recorder()
    history = [Message(role="user", content=f"q{i} " + "x" * 5000) for i in range(10)]
    standalone_question("why?", history, llm)
    prompt = llm.calls[0][0][-1]["content"]
    assert "q3 " not in prompt and "q4 " in prompt
    assert "x" * MAX_CHARS not in prompt


def test_falls_back_to_the_original_question():
    for reply in ("   ", ConnectionError("down")):
        assert standalone_question("why?", HISTORY, Recorder(reply)) == "why?"
