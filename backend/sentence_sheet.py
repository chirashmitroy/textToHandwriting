"""
Copy sheet ("sentence sheet").

Each row shows a short printed sentence; you copy it on the ruled line below
in your normal, flowing handwriting. Because the text is known, the extractor
can cut out every written word and label it automatically.

Several sets exist (A, B, ...), each with its own marker ids, so the extractor
knows exactly which sheet and page a photo shows:
    letter sheet  ids  0-15
    copy sheet A  ids 20-35
    copy sheet B  ids 40-55
"""
from pathlib import Path

import cv2
from PIL import Image, ImageDraw, ImageFont

from .template import ARUCO_DICT, MARKER, MARKER_MARGIN, PAGE_H, PAGE_W, DPI

ROWS_PER_PAGE = 13
TOP = 370
ROW_H = 215
LABEL_Y = 32          # printed sentence baseline, from row top
RULE_Y = 150          # writing line, from row top
ABOVE, BELOW = 110, 65   # writing band around the rule (ascenders / descenders)
LEFT, RIGHT = 150, PAGE_W - 150

# Common English words + vocabulary from engineering / CS notes.
LINES = [
    # page 1
    "The data is stored in the system.",
    "It is used to find the value of x.",
    "This process can be done in two ways.",
    "A model is trained on the input data.",
    "The user sends a request to the server.",
    "Each module has a clear and simple role.",
    "We can see that the cost is very high.",
    "In this case, the time is not enough.",
    "The project team has ten people.",
    "There are three types of software tests.",
    "First, we define the scope of the work.",
    "Then we estimate the effort and cost.",
    "The output of one step is the next input.",
    # page 2
    "It will generate an error if it fails.",
    "The function returns the correct result.",
    "Security is important for every network.",
    "What is the main goal of this method?",
    "All the values are shown in the table.",
    "The answer should be clear and short.",
    "For example, a user can log in or out.",
    "Some of these rules are easy to follow.",
    "When the load is high, it becomes slow.",
    "The number of failures also goes up.",
    "So we need a better and faster design.",
    "Quality depends on how we test it.",
    "Write the steps and explain each one.",
    # page 3
    "Resource allocation is part of planning.",
    "Risk management helps to avoid problems.",
    "The parser reads the program from left",
    "to right and builds a parse tree.",
    "Every statement must follow the grammar.",
    "Just keep the language simple and exact.",
    "Most quick brown foxes jump over lazy dogs.",
    "Why would anyone reject a good idea?",
    "Given below are the key points to note.",
    "The query was sent to the model again.",
    "Large language models predict the next word.",
    "Guardrails check both input and output.",
    "Private information must not be leaked.",
    # page 4
    "Unit 1: Introduction to Software Quality",
    "Question 2: Explain the Waterfall Model.",
    "Answer: It has five phases in order.",
    "Zero or more items can be selected.",
    "Jack quickly moved the box of jam.",
    "Very few people knew the exact size.",
    "Our view is based on the given facts.",
    "However, this approach has limits.",
    "Hence, the final result is 96 units.",
    "Note that the total is 60 per month.",
    "Therefore, the plan is not realistic.",
    "Keep it neat, readable and complete.",
    "Thank you for reading these notes.",
]


# Set B: vocabulary from your own subjects
LINES_B = [
    # page 1: project management
    "Project planning starts with a clear scope.",
    "Effort is measured in person-months.",
    "Cost = effort x rate per person-month.",
    "The team size is 16 people for 6 months.",
    "Risk analysis finds problems before they occur.",
    "A good schedule has milestones and deadlines.",
    "Each task depends on the previous one.",
    "The manager tracks progress every week.",
    "COCOMO is used to estimate software cost.",
    "Function points measure the size of a system.",
    "If the deadline is fixed, add more resources.",
    "Adding people late makes the project later.",
    "Quality, time and cost must be balanced.",
    # page 2: testing and metrics
    "Unit testing checks each module separately.",
    "Integration testing checks the interfaces.",
    "System testing is done on the whole product.",
    "A test case has input, steps and output.",
    "Black box testing ignores the internal code.",
    "White box testing looks inside the logic.",
    "The failure rate is 0.8% under high load.",
    "Response time increased by 220 percent.",
    "Static metrics come from reading the code.",
    "Dynamic metrics are collected at runtime.",
    "Reliability decreases when failures increase.",
    "Every bug must be reported and fixed.",
    "Regression tests run after each change.",
    # page 3: compiler design
    "A compiler translates source code to machine code.",
    "The lexical analyzer produces tokens.",
    "The syntax analyzer builds a parse tree.",
    "Grammar rules are written as productions.",
    "Terminals are written with small letters.",
    "Non terminals are written in capital letters.",
    "S -> AB and A -> a are two productions.",
    "A syntax error occurs when a semicolon is missing.",
    "The abstract syntax tree is more compact.",
    "Operators are internal nodes of the tree.",
    "Operands are the leaf nodes of the tree.",
    "Semantic analysis checks types and scope.",
    "The symbol table stores every identifier.",
    # page 4: LLMs, guardrails, exam phrases
    "Large language models predict tokens.",
    "Guardrails filter unsafe inputs and outputs.",
    "Prompt injection is a serious security risk.",
    "Hallucination means the model invents facts.",
    "Sensitive data like PII must be masked.",
    "JSON schema validation keeps outputs valid.",
    "Keyword blocklists are fast but brittle.",
    "Vector databases store text embeddings.",
    "Retrieval adds context from documents.",
    "Why do we need to evaluate every answer?",
    "Explain with a neat diagram. (5 marks)",
    "Give two examples and justify your answer.",
    "Hence proved. Therefore, option B is correct.",
]

SETS = {
    "A": {"first_id": 20, "lines": LINES, "title": "Copy sheet"},
    "B": {"first_id": 40, "lines": LINES_B, "title": "Copy sheet B"},
}


def num_pages(set_: str = "A") -> int:
    return -(-len(SETS[set_]["lines"]) // ROWS_PER_PAGE)


def marker_ids(page: int, set_: str = "A") -> list[int]:
    return [SETS[set_]["first_id"] + page * 4 + i for i in range(4)]


def find_page(group: int):
    """marker group (id // 4) -> (set, page) or None"""
    for name, info in SETS.items():
        first = info["first_id"] // 4
        if first <= group < first + num_pages(name):
            return name, group - first
    return None


def page_rows(page: int, set_: str = "A") -> list[dict]:
    """each row: its sentence and the y of its writing line (page pixels)"""
    lines = SETS[set_]["lines"][page * ROWS_PER_PAGE:(page + 1) * ROWS_PER_PAGE]
    return [{"index": i, "text": t, "rule": TOP + i * ROW_H + RULE_Y} for i, t in enumerate(lines)]


def render_page(page: int, set_: str = "A") -> Image.Image:
    img = Image.new("RGB", (PAGE_W, PAGE_H), "white")
    d = ImageDraw.Draw(img)
    aruco = cv2.aruco.getPredefinedDictionary(ARUCO_DICT)
    m, s = MARKER_MARGIN, MARKER
    spots = [(m, m), (PAGE_W - m - s, m), (PAGE_W - m - s, PAGE_H - m - s), (m, PAGE_H - m - s)]
    for mid, xy in zip(marker_ids(page, set_), spots):
        img.paste(Image.fromarray(cv2.aruco.generateImageMarker(aruco, mid, s)).convert("RGB"), xy)

    f = ImageFont.load_default
    d.text((PAGE_W // 2, 150), f"{SETS[set_]['title']}  ·  page {page + 1} of {num_pages(set_)}",
           fill=(40, 40, 40), font=f(size=48), anchor="mm")
    d.text((PAGE_W // 2, 225), "Copy each sentence on the line below it, in your normal everyday handwriting.",
           fill=(90, 90, 90), font=f(size=34), anchor="mm")
    d.text((PAGE_W // 2, 270), "Same words, same order, one line each. Leave clear spaces between words.",
           fill=(90, 90, 90), font=f(size=34), anchor="mm")

    label_font = f(size=36)
    for row in page_rows(page, set_):
        top = row["rule"] - RULE_Y
        d.text((LEFT, top + LABEL_Y), row["text"], fill=(165, 165, 165), font=label_font, anchor="ls")
        d.line([(LEFT, row["rule"]), (RIGHT, row["rule"])], fill=(160, 195, 232), width=3)
    return img


def generate_copy_sheet(path: str | Path, set_: str = "A") -> Path:
    pages = [render_page(i, set_) for i in range(num_pages(set_))]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pages[0].save(path, format="PDF", save_all=True, append_images=pages[1:], resolution=DPI)
    return path
