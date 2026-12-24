"""Tiny HTML tree on top of html.parser, so the scanner needs no packages."""
import re
from html.parser import HTMLParser

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
SKIP = {"script", "style", "noscript", "template", "svg"}
BLOCK = {"address", "article", "aside", "br", "button", "dd", "div", "dl", "dt", "footer", "form", "h1", "h2",
         "h3", "h4", "h5", "h6", "header", "li", "main", "nav", "ol", "p", "section", "table", "tbody", "td",
         "th", "thead", "tr", "ul"}


class Node:
    def __init__(self, tag, attrs=(), parent=None):
        self.tag, self.attrs, self.parent, self.children = tag, dict(attrs), parent, []

    def walk(self):
        stack = [self]
        while stack:
            node = stack.pop()
            yield node
            if isinstance(node, Node):
                stack.extend(reversed(node.children))

    def find_all(self, tag):
        return [n for n in self.walk() if isinstance(n, Node) and n.tag == tag]

    def text(self):
        return " ".join(b for b, _ in blocks(self))


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = self.cur = Node("root")

    def handle_starttag(self, tag, attrs):
        if tag in ("li", "p", "td", "th", "tr") and self.cur.tag == tag:
            self.cur = self.cur.parent  # unclosed sibling
        node = Node(tag, attrs, self.cur)
        self.cur.children.append(node)
        if tag not in VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, attrs, self.cur))

    def handle_endtag(self, tag):
        node = self.cur
        while node.parent is not None and node.tag != tag:
            node = node.parent
        if node.parent is not None:
            self.cur = node.parent

    def handle_data(self, data):
        self.cur.children.append(data)


def parse(html):
    builder = _Builder()
    builder.feed(html)
    builder.close()
    return builder.root


def squash(text):
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u00a0", " ").replace("\u200b", "")
    return re.sub(r"\s+", " ", text).strip()


def blocks(root):
    """Flatten to [(text, [(link text, href)])], one entry per visual line."""
    out, buf, links = [], [], []

    def flush():
        text = squash("".join(buf))
        if text or links:
            out.append((text, list(links)))
        buf.clear()
        links.clear()

    def visit(node):
        if isinstance(node, str):
            buf.append(node)
            return
        if node.tag in SKIP:
            return
        is_block = node.tag in BLOCK
        if is_block:
            flush()
        if node.tag == "a" and node.attrs.get("href"):
            links.append((squash(_raw(node)), node.attrs["href"].strip()))
        for child in node.children:
            visit(child)
        if is_block:
            flush()

    visit(root)
    flush()
    return out


def _raw(node):
    return "".join(n for n in node.walk() if isinstance(n, str))


def labelled(lines, labels):
    """Map each known label to the lines after it, up to the next known label.

    `labels` maps lower-case label text to a field name. The first occurrence
    that has content wins, because related-item lists sit lower on the page.
    """
    found, field = {}, None
    for text, links in lines:
        key = text.lower().rstrip(":").strip()
        if key in labels:
            field = labels[key]
            if found.get(field):
                field = None  # already captured higher up
            elif field:
                found[field] = []
            continue
        head, sep, rest = text.partition(":")
        if sep and head.lower().strip() in labels and rest.strip():
            name = labels[head.lower().strip()]
            if name and not found.get(name):
                found[name] = [(rest.strip(), links)]
            field = None
            continue
        if field:
            found[field].append((text, links))
    return found


def with_headings(root, tag, labels):
    """Add every heading of this level as a boundary, so sections never run together."""
    extra = {squash(h.text()).lower().rstrip(":").strip(): None for h in root.find_all(tag)}
    return {**extra, **labels}


def joined(value):
    return " ".join(t for t, _ in value or [] if t)
