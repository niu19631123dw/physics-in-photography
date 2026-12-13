#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""给《摄影物理完整解析》PDF 加书签（在线读本的目录靠它现算页码）。

标题来源是 book.md 的 # / ## / ### 三级；页码靠 pdf 文本搜索定位，
从上一处命中处往后找，所以目录不会前后错位。
写入用 pikepdf：它保留原来的对象流，出来的文件比源文件还小一点。

用法: python make_outline.py <book.md> <in.pdf> <out.pdf>
"""
import re
import sys

import pikepdf
from pypdf import PdfReader

TOC_SKIP_BEFORE = 8  # 前 7 页是封面与目录页，跳过，免得把目录条目当成正文


def squash(s):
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


def locate(headings, pages):
    hits = []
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
    return hits, misses


def build_tree(hits):
    """把 (level, title, page) 列表接成父子关系，返回 [(parent_idx 或 None), ...]。"""
    nodes = []
    stack = {}
    for level, title, page in hits:
        idx = len(nodes)
        parent = None
        if level == 1:
            stack[1] = idx
            stack.pop(2, None)
        elif level == 2:
            parent = stack.get(1)
            stack[2] = idx
        else:
            parent = stack.get(2, stack.get(1))
        nodes.append({"t": title, "p": page, "parent": parent})
    return nodes


def main():
    if len(sys.argv) != 4:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    md, src, dst = sys.argv[1], sys.argv[2], sys.argv[3]

    reader = PdfReader(src)
    pages = ["".join((p.extract_text() or "").split()) for p in reader.pages]
    hits, misses = locate(load_headings(md), pages)
    if misses:
        print("定位失败：%r" % (misses,), file=sys.stderr)
        print("有标题没找到，先修脚本再写书签", file=sys.stderr)
        return 1

    nodes = build_tree(hits)
    kids = {}
    for i, n in enumerate(nodes):
        kids.setdefault(n["parent"], []).append(i)

    pdf = pikepdf.open(src)

    def make(i):
        n = nodes[i]
        item = pikepdf.OutlineItem(
            n["t"], pikepdf.Array([pdf.pages[n["p"] - 1].obj, pikepdf.Name("/Fit")])
        )
        sub = kids.get(i, [])
        if sub:
            item.children = [make(k) for k in sub]
        return item

    with pdf.open_outline() as outline:
        outline.root = [make(i) for i in kids[None]]

    pdf.Root.PageMode = pikepdf.Name("/UseOutlines")
    pdf.save(dst, object_stream_mode=pikepdf.ObjectStreamMode.generate)

    print(
        "书签 %d 条（编 %d / 章 %d / 节 %d），%d 页"
        % (
            len(nodes),
            sum(1 for h in hits if h[0] == 1),
            sum(1 for h in hits if h[0] == 2),
            sum(1 for h in hits if h[0] == 3),
            len(pdf.pages),
        )
    )
    for level, title, page in hits:
        if level <= 2:
            print("  " * (level - 1) + "%s -> p%d" % (title, page))
    return 0


if __name__ == "__main__":
    sys.exit(main())
