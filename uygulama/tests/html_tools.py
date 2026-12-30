"""A tiny HTML reader for the template tests: the tags, the text in order, and well-formedness."""

from html.parser import HTMLParser

VOID = {"meta", "br", "hr", "img", "input", "link", "area", "base", "col", "embed", "source", "wbr"}


class Document(HTMLParser):
    """Reads an HTML document: start tags, the visible text in document order, nesting errors."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict[str, str]]] = []
        self.texts: list[str] = []
        self.title = ""
        self.errors: list[str] = []
        self.max_list_depth = 0
        self._stack: list[str] = []
        self._list_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, {key: value or "" for key, value in attrs}))
        if tag in VOID:
            return
        self._stack.append(tag)
        if tag == "ul" or tag == "ol":
            self._list_depth += 1
            self.max_list_depth = max(self.max_list_depth, self._list_depth)

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID:
            return
        if not self._stack or self._stack[-1] != tag:
            self.errors.append(f"unexpected </{tag}> (open: {self._stack[-3:]})")
            return
        self._stack.pop()
        if tag == "ul" or tag == "ol":
            self._list_depth -= 1

    def handle_data(self, data: str) -> None:
        text = " ".join(data.split())
        if not text or (self._stack and self._stack[-1] == "style"):
            return
        if self._stack and self._stack[-1] == "title":
            self.title += text
        else:
            self.texts.append(text)

    def close(self) -> None:
        super().close()
        if self._stack:
            self.errors.append(f"unclosed tags: {self._stack}")

    def names(self) -> list[str]:
        return [name for name, _ in self.tags]

    def body_text(self) -> str:
        return " ".join(self.texts)

    def of(self, tag: str) -> list[str]:
        """The text of every ``tag`` element, in order (text directly inside, children included)."""
        return self._collect(tag)

    def _collect(self, tag: str) -> list[str]:
        found: list[str] = []
        parser = _Collector(tag, found)
        parser.feed(self._source)
        return found

    _source: str = ""


class _Collector(HTMLParser):
    def __init__(self, tag: str, found: list[str]) -> None:
        super().__init__(convert_charrefs=True)
        self._tag, self._found, self._depth = tag, found, 0
        self._buffer: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == self._tag:
            self._depth += 1
            if self._depth == 1:
                self._buffer = []

    def handle_endtag(self, tag: str) -> None:
        if tag == self._tag and self._depth:
            self._depth -= 1
            if self._depth == 0:
                self._found.append(" ".join(" ".join(self._buffer).split()))

    def handle_data(self, data: str) -> None:
        if self._depth:
            self._buffer.append(data)


def parse(html: str) -> Document:
    document = Document()
    document._source = html
    document.feed(html)
    document.close()
    return document
