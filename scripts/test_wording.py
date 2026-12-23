"""Three rules of wording over every file of the checkout (#2222). Each rule
is a function that returns the lines that break it, as '<file>:<line>'.
"""

import ast
import io
import re
import subprocess
import tokenize
from collections.abc import Iterable, Iterator
from pathlib import Path

import pytest
import tree_sitter_typescript
from tree_sitter import Language, Parser, Query, QueryCursor

from checkout import ROOT, files, text

TYPESCRIPT = Language(tree_sitter_typescript.language_typescript())
SCRIPT_COMMENTS = Query(TYPESCRIPT, "(comment) @comment")
SCRIPTS = {".ts", ".js", ".mjs"}
HASH_COMMENTED = {".sh", ".yaml", ".yml", ".toml"}
HASH_COMMENT = re.compile(r"(?:^|\s)#.*")
# The stars that open and close a block comment.
BLOCK_ENDS = re.compile(r"^/\*+|\*+/$")
CODE_SPAN = re.compile(r"`[^`]*`")
TERM = re.compile(r"(?<![a-z])lock[ _-]table", re.IGNORECASE)
# Not read for the term. The name of a file in one of them passes anywhere.
NOT_READ = ("docs/adr/", "control/docs/adr/", "control/docs/research/")
RULES = "control/docs/dispatcher/RULES.md"
RULE = re.compile(r"Rule \d+\.\s")
# The names under /Users and /home that are no person's.
NOBODY = ("somebody", "nobody", "jmri")
HOME = re.compile(rf"/(?:Users|home)/(?!(?:{'|'.join(NOBODY)})(?![\w.-]))[\w.-]")

BOLD = "a **bold** word"
SPELLINGS = [f"lock{between}table" for between in " -_"]
RULES_TEXT = (
    "# Rules\n\nRule 4. A lamp lights only while the door is shut and the bell is\nquiet."
    " It goes dark when the door opens.\n\nWithout it: the room stays dark at night.\n"
)


def python_comments(source: str) -> Iterator[tuple[int, str]]:
    """Each comment and docstring of Python source, with the line it starts
    on. A docstring is a string that is a statement of its own."""
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT:
            yield token.start[0], token.string
    for node in ast.walk(ast.parse(source)):
        if (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            yield node.lineno, node.value.value


def script_comments(source: str) -> Iterator[tuple[int, str]]:
    """Each comment node of TypeScript or JavaScript source, with the line it
    starts on. A source with a parse error is read like any other."""
    tree = Parser(TYPESCRIPT).parse(source.encode())
    for node in QueryCursor(SCRIPT_COMMENTS).captures(tree.root_node).get("comment", []):
        yield node.start_point.row + 1, BLOCK_ENDS.sub("", (node.text or b"").decode())


def hash_comments(source: str) -> Iterator[tuple[int, str]]:
    for number, line in enumerate(source.splitlines(), 1):
        found = HASH_COMMENT.search(line)
        if found:
            yield number, found.group()


def comments(path: Path, source: str) -> Iterable[tuple[int, str]]:
    """The comments of a file of a kind the bold rule reads, none of another."""
    if path.suffix == ".py":
        return python_comments(source)
    if path.suffix in SCRIPTS:
        return script_comments(source)
    if path.suffix in HASH_COMMENTED or path.name.endswith("Dockerfile"):
        return hash_comments(source)
    return ()


def bold(root: Path) -> list[str]:
    """The lines of a comment or docstring that hold `**` outside a code span.
    A code span is the text between two backticks on one line."""
    found: set[tuple[Path, int]] = set()
    for path in files(root, ()):
        source = text(path) or ""
        if "**" not in source:
            continue
        for first, comment in comments(path, source):
            for offset, line in enumerate(comment.splitlines()):
                if "**" in CODE_SPAN.sub("", line):
                    found.add((path.relative_to(root), first + offset))
    return [f"{path}:{line}" for path, line in sorted(found)]


def lines(pattern: re.Pattern[str], source: str) -> list[int]:
    """The lines a match starts on."""
    return sorted({source.count("\n", 0, found.start()) + 1 for found in pattern.finditer(source)})


def deleted_term(root: Path) -> list[str]:
    """The lines that hold the term #2216 deleted, in three spellings and
    either case, where the character before it is not a letter."""
    read: list[Path] = []
    names: list[str] = []
    for path in files(root, (), markdown=True):
        if path.relative_to(root).as_posix().startswith(NOT_READ):
            names.append(path.name)
        else:
            read.append(path)
    found: list[str] = []
    for path in read:
        source = text(path) or ""
        if TERM.search(source):
            for name in names:
                source = source.replace(name, "")
            found += [f"{path.relative_to(root)}:{line}" for line in lines(TERM, source)]
    return found


def home_paths(root: Path) -> list[str]:
    """The lines that hold `/Users/<name>` or `/home/<name>` with a name that
    is not in NOBODY."""
    return [
        f"{path.relative_to(root)}:{line}"
        for path in files(root, (), markdown=True)
        for line in lines(HOME, text(path) or "")
    ]


def rule_sentences(source: str) -> list[str]:
    """The sentences of each paragraph that begins `Rule <n>.`, without that
    label. A sentence ends at a period that whitespace follows."""
    return [
        sentence
        for paragraph in re.split(r"\n\s*\n", source)
        if (rule := RULE.match(paragraph))
        for sentence in re.split(r"(?<=\.)\s+", paragraph[rule.end() :].strip())
    ]


def repeated_rules(root: Path) -> list[str]:
    """The lines of a Markdown file where a sentence of a numbered rule of
    RULES.md starts, with whitespace folded. RULES.md and NOT_READ are not
    read."""
    patterns = [
        re.compile(r"\s+".join(map(re.escape, sentence.split())))
        for sentence in rule_sentences((root / RULES).read_text())
    ]
    found: set[tuple[Path, int]] = set()
    for path in files(root, (RULES,), markdown=True):
        name = path.relative_to(root)
        if path.suffix != ".md" or name.as_posix().startswith(NOT_READ):
            continue
        source = text(path) or ""
        for pattern in patterns:
            found.update((name, line) for line in lines(pattern, source))
    return [f"{path}:{line}" for path, line in sorted(found)]


def scratch(root: Path, written: dict[str, str]) -> Path:
    """A scratch checkout that holds the files of `written`."""
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    for name, content in written.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(content)
    return root


@pytest.mark.parametrize(
    "name, content",
    [
        ("a.py", f"LIMIT = 3  # {BOLD}\n"),
        ("a.py", f'"""{BOLD}."""\n'),
        ("a.ts", f"// {BOLD}\nexport {{}};\n"),
        ("a.ts", f"/** {BOLD} */\nexport {{}};\n"),
        ("a.js", f"// {BOLD}\n"),
        ("a.mjs", f"// {BOLD}\n"),
        ("a.sh", f"# {BOLD}\n"),
        ("a.yaml", f"# {BOLD}\n"),
        ("a.yml", f"# {BOLD}\n"),
        ("a.toml", f"# {BOLD}\n"),
        ("Dockerfile", f"# {BOLD}\n"),
        ("deploy/app.Dockerfile", f"# {BOLD}\n"),
    ],
)
def test_bold_in_a_comment_or_a_docstring_fails(tmp_path: Path, name: str, content: str) -> None:
    assert bold(scratch(tmp_path, {name: content})) == [f"{name}:1"]


def test_bold_that_spans_two_lines_fails_on_both(tmp_path: Path) -> None:
    root = scratch(
        tmp_path,
        {
            "a.py": 'LIMIT = 3\n"""How **many\nwait** here."""\n',
            "a.ts": "/**\n * How **many\n * wait** here.\n */\nexport {};\n",
        },
    )
    assert bold(root) == ["a.py:2", "a.py:3", "a.ts:2", "a.ts:3"]


def test_two_stars_in_a_code_span_and_in_code_pass(tmp_path: Path) -> None:
    root = scratch(
        tmp_path,
        {
            "a.py": "def f(**kwargs: int) -> int:  # takes `**kwargs`\n    return 2**3\n",
            "b.py": 'def g(**kwargs: int) -> None: """Takes any."""\n',
            "a.ts": "/** Reads `src/**`. */\nexport const eight = 2 ** 3;\n",
            "a.sh": "ls **/*.py  # lists `**/*.py`\n",
            "a.md": f"{BOLD}\n",
            "a.css": f"/* {BOLD} */\n",
        },
    )
    assert bold(root) == []


def test_the_checkout_has_no_bold_in_a_comment_or_a_docstring() -> None:
    assert bold(ROOT) == []


@pytest.mark.parametrize("term", [*SPELLINGS, SPELLINGS[0].capitalize()])
def test_the_deleted_term_fails_in_each_spelling(tmp_path: Path, term: str) -> None:
    written = {"a.py": f"the_{term}_rule = 1\n", "docs/a.md": f"A rule.\nThe {term} follows.\n"}
    assert deleted_term(scratch(tmp_path, written)) == ["a.py:1", "docs/a.md:2"]


def test_another_word_and_the_decisions_and_research_pass(tmp_path: Path) -> None:
    space, hyphen, _ = SPELLINGS
    decision = f"0076-a-broken-{hyphen}-holds-the-run.md"
    root = scratch(
        tmp_path,
        {
            "a.md": f"The c{space}, and [ADR-0076](control/docs/adr/{decision}).\n",
            "docs/adr/0001-one-table.md": f"The {space}.\n",
            f"control/docs/adr/{decision}": f"The {space}.\n",
            "control/docs/research/locks.md": f"The {space}.\n",
        },
    )
    assert deleted_term(root) == []


def test_the_checkout_does_not_use_the_deleted_term() -> None:
    assert deleted_term(ROOT) == []


@pytest.mark.parametrize("top", ["Users", "home"])
def test_a_path_under_a_home_directory_fails(tmp_path: Path, top: str) -> None:
    written = {"a.json": f'{{"model": "/{top}/anyone/x"}}\n', "a.md": f"\nIn `/{top}/anyone/x`.\n"}
    assert home_paths(scratch(tmp_path, written)) == ["a.json:1", "a.md:2"]


@pytest.mark.parametrize("name", ["somebody", "nobody", "jmri"])
def test_a_home_directory_that_is_no_persons_passes(tmp_path: Path, name: str) -> None:
    root = scratch(tmp_path, {"a.sh": f"ls /Users/{name}/x /home/{name}/x\n"})
    assert home_paths(root) == []


def test_the_checkout_names_no_persons_home_directory() -> None:
    assert home_paths(ROOT) == []


def test_a_sentence_of_a_rule_wrapped_at_other_columns_fails(tmp_path: Path) -> None:
    copy = "# Lamps\n\nIn short. A lamp lights only\nwhile the door is shut and the\nbell is quiet. That is all.\n"
    root = scratch(tmp_path, {RULES: RULES_TEXT, "docs/lamps.md": copy})
    assert repeated_rules(root) == ["docs/lamps.md:3"]


def test_a_pointer_to_a_rule_and_a_copy_in_the_decisions_and_research_pass(
    tmp_path: Path,
) -> None:
    copy = "A lamp lights only while the door is shut and the bell is quiet.\n"
    pointer = f"By [rule 4]({RULES}), Rule 4. Without it: the room stays dark at night.\n"
    root = scratch(
        tmp_path,
        {
            RULES: RULES_TEXT,
            "docs/lamps.md": pointer,
            "docs/adr/0001-lamps.md": copy,
            "control/docs/adr/0002-lamps.md": copy,
            "control/docs/research/lamps.md": copy,
        },
    )
    assert repeated_rules(root) == []


def test_no_doc_of_the_checkout_repeats_a_rule() -> None:
    assert repeated_rules(ROOT) == []
