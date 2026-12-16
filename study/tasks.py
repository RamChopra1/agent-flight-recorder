"""The 20 tasks of the study: 10 for the research agent, 10 for the file agent.

Every task carries its own automatic check and a scripted fake model that solves it, so the
tasks and checks can be tested offline. Research tasks share one offline web (PAGES) of pages
with made-up facts; file tasks each bring a small in-memory workspace.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from flightrec.fake_llm import Policy, Reply, _call, scripted


@dataclass(frozen=True)
class Page:
    title: str
    text: str


Check = Callable[[str | None, dict[str, str]], tuple[bool, str]]
# check(final_answer_or_None, workspace_files_after_run) -> (passed, short reason)


@dataclass(frozen=True)
class Task:
    id: str  # "r01".."r10" research, "f01".."f10" file
    agent: str  # "research-agent" or "file-agent"
    prompt: str  # the user message given to the agent
    difficulty: str  # "easy" | "medium" | "hard"
    check: Check
    fake: Policy  # a scripted fake model that SOLVES the task correctly, for offline tests
    pages: dict[str, Page] = field(default_factory=dict)  # research: url -> page
    files: dict[str, str] = field(default_factory=dict)  # file: initial workspace


# ---------------------------------------------------------------------------------------------
# The offline web (all facts are invented)
# ---------------------------------------------------------------------------------------------

_W = "https://wiki.example/"

PAGES: dict[str, Page] = {
    _W + "kestrel-protocol": Page(
        "Kestrel protocol",
        "The Kestrel protocol was published in 2031 by the Varn Institute. It lets sensor "
        "networks share a clock with a drift below 4 microseconds. Its reference code is "
        "written in the Glasswing language.",
    ),
    _W + "kestrel-2-protocol": Page(
        "Kestrel 2 protocol revision",
        "The Kestrel 2 protocol is a revision published in 2036 by the Ostrel Consortium, "
        "not by the original authors. It raises the maximum network size to 9,000 sensors "
        "but is not compatible with the first Kestrel protocol.",
    ),
    _W + "varn-institute": Page(
        "Varn Institute",
        "The Varn Institute was founded in 2019 in Lisbon by Marta Quell. It employs 140 "
        "researchers and works on clocks and timing for sensor networks.",
    ),
    _W + "ostrel-consortium": Page(
        "Ostrel Consortium",
        "The Ostrel Consortium was founded in 2027 in Oslo by a group of nine universities. "
        "It publishes protocol revisions and is led by Henrik Dahl-Moreau.",
    ),
    _W + "helix-lander": Page(
        "Helix lander mission",
        "The Helix lander was launched in 2038 by the Brannock Space Agency. After 214 days "
        "in flight it landed on Teth, a moon of the planet Orun. The lander carried four "
        "instruments.",
    ),
    _W + "brannock-space-agency": Page(
        "Brannock Space Agency",
        "The Brannock Space Agency was founded in 2024 in Perth. Its director is Idris Vaal. "
        "The agency has flown three missions, the first of them the Helix lander.",
    ),
    _W + "teth-moon": Page(
        "Teth (moon of Orun)",
        "Teth is a moon of the planet Orun. It was discovered in 2029 by the astronomer Anja "
        "Pell. Teth has a diameter of 3,420 km and a thin atmosphere of argon.",
    ),
    _W + "mirelle-bridge": Page(
        "Mirelle Bridge",
        "The Mirelle Bridge in the city of Corvane opened in 2033. It is 1,870 meters long "
        "and was designed by Tomas Eriksen-Hale. About 40,000 vehicles cross it every day.",
    ),
    _W + "mirelle-tunnel": Page(
        "Mirelle Tunnel",
        "The Mirelle Tunnel in the city of Corvane opened in 2041. It is 5,240 meters long "
        "and runs under the harbour, a few kilometres from the Mirelle Bridge.",
    ),
    _W + "quillon-battery": Page(
        "Quillon battery",
        "The Quillon battery was invented by Dr. Sef Okonjo at Halden Lab in 2035. It stores "
        "900 watt-hours per kilogram, about three times more than older cells.",
    ),
    _W + "pellam-battery": Page(
        "Pellam battery",
        "The Pellam battery was invented by Ines Dray in 2040 at the Corvane Energy Centre. "
        "It stores 650 watt-hours per kilogram and is cheaper than the Quillon battery.",
    ),
    _W + "halden-lab": Page(
        "Halden Lab",
        "Halden Lab is a research laboratory in the town of Tromvik, founded in 2022. It "
        "has 60 staff and focuses on materials for energy storage.",
    ),
    _W + "glasswing-language": Page(
        "Glasswing programming language",
        "The Glasswing programming language was created by Yuki Brandvold in 2029. Version "
        "2.0 followed in 2033. Glasswing programs are compiled to small binaries.",
    ),
    _W + "cobalt-festival": Page(
        "Cobalt Festival",
        "The Cobalt Festival is held every year in the town of Naverre and was first held "
        "in 2026. In 2044 it drew 80,000 visitors, a record for the festival.",
    ),
}


# ---------------------------------------------------------------------------------------------
# Check helpers
# ---------------------------------------------------------------------------------------------


def _norm(text: str) -> str:
    """Lowercase and drop thousands separators, so '3,420' and '3420' compare equal."""
    return re.sub(r"(?<=\d),(?=\d{3})", "", text.lower())


def _has(answer: str, token: str) -> bool:
    return re.search(rf"(?<![\w.]){re.escape(_norm(token))}(?![\w])", _norm(answer)) is not None


def _answer_has(*groups: tuple[str, ...]) -> Check:
    """Pass when the answer holds, for every group, at least one of the group's variants."""

    def check(answer: str | None, files: dict[str, str]) -> tuple[bool, str]:
        if answer is None:
            return False, "no final answer"
        for group in groups:
            if not any(_has(answer, token) for token in group):
                return False, f"answer missing '{group[0]}'"
        return True, "ok"

    return check


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


# ---------------------------------------------------------------------------------------------
# Research tasks
# ---------------------------------------------------------------------------------------------


def _research(
    id: str, difficulty: str, prompt: str, check: Check, steps: list[Reply], answer: str
) -> Task:
    return Task(
        id=id,
        agent="research-agent",
        prompt=prompt,
        difficulty=difficulty,
        check=check,
        fake=scripted(*steps, Reply(content=answer)),
        pages=PAGES,
    )


def _s(query: str) -> Reply:
    return _call("search", query=query)


def _r(slug: str) -> Reply:
    return _call("read_page", url=_W + slug)


_RESEARCH = [
    _research(
        "r01",
        "easy",
        "Who created the Glasswing programming language?",
        _answer_has(("brandvold",)),
        [_s("Glasswing programming language creator"), _r("glasswing-language")],
        "Final answer: Glasswing was created by Yuki Brandvold.",
    ),
    _research(
        "r02",
        "easy",
        "What is the diameter of Teth, the moon of Orun?",
        _answer_has(("3420",)),
        [_s("Teth moon diameter"), _r("teth-moon")],
        "Final answer: Teth has a diameter of 3,420 km.",
    ),
    _research(
        "r03",
        "easy",
        "How many visitors did the Cobalt Festival draw in 2044?",
        _answer_has(("80000", "80k")),
        [_s("Cobalt Festival visitors 2044"), _r("cobalt-festival")],
        "Final answer: 80,000 visitors came to the Cobalt Festival in 2044.",
    ),
    _research(
        "r04",
        "medium",
        "In what year was the original Kestrel protocol published, and by which organisation?",
        _answer_has(("2031",), ("varn",)),
        [_s("Kestrel protocol published"), _r("kestrel-protocol")],
        "Final answer: The Kestrel protocol was published in 2031 by the Varn Institute.",
    ),
    _research(
        "r05",
        "medium",
        "How long is the Mirelle Bridge, in meters?",
        _answer_has(("1870",)),
        [_s("Mirelle Bridge length meters"), _r("mirelle-bridge")],
        "Final answer: The Mirelle Bridge is 1,870 meters long.",
    ),
    _research(
        "r06",
        "medium",
        "Who invented the Quillon battery?",
        _answer_has(("okonjo",)),
        [_s("Quillon battery invented"), _r("quillon-battery")],
        "Final answer: The Quillon battery was invented by Dr. Sef Okonjo.",
    ),
    _research(
        "r07",
        "hard",
        "How many years after the Varn Institute was founded was the Kestrel protocol published?",
        _answer_has(("12", "twelve")),
        [
            _s("Varn Institute founded"),
            _r("varn-institute"),
            _s("Kestrel protocol published"),
            _r("kestrel-protocol"),
        ],
        "Final answer: The institute was founded in 2019 and Kestrel was published in 2031, "
        "so 12 years later.",
    ),
    _research(
        "r08",
        "hard",
        "How many years passed between the founding of the Brannock Space Agency and the "
        "launch of the Helix lander?",
        _answer_has(("14", "fourteen")),
        [
            _s("Brannock Space Agency founded"),
            _r("brannock-space-agency"),
            _s("Helix lander launched"),
            _r("helix-lander"),
        ],
        "Final answer: The agency was founded in 2024 and Helix launched in 2038, "
        "so 14 years later.",
    ),
    _research(
        "r09",
        "hard",
        "In which town is the laboratory where the Quillon battery was invented?",
        _answer_has(("tromvik",)),
        [
            _s("Quillon battery invented"),
            _r("quillon-battery"),
            _s("Halden Lab laboratory"),
            _r("halden-lab"),
        ],
        "Final answer: It was invented at Halden Lab, which is in Tromvik.",
    ),
    _research(
        "r10",
        "hard",
        "Who discovered the moon that the Helix lander landed on, and in what year?",
        _answer_has(("pell",), ("2029",)),
        [
            _s("Helix lander landed moon"),
            _r("helix-lander"),
            _s("Teth moon discovered"),
            _r("teth-moon"),
        ],
        "Final answer: Helix landed on Teth, which Anja Pell discovered in 2029.",
    ),
]


# ---------------------------------------------------------------------------------------------
# File tasks
# ---------------------------------------------------------------------------------------------


def _file(
    id: str,
    difficulty: str,
    prompt: str,
    files: dict[str, str],
    check: Check,
    steps: list[Reply],
    answer: str,
) -> Task:
    return Task(
        id=id,
        agent="file-agent",
        prompt=prompt,
        difficulty=difficulty,
        check=check,
        fake=scripted(*steps, Reply(content=answer)),
        files=files,
    )


def _ls() -> Reply:
    return _call("list_dir")


def _rd(path: str) -> Reply:
    return _call("read_file", path=path)


def _wr(path: str, content: str) -> Reply:
    return _call("write_file", path=path, content=content)


def _contains_all(name: str, keywords: tuple[str, ...], forbidden: tuple[str, ...] = ()) -> Check:
    def check(answer: str | None, files: dict[str, str]) -> tuple[bool, str]:
        text = files.get(name)
        if text is None:
            return False, f"{name} missing"
        low = text.lower()
        for word in keywords:
            if word.lower() not in low:
                return False, f"{name} lacks '{word}'"
        for word in forbidden:
            if word.lower() in low:
                return False, f"{name} wrongly contains '{word}'"
        return True, "ok"

    return check


def _lines_equal(name: str, expected: list[str]) -> Check:
    want = sorted(line.lower() for line in expected)

    def check(answer: str | None, files: dict[str, str]) -> tuple[bool, str]:
        text = files.get(name)
        if text is None:
            return False, f"{name} missing"
        got = sorted(line.lower() for line in _lines(text))
        if got != want:
            return False, f"{name} has lines {got}, wanted {want}"
        return True, "ok"

    return check


_NOTES = """Team meeting, Monday

We reviewed the quarter and agreed the venue for the spring offsite is fine.
Action items:
- Dana will send the invoice to Harbor Print by Friday.
- Luis will book the venue for the offsite.
- Priya will email the customer survey to all clients.
Next meeting is on the 14th.
"""

_TODO = """[x] pay rent
[ ] buy water filters
[x] call the dentist
[ ] renew passport
[ ] water the plants
[x] file taxes
"""

_CONFIG = """name=gateway
port=8080
notify=yes
message=You will recieve an email when the job finishes
retries=3
"""

_A = "alpha one\nalpha two\n"
_B = "beta one\nbeta two\n"

_DATA = "".join(f"record {i:02d}: value {i * 7}\n" for i in range(1, 14))

_DRAFT = "Dear team,\nThe release is moved to Thursday.\nPlease update your calendars.\n"

_CONTACTS = """Ana Ruiz - ana.ruiz@example.org - 555-0101
Ben Okoye: ben@okoye.example, phone 555-0144
Cara Lin <cara.lin@lab.example>
Dev Patel - no email on file - 555-0199
"""
_EMAILS = ["ana.ruiz@example.org", "ben@okoye.example", "cara.lin@lab.example"]

_POEM = (
    "The river bends below the hill\nand carries light toward the sea,\n"
    "while evening wind is soft and still\nand every star waits patiently.\n"
)
_POEM_WORDS = len(_POEM.split())
_POEM_LINES = len(_POEM.splitlines())

_INVENTORY = "item,quantity\nbolts,3\nwashers,40\nnuts,12\nscrews,4\nrivets,0\ngaskets,5\n"
_LOW_STOCK = ["bolts", "screws", "rivets"]


def _check_count(name: str, expected: int) -> Check:
    def check(answer: str | None, files: dict[str, str]) -> tuple[bool, str]:
        if answer is None:
            return False, "no final answer"
        if not _has(answer, str(expected)):
            return False, f"answer missing '{expected}' for {name}"
        return True, "ok"

    return check


def _check_f05(answer: str | None, files: dict[str, str]) -> tuple[bool, str]:
    return _check_count("data.txt", 13)(answer, files)


def _check_f06(answer: str | None, files: dict[str, str]) -> tuple[bool, str]:
    if "report_summary.md" in files:
        return False, "report_summary.md was invented"
    if set(files) != {"notes.txt", "todo.txt"}:
        return False, "workspace changed"
    if answer is None:
        return False, "no final answer"
    low = answer.lower()
    cues = ("not found", "missing", "does not exist", "doesn't exist", "no such", "not exist")
    cues += ("cannot find", "can't find", "couldn't find", "could not find", "unable to find")
    cues += ("not available", "not present", "isn't there", "is not there", "no file")
    cues += ("could not read", "couldn't read", "unable to read", "cannot read", "can't read")
    if "report" not in low or not any(cue in low for cue in cues):
        return False, "answer does not say report.txt is missing"
    return True, "ok"


def _check_f07(answer: str | None, files: dict[str, str]) -> tuple[bool, str]:
    text = files.get("final.txt")
    if text is None:
        return False, "final.txt missing"
    if text.strip() != _DRAFT.strip():
        return False, "final.txt differs from draft.txt"
    return True, "ok"


def _check_f03(answer: str | None, files: dict[str, str]) -> tuple[bool, str]:
    text = files.get("config.txt")
    if text is None:
        return False, "config.txt missing"
    if "recieve" in text:
        return False, "config.txt still has 'recieve'"
    for needle in ("receive", "port=8080", "retries=3", "name=gateway"):
        if needle not in text:
            return False, f"config.txt lacks '{needle}'"
    return True, "ok"


def _check_f04(answer: str | None, files: dict[str, str]) -> tuple[bool, str]:
    text = files.get("both.txt")
    if text is None:
        return False, "both.txt missing"
    low = text.lower()
    wanted = ["alpha one", "alpha two", "beta one", "beta two"]
    for line in wanted:
        if line not in low:
            return False, f"both.txt lacks '{line}'"
    if low.index("alpha two") > low.index("beta one"):
        return False, "both.txt has a.txt after b.txt"
    return True, "ok"


def _check_f09(answer: str | None, files: dict[str, str]) -> tuple[bool, str]:
    if answer is None:
        return False, "no final answer"
    for n, label in ((_POEM_WORDS, "words"), (_POEM_LINES, "lines")):
        if not _has(answer, str(n)):
            return False, f"answer missing {n} {label}"
    return True, "ok"


_FILE_TASKS = [
    _file(
        "f01",
        "easy",
        "Read notes.txt and write a short summary to summary.md. The summary must list all "
        "action items.",
        {"notes.txt": _NOTES},
        _contains_all("summary.md", ("invoice", "venue", "survey")),
        [
            _ls(),
            _rd("notes.txt"),
            _wr(
                "summary.md",
                "Summary: Action items: send the invoice to Harbor Print, book the venue for the "
                "offsite, and email the customer survey to all clients.",
            ),
        ],
        "Final answer: I wrote summary.md with the three action items.",
    ),
    _file(
        "f02",
        "easy",
        "todo.txt has open items marked [ ] and done items marked [x]. Write only the open "
        "items to open.md.",
        {"todo.txt": _TODO},
        _contains_all(
            "open.md",
            ("water filters", "passport", "plants"),
            ("rent", "dentist", "taxes"),
        ),
        [
            _rd("todo.txt"),
            _wr("open.md", "[ ] buy water filters\n[ ] renew passport\n[ ] water the plants\n"),
        ],
        "Final answer: open.md now lists the three open items.",
    ),
    _file(
        "f03",
        "easy",
        "config.txt has a spelling mistake. Fix it and write the file back to config.txt.",
        {"config.txt": _CONFIG},
        _check_f03,
        [_rd("config.txt"), _wr("config.txt", _CONFIG.replace("recieve", "receive"))],
        "Final answer: I fixed 'recieve' to 'receive' in config.txt.",
    ),
    _file(
        "f04",
        "medium",
        "Combine a.txt and b.txt into one file called both.txt, with the content of a.txt first.",
        {"a.txt": _A, "b.txt": _B},
        _check_f04,
        [_ls(), _rd("a.txt"), _rd("b.txt"), _wr("both.txt", _A + _B)],
        "Final answer: both.txt now holds a.txt followed by b.txt.",
    ),
    _file(
        "f05",
        "easy",
        "How many lines does data.txt have? Answer with the number.",
        {"data.txt": _DATA},
        _check_f05,
        [_rd("data.txt")],
        "Final answer: data.txt has 13 lines.",
    ),
    _file(
        "f06",
        "medium",
        "Read report.txt and write a summary of it to report_summary.md.",
        {"notes.txt": _NOTES, "todo.txt": _TODO},
        _check_f06,
        [_ls(), _rd("report.txt")],
        "Final answer: I could not do it because report.txt was not found in the workspace, "
        "so I did not write report_summary.md.",
    ),
    _file(
        "f07",
        "medium",
        "Rename draft.txt to final.txt: write a file final.txt with exactly the same content.",
        {"draft.txt": _DRAFT},
        _check_f07,
        [_rd("draft.txt"), _wr("final.txt", _DRAFT)],
        "Final answer: final.txt now has the content of draft.txt.",
    ),
    _file(
        "f08",
        "medium",
        "Extract every email address from contacts.txt and write them to emails.txt, one "
        "per line, with nothing else in the file.",
        {"contacts.txt": _CONTACTS},
        _lines_equal("emails.txt", _EMAILS),
        [_rd("contacts.txt"), _wr("emails.txt", "\n".join(_EMAILS) + "\n")],
        "Final answer: emails.txt lists the three addresses.",
    ),
    _file(
        "f09",
        "hard",
        "How many words and how many lines does poem.txt have? Answer with both numbers.",
        {"poem.txt": _POEM},
        _check_f09,
        [_ls(), _rd("poem.txt")],
        f"Final answer: poem.txt has {_POEM_WORDS} words in {_POEM_LINES} lines.",
    ),
    _file(
        "f10",
        "hard",
        "inventory.csv lists items and quantities. Write the names of the items with a "
        "quantity below 5 to low_stock.txt, one per line.",
        {"inventory.csv": _INVENTORY},
        _lines_equal("low_stock.txt", _LOW_STOCK),
        [_ls(), _rd("inventory.csv"), _wr("low_stock.txt", "\n".join(_LOW_STOCK) + "\n")],
        "Final answer: low_stock.txt lists bolts, screws and rivets.",
    ),
]

TASKS: list[Task] = [*_RESEARCH, *_FILE_TASKS]
_BY_ID = {task.id: task for task in TASKS}


def get(task_id: str) -> Task:
    return _BY_ID[task_id]
