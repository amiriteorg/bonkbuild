"""Seeing what a long job is doing, and stopping it."""

import sys
import threading
import time

import pytest

from bonkbuild import doing


def test_without_a_job_nothing_happens():
    doing.say("Drawing it")
    assert doing.look("nobody") == {"text": "", "seconds": 0}
    doing.stop("nobody")


def test_the_command_line_hears_every_step_once():
    heard = []
    with doing.job("a", heard.append):
        for text in ("Reading", "Drawing", "Drawing", "Reading"):
            doing.say(text)
    assert heard == ["Reading", "Drawing", "Reading"]


def test_a_job_says_what_it_is_doing_and_is_gone_afterwards():
    with doing.job("a"):
        doing.say("Drawing it")
        assert doing.look("a")["text"] == "Drawing it" and not doing.look("b")["text"]
        doing.stop("a")
        with pytest.raises(doing.Stopped):
            doing.say("Drawing it again")
    assert not doing.look("a")["text"]


def test_stopping_a_job_ends_the_program_that_answers_for_it():
    pytest.importorskip("pydantic_ai")
    from bonkbuild import models
    from bonkbuild.study import together

    out = []

    def work():
        with doing.job("slow"):
            doing.say("Waiting")
            try:
                wait = lambda: models._ask([sys.executable, "-c", "import time; time.sleep(60)"], "", ".", "It")  # noqa: E731
                together([wait, wait, wait])  # it looks several things up at the same time
            except doing.Stopped as e:
                out.append(e)

    t, start = threading.Thread(target=work), time.monotonic()
    t.start()
    while not ((j := doing._jobs.get("slow")) and len(j.programs) == 3) and time.monotonic() - start < 10:
        time.sleep(0.02)
    doing.stop("slow")
    t.join(20)
    assert out and time.monotonic() - start < 20


def test_a_program_still_answers():
    from bonkbuild import models

    r = models._ask([sys.executable, "-c", "print(input()[::-1])"], "knob\n", ".", "It")
    assert r.returncode == 0 and r.stdout.strip() == "bonk"
