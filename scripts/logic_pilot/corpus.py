"""Synthetic finite-domain controls. Only id and spec leave the evaluator."""

# Every input is three integers in 0..12. Each held-out fault is applied to
# the control, never to the model's unmodified implementation.
TASKS = {
    "parts": (
        "File import. A file has a bytes. Ignore b header bytes, floor remaining bytes at 0. "
        "Return number of 4-byte chunks needed, or -1 if this would exceed c chunks.",
        "-1 if a-b>4*c else ((a-b+3)//4 if a>b else 0)",
        "-1 if a-b>=4*c else ((a-b+3)//4 if a>b else 0)",
        "-1 if a-b>4*c else ((a-b)//4 if a>b else 0)",
    ),
    "round": (
        "Data conversion. Return (a*b+c)/4 rounded to nearest integer, exact ties to even.",
        "(a*b+c+1+((a*b+c)//4)%2)//4",
        "(a*b+c+2)//4",
        "(a*b+c+1+((a*b)//4)%2)//4",
    ),
    "pager": (
        "UI pagination. From a rows drop b rows (or all if fewer). Page numbers start at zero, "
        "5 rows per page. Return the valid page closest to c, or -1 for an empty list.",
        "-1 if a<=b else (c if 5*c<a-b else (a-b-1)//5)",
        "-1 if a<=b else (c if 5*c<a-b else (a-b)//5)",
        "-1 if a<=b else (c if 5*c<a else (a-b-1)//5)",
    ),
    "retry": (
        "API client. Return 1 to retry if attempt index a is below 3 and either status class b "
        "is 5 or code c equals 8. Status class 2 always wins and forbids retry. Else return 0.",
        "1 if a<3 and b!=2 and (b==5 or c==8) else 0",
        "1 if a<=3 and b!=2 and (b==5 or c==8) else 0",
        "1 if a<3 and (b==5 or c==8) else 0",
    ),
    "timer": (
        "Scheduling. A trip starts at tick a and lasts b ticks on a clock repeating every "
        "12 ticks. Is tick c occupied? Include start, exclude end. Return 1 for yes, 0 for no.",
        "1 if (c-a)%12<b else 0",
        "1 if (c-a)%12<=b else 0",
        "1 if a<=c<a+b else 0",
    ),
    "balance": (
        "Stock. Start at a, reserve b only if sufficient stock, otherwise return -1. "
        "Release c from that reservation, never releasing more than was reserved. Return stock.",
        "-1 if b>a else a-b+(b if c>b else c)",
        "-1 if b>=a else a-b+(b if c>b else c)",
        "-1 if b>a else a-b+c",
    ),
    "slots": (
        "Worker pool. Capacity 10. Of a active jobs up to b finish before c arrive. "
        "Return number of new jobs admitted. Existing overload is allowed but admits none.",
        "0 if a-b>=10 else (c if c<=10-(a-b if a>b else 0) else 10-(a-b if a>b else 0))",
        "0 if a-b>=10 else (c if c<=10-a+b else 10-a+b)",
        "0 if a>=10 else (c if c<=10-(a-b if a>b else 0) else 10-(a-b if a>b else 0))",
    ),
    "merge": (
        "Data import. Each of two sources has a and b distinct records respectively. "
        "Exactly c records overlap. Return count of distinct records after merging, "
        "or -1 if overlap is impossible.",
        "-1 if c>a or c>b else a+b-c",
        "-1 if c>=a or c>b else a+b-c",
        "-1 if c>a and c>b else a+b-c",
    ),
    "cache": (
        "Cache. Current age a, fresh TTL b, grace c. Return 2 for fresh, 1 for stale but usable, "
        "0 for expired. Fresh lasts [0,b), grace [b,b+c). TTL zero disables both.",
        "0 if b==0 or a>=b+c else (2 if a<b else 1)",
        "0 if b==0 or a>b+c else (2 if a<b else 1)",
        "0 if a>=b+c else (2 if a<b else 1)",
    ),
    "stages": (
        "Workflow. a steps total, b succeeded, c failed, counts disjoint. Invalid counts "
        "return -1 even if a failure exists. Else return 3 if any failed, 2 if complete "
        "(including empty), 1 if partly done, 0 if untouched.",
        "-1 if b+c>a else (3 if c>0 else (2 if b==a else (1 if b else 0)))",
        "-1 if b+c>a else (3 if c>0 else (0 if b==0 else (2 if b==a else 1)))",
        "3 if c>0 else (-1 if b>a else (2 if b==a else (1 if b else 0)))",
    ),
}

SKILL = (
    "Apply this testing skill independently to each function. Partition inputs by behavior. "
    "Test below, at and above transitions, and choose points where branches can disagree. "
    "Combine edge cases, empty and maximum inputs, invalid or conflicting counts, rounding, "
    "wraparound and precedence where relevant. Derive a separate mathematical or state model "
    "from the spec. Predict exact expected values from it. Prioritize nonredundant tests "
    "which would expose likely mistakes. Double-check every expected value."
)

PROTOCOL = {
    "scope": "synthetic bounded integer logic, no formal score or real client traffic",
    "domain": "a,b,c each 0..12 inclusive",
    "dev": "up to 3 initial tests per function, no evaluator feedback",
    "budget": "one fresh Codex session per arm, 4 additional tests per task, 360 s",
    "arms": ["skill", "native", "testos"],
    "shared": "same frozen dev code, requirements and developer tests",
    "difference": "B receives skill text. C receives actual surviving comparison types.",
    "baseline": "Report self-test failures and later findings separately.",
    "truth": "Exhaustive finite-domain comparison against fixed control, no blind reviewer",
    "metrics": "paired unique hits on 20 held-out faulty controls, clean false alarms, "
    "wrong expected values, developer misses, cost and time. Never credit wrong expected values.",
    "replay": "3 isolated pytest runs per arm, with clean and reintroduced controls",
    "stop": "No retries after observing scores. Missing evidence is not a pass.",
}
