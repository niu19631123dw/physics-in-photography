#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""给《摄影物理完整解析》PDF 加书签（在线读本的目录靠它现算页码）。

标题来源是 book.md 的 # / ## / ### 三级；页码靠 pdf 文本搜索定位，
从上一处命中处往后找，所以目录不会前后错位。
用法: python make_outline.py <book.md> <in.pdf> <out.pdf>
"""
import re
import sys

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    TextStringObject,
)

TOC_SKIP_BEFORE = 8  # 前 7 页是封面与目录页，跳过，免得把目录条目当成正文


def squash(s: str) -> str:
    """去掉空白、$、上下标标记，只留可比对的字形序列。"""
    s = s.replace("$", "")
    s = re.sub(r"[*_`^{}]", "", s)
    return "".join(s.split())


# 书里手写的标题与 PDF 里的标题有几处对不上，手工对齐
ALIAS = {
    "零　总方程与符号表": "第零章 总方程与符号表",
}


def load_headings(md_path):
    """返回 [(level, title), ...]，level 1=编 2=章 3=节。"""
    out = []
    with open(md_path, encoding="utf-8") as f:
        for line in f:
            m = re.match(r"^(#{1,3})\s+(.+?)\s*$", line)
            if not m:
                continue
            level, title = len(m.group(1)), m.group(2)
            if level == 1 and title.startswith("摄影物理完整解析"):
                continue  # 书名不是目录项
            if level != 1 and title.startswith("从光子到人眼"):
                continue  # 副书名
            out.append((level, title))
    return out


def main():
    md, src, dst = sys.argv[1], sys.argv[2], sys.argv[3]
    reader = PdfReader(src)
    pages = []
    for p in reader.pages:
        t = p.extract_text() or ""
        pages.append("".join(t.split()))

    headings = load_headings(md)
    hits = []  # (level, title, page_1based)
    cursor = TOC_SKIP_BEFORE
    misses = []
    for level, title in headings:
        needle = squash(ALIAS.get(title, title))
        found = None
        for i in range(cursor - 1, len(pages)):
            if needle and needle in pages[i]:
                found = i + 1
                break
        if found is None:
            misses.append((level, title))
            continue
        cursor = found
        hits.append((level, title, found))

    if misses:
        print("定位失败：", misses, file=sys.stderr)
        raise SystemExit("有标题没找到，先修脚本再写书签")

    writer = PdfWriter()
    writer.append(reader)

    # 手工拼 /Outlines 树。pypdf 7 的 add_outline_item 在嵌套时会写重节点，
    # 自己拼一层字典对象反而干净，也顺带把 /PageMode 设成开书就展开书签。
    items = []
    stack = {}
    for level, title, page in hits:
        items.append({"t": title, "p": page, "l": level, "parent": None})
        idx = len(items) - 1
        if level == 1:
            stack[1] = idx
            stack.pop(2, None)
        elif level == 2:
            items[idx]["parent"] = stack.get(1)
            stack[2] = idx
        else:
            items[idx]["parent"] = stack.get(2, stack.get(1))

    by_parent = {}
    for i, it in enumerate(items):
        by_parent.setdefault(it["parent"], []).append(i)

    def descendants(i):
        n = 0
        for c in by_parent.get(i, []):
            n += 1 + descendants(c)
        return n

    refs = []
    for it in items:
        d = DictionaryObject()
        d[NameObject("/Title")] = TextStringObject(it["t"])
        page_ref = writer.pages[it["p"] - 1].indirect_reference
        d[NameObject("/Dest")] = ArrayObject([page_ref, NameObject("/Fit")])
        refs.append(writer._add_object(d))
        it["obj"] = d

    for i, it in enumerate(items):
        if it["parent"] is not None:
            it["obj"][NameObject("/Parent")] = refs[it["parent"]]

    for parent, kids in by_parent.items():
        for a, b in zip(kids, kids[1:]):
            items[a]["obj"][NameObject("/Next")] = refs[b]
            items[b]["obj"][NameObject("/Prev")] = refs[a]
        if parent is not None:
            items[parent]["obj"][NameObject("/First")] = refs[kids[0]]
            items[parent]["obj"][NameObject("/Last")] = refs[kids[-1]]
            items[parent]["obj"][NameObject("/Count")] = NumberObject(descendants(parent))

    top = by_parent[None]
    outlines = DictionaryObject()
    outlines[NameObject("/Type")] = NameObject("/Outlines")
    outlines[NameObject("/First")] = refs[top[0]]
    outlines[NameObject("/Last")] = refs[top[-1]]
    outlines[NameObject("/Count")] = NumberObject(len(items))
    writer._root_object[NameObject("/Outlines")] = writer._add_object(outlines)
    writer._root_object[NameObject("/PageMode")] = NameObject("/UseOutlines")

    with open(dst, "wb") as f:
        writer.write(f)

    print(
        "书签 %d 条（编 %d / 章 %d / 节 %d）"
        % (
            len(hits),
            sum(1 for h in hits if h[0] == 1),
            sum(1 for h in hits if h[0] == 2),
            sum(1 for h in hits if h[0] == 3),
        )
    )
    for level, title, page in hits:
        if level <= 2:
            print("  " * (level - 1) + "%s -> p%d" % (title, page))
    return 0


if __name__ == "__main__":
    sys.exit(main())
