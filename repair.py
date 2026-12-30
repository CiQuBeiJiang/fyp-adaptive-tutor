"""试着"只改一处"把学生代码改对，用改动的位置判断错在哪个知识点。

人工标注的标准是"最少改哪里就能对"，这里让程序做同样的事：对学生代码的语法树逐个做小改动
（比较符号、初值、range 边界、return 的缩进……），哪个改动能让全部测试通过，错就在哪里。

candidates(src, tests)  生成 [(知识点, 改动说明, 新代码), ...]；真正运行在 grader.py 的子进程里。
知识点为 OTHER 表示"其他（非知识点错误）"：思路对，只是固定文字拼错或标点抄错。

改动说明会透露答案，只能用于研究记录，不能给学生看。
"""
import ast
import difflib

OTHER = "OTHER"
CMP = [ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq]
ARITH = [ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow]
LOOPS = (ast.For, ast.While)
MAX_CANDIDATES = 800


# 好几种改法都能过时，优先相信更常见的错；换变量、换运算符最容易碰巧通过，排最后
TIERS = [{"off by one", "number"}, {"arithmetic", "variable"}]


def best(fixes):
    """fixes: [(知识点, 说明), ...] -> 只留最可信的一档。"""
    def tier(fix):
        return next((i + 1 for i, kinds in enumerate(TIERS) if fix[1] in kinds), 0)
    top = min(map(tier, fixes))
    return [f for f in fixes if tier(f) == top]


def reliable(fix):
    """只改好一部分时，不信那些容易碰巧的改动。"""
    return not any(fix[1] in kinds for kinds in TIERS)


def _functions(tree):
    """学生自己写的函数；下划线开头的是我们接上去的检查代码，不改。"""
    return [n for n in tree.body if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")]


def _index(tree):
    """节点列表 + 每个节点的父节点。同一份代码每次解析顺序都一样，可以用下标定位。"""
    nodes, parent = [], {}
    for fn in _functions(tree):
        for n in ast.walk(fn):
            nodes.append(n)
            for c in ast.iter_child_nodes(n):
                parent[c] = n
    return nodes, parent


def _loop_kc(loop):
    return "KC4" if isinstance(loop, ast.While) else "KC3"


def _context_kc(node, parent, default, compare=True):
    """表达式写在哪里：下标 / range / while 条件 / 其他条件（compare=False 时不看其他条件）。"""
    child, up = node, parent.get(node)
    while up is not None and not isinstance(up, ast.stmt):
        if isinstance(up, ast.Subscript) and child is up.slice:
            return "KC5"
        if isinstance(up, ast.Call) and isinstance(up.func, ast.Name) and up.func.id == "range":
            return "KC3"
        if compare and isinstance(up, (ast.Compare, ast.BoolOp)):
            default = "KC2"
        child, up = up, parent.get(up)
    if isinstance(up, ast.While) and child is up.test:
        return "KC4"
    if isinstance(up, ast.For) and child is up.iter:
        return "KC3"
    if compare and isinstance(up, ast.If) and child is up.test:
        return "KC2"
    return default


def _replace(parent, old, new):
    p = parent[old]
    for field, value in ast.iter_fields(p):
        if value is old:
            setattr(p, field, new)
        elif isinstance(value, list):
            for i, v in enumerate(value):
                if v is old:
                    value[i] = new


def _call(name, *args):
    return ast.Call(ast.Name(name, ast.Load()), list(args), [])


def _plus(expr, k):
    return ast.BinOp(expr, ast.Add() if k > 0 else ast.Sub(), ast.Constant(abs(k)))


def _expression_edits(i, node, parent, names, params):
    """对一个节点的所有小改动：yield (知识点, 说明, edit)；edit(新树的节点, 父节点表) 原地修改。"""
    if isinstance(node, ast.Compare):
        kc = _context_kc(node, parent, "KC2")
        for j, op in enumerate(node.ops):
            for new in CMP:
                if type(op) in CMP and not isinstance(op, new):
                    yield kc, "compare", lambda n, p, j=j, new=new: n.ops.__setitem__(j, new())
    elif isinstance(node, ast.BoolOp):
        kc = _context_kc(node, parent, "KC2")
        new = ast.Or if isinstance(node.op, ast.And) else ast.And
        yield kc, "and/or", lambda n, p: setattr(n, "op", new())
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        yield _context_kc(node, parent, "KC2"), "drop not", lambda n, p: _replace(p, n, n.operand)
    elif isinstance(node, ast.BinOp):
        kc = _context_kc(node, parent, "KC1", compare=False)  # 算式写错算 KC1，写在 if 里也一样
        for new in ARITH:
            if type(node.op) in ARITH and not isinstance(node.op, new):
                yield kc, "arithmetic", lambda n, p, new=new: setattr(n, "op", new())
        if isinstance(node.right, ast.BinOp):  # a + b / 2 -> (a + b) / 2
            def rotate(n, p):
                r = n.right
                _replace(p, n, ast.BinOp(ast.BinOp(n.left, n.op, r.left), r.op, r.right))
            yield kc, "brackets", rotate
        if isinstance(node.left, ast.BinOp):  # a / b + c -> a / (b + c)
            def rotate_left(n, p):
                left = n.left
                _replace(p, n, ast.BinOp(left.left, left.op, ast.BinOp(left.right, n.op, n.right)))
            yield kc, "brackets", rotate_left
    elif isinstance(node, ast.AugAssign):
        for new in ARITH:
            if type(node.op) in ARITH and not isinstance(node.op, new):
                yield "KC1", "arithmetic", lambda n, p, new=new: setattr(n, "op", new())
    elif isinstance(node, ast.Constant) and type(node.value) is int:
        kc = _context_kc(node, parent, "KC1")
        for v in {node.value + 1, node.value - 1, 0, 1} - {node.value}:
            yield kc, "number", lambda n, p, v=v: setattr(n, "value", v)
        if isinstance(parent.get(node), ast.Assign):
            for a in params:  # m = 0 -> m = nums[0]
                yield kc, "initial value", lambda n, p, a=a: _replace(
                    p, n, ast.Subscript(ast.Name(a, ast.Load()), ast.Constant(0), ast.Load()))
    elif isinstance(node, ast.Constant) and isinstance(node.value, str):
        if node.value in ("True", "False") and isinstance(parent.get(node), ast.Return):
            yield "KC7", "return type", None  # 要一起改，见 _whole_edits
        elif node.value in ("", " "):
            new = " " if node.value == "" else ""
            yield "KC6", "space", lambda n, p: setattr(n, "value", new)
    elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in names:
        kc = _context_kc(node, parent, "KC1")
        for new in names:
            if new != node.id:
                yield kc, "variable", lambda n, p, new=new: setattr(n, "id", new)
    if isinstance(node, ast.If):
        yield "KC2", "negate", lambda n, p: setattr(n, "test", ast.UnaryOp(ast.Not(), n.test))
    if isinstance(node, ast.Call):
        yield from _call_edits(node)
    if isinstance(node, (ast.Name, ast.BinOp, ast.Call, ast.Attribute)) and not (
            isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load)):
        up = parent.get(node)
        in_range = isinstance(up, ast.Call) and isinstance(up.func, ast.Name) \
            and up.func.id == "range" and node in up.args
        in_index = isinstance(up, ast.Subscript) and node is up.slice
        in_while = isinstance(up, ast.Compare) and isinstance(parent.get(up), ast.While)
        if in_range or in_index or in_while:
            for k in (1, -1):
                yield _context_kc(node, parent, "KC1"), "off by one", \
                    lambda n, p, k=k: _replace(p, n, _plus(n, k))


def _call_edits(node):
    f = node.func
    if isinstance(f, ast.Name) and f.id == "range" and len(node.args) == 1:
        yield "KC3", "range", lambda n, p: n.args.insert(0, ast.Constant(1))
        yield "KC3", "range", lambda n, p: setattr(n, "args", [ast.Constant(1), _plus(n.args[0], 1)])
    if not isinstance(f, ast.Attribute):
        return
    if f.attr == "append" and len(node.args) == 1:
        def to_insert(n, p):
            n.func.attr = "insert"
            n.args.insert(0, ast.Constant(0))
        yield "KC5", "append/insert", to_insert
    if f.attr == "insert" and len(node.args) == 2:
        def to_append(n, p):
            n.func.attr = "append"
            del n.args[0]
        yield "KC5", "append/insert", to_append
        yield "KC5", "insert arguments", lambda n, p: n.args.reverse()
    if f.attr in ("remove", "pop") and len(node.args) == 1:
        new = "pop" if f.attr == "remove" else "remove"
        yield "KC5", "pop/remove", lambda n, p: setattr(n.func, "attr", new)
    if f.attr == "split" and node.args:
        yield "KC6", "split", lambda n, p: n.args.clear()


def _blocks(stmt):
    for field in ("body", "orelse"):
        block = getattr(stmt, field, None)
        if isinstance(block, list) and block and isinstance(block[0], ast.stmt):
            yield block


def _find_block(p, stmt):
    for block in _blocks(p):
        if any(s is stmt for s in block):
            return block
    return None


def _structure_edits(node, parent):
    """缩进和语句顺序。"""
    if isinstance(node, LOOPS):
        kc = _loop_kc(node)

        def tails(loop):
            """循环体最后一句，以及最后一个 if 各分支的最后一句。"""
            found, last = [(loop.body, len(loop.body) - 1)], loop.body[-1]
            while isinstance(last, ast.If):
                found.append((last.body, len(last.body) - 1))
                if not last.orelse:
                    break
                found.append((last.orelse, len(last.orelse) - 1))
                last = last.orelse[-1]
            return found

        def move_out(k):
            def edit(n, p):
                block, j = tails(n)[k]
                stmt = block.pop(j)
                if not block:
                    block.append(ast.Pass())
                outer = _find_block(p[n], n)
                outer.insert(outer.index(n) + 1, stmt)
            return edit
        for k in range(len(tails(node))):
            yield kc, "move out of loop", move_out(k)

        def init_out(n, p):
            outer = _find_block(p[n], n)
            stmt = n.body.pop(0)
            if not n.body:
                n.body.append(ast.Pass())
            outer.insert(outer.index(n), stmt)
        if isinstance(node.body[0], ast.Assign):
            yield kc, "move before loop", init_out
        block = _find_block(parent[node], node) if node in parent else None
        if block and block.index(node) + 1 < len(block):
            def move_in(n, p):
                outer = _find_block(p[n], n)
                n.body.append(outer.pop(outer.index(n) + 1))
            yield kc, "move into loop", move_in
    if isinstance(node, ast.If):
        up = parent.get(node)
        while up is not None and not isinstance(up, LOOPS + (ast.FunctionDef,)):
            up = parent.get(up)
        for field in ("body", "orelse"):
            block = getattr(node, field)
            if isinstance(up, LOOPS) and block and not (field == "orelse" and isinstance(block[0], ast.If)):
                def dedent(n, p, field=field):
                    b = getattr(n, field)
                    stmt = b.pop()
                    if not b and field == "body":
                        b.append(ast.Pass())
                    outer = _find_block(p[n], n)
                    outer.insert(outer.index(n) + 1, stmt)
                yield _loop_kc(up), "dedent from if", dedent
        chain = [node]
        while len(chain[-1].orelse) == 1 and isinstance(chain[-1].orelse[0], ast.If):
            chain.append(chain[-1].orelse[0])
        for k in range(1, len(chain)):  # 调换 if / elif 的顺序
            def swap(n, p, k=k):
                other = n
                for _ in range(k):
                    other = other.orelse[0]
                n.test, other.test, n.body, other.body = other.test, n.test, other.body, n.body
            yield "KC2", "branch order", swap
        if node.orelse:
            yield "KC2", "swap branches", lambda n, p: (
                lambda b, o: (setattr(n, "body", o), setattr(n, "orelse", b)))(n.body, n.orelse)
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) \
            and isinstance(node.value.func, ast.Attribute) \
            and node.value.func.attr in ("lower", "upper", "strip", "replace", "title", "capitalize") \
            and isinstance(node.value.func.value, ast.Name):
        yield "KC6", "assign string method", lambda n, p: _replace(
            p, n, ast.Assign([ast.Name(n.value.func.value.id, ast.Store())], n.value))


def _whole_edits(tree):
    """同一种错在整份代码里重复出现（每个 print、每个 "True"），一起改算一处。"""
    def each(kind, change):
        def edit(new_tree):
            for fn in _functions(new_tree):
                nodes, parent = [], {}
                for n in ast.walk(fn):
                    nodes.append(n)
                    for c in ast.iter_child_nodes(n):
                        parent[c] = n
                for n in nodes:
                    if kind(n):
                        change(n, parent)
        return edit

    def is_print(n):
        return isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "print" and n.args

    yield "KC7", "print to return", each(
        lambda n: isinstance(n, ast.Expr) and is_print(n.value),
        lambda n, p: _replace(p, n, ast.Return(n.value.args[0])))
    yield "KC7", "drop print", each(is_print, lambda n, p: _replace(p, n, n.args[0]))
    yield "KC7", "return type", each(
        lambda n: isinstance(n, ast.Constant) and n.value in ("True", "False") and isinstance(n.value, str),
        lambda n, p: setattr(n, "value", n.value == "True"))
    yield "KC7", "return type", each(
        lambda n: isinstance(n, ast.Constant) and n.value in ("true", "false") and isinstance(n.value, str),
        lambda n, p: setattr(n, "value", n.value == "true"))
    yield "KC2", "swap True/False", each(
        lambda n: isinstance(n, ast.Return) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, bool),
        lambda n, p: setattr(n, "value", ast.Constant(not n.value.value)))
    for sep in ("", " "):
        yield "KC6", "join", each(
            lambda n: isinstance(n, ast.Return) and n.value is not None,
            lambda n, p, sep=sep: setattr(n, "value", ast.Call(
                ast.Attribute(ast.Constant(sep), "join", ast.Load()), [n.value], [])))
    for fn in _functions(tree):
        for a in [x.arg for x in fn.args.args]:
            for method in ("lower", "strip"):
                def normalise(new_tree, a=a, method=method, name=fn.name):
                    f = next(x for x in _functions(new_tree) if x.name == name)
                    f.body.insert(0, ast.Assign([ast.Name(a, ast.Store())], ast.Call(
                        ast.Attribute(ast.Name(a, ast.Load()), method, ast.Load()), [], [])))
                yield "KC6", "string method", normalise


def _pairs(got, want):
    """把实际值和正确答案里对应的字符串配成对。"""
    if isinstance(got, str) and isinstance(want, str):
        return [(got, want)]
    if isinstance(got, (list, tuple)) and isinstance(want, (list, tuple)) and len(got) == len(want):
        return [p for g, w in zip(got, want) for p in _pairs(g, w)]
    return []


def _literal_patch(tree, tests):
    """按实际输出和正确输出的差别，推出代码里哪些固定文字该改成什么。
    返回 (知识点或 OTHER, {原文字: 新文字})；推不出来返回 None。"""
    literals = {n.value for fn in _functions(tree) for n in ast.walk(fn)
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value}
    patch = {}
    for t in tests:
        if t["outcome"] != "wrong_answer":
            continue
        try:
            pairs = _pairs(ast.literal_eval(t["got"]), ast.literal_eval(t["expected"]))
        except (ValueError, SyntaxError):
            return None
        for got, want in pairs:
            if got == want:
                continue
            ops = difflib.SequenceMatcher(None, got, want, autojunk=False).get_opcodes()
            for lit in literals:
                if got.lower().count(lit.lower()) != 1:  # 有的题不分大小写，实际值已经转成小写
                    continue
                a = got.lower().index(lit.lower())
                b = a + len(lit)
                new = ""
                for tag, i1, i2, j1, j2 in ops:
                    if tag == "equal":
                        lo, hi = max(a, i1), min(b, i2)
                        if lo < hi:
                            new += want[j1 + lo - i1:j1 + hi - i1]
                    elif (i1 < b and i2 > a) or (i1 == i2 and a <= i1 <= b):
                        if i1 < a or i2 > b:
                            return None
                        new += want[j1:j2]
                if new != lit and not (new.lower() == lit.lower() and lit not in got):
                    if patch.get(lit, new) != new:
                        return None
                    patch[lit] = new
    if not patch:
        return None
    changed = ""
    for old, new in patch.items():
        if old.lower() != new.lower():
            old, new = old.lower(), new.lower()
        diff = [(old[i1:i2], new[j1:j2]) for tag, i1, i2, j1, j2
                in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes() if tag != "equal"]
        text = "".join(x + y for x, y in diff)
        similar = difflib.SequenceMatcher(None, old, new, autojunk=False).ratio() >= 0.8
        small_mark = len(text) <= 2 and not any(ch.isalnum() for ch in text)
        if not (similar or small_mark):
            return None  # 换成了另一个词，多半是条件错了，不是抄错
        changed += text
    kc = "KC6" if any(ch.isspace() or ch in "'\"" for ch in changed) else OTHER
    return kc, patch


def _apply_patch(tree, patch):
    for fn in _functions(tree):
        for n in ast.walk(fn):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value in patch:
                n.value = patch[n.value]


def _source(tree):
    return ast.unparse(ast.fix_missing_locations(tree))


def _single_edits(src):
    base = ast.parse(src)
    nodes, parent = _index(base)
    fns = _functions(base)
    params = [a.arg for fn in fns for a in fn.args.args]
    names = sorted(set(params) | {n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)})
    edits = []
    for i, node in enumerate(nodes):
        edits += [(kc, what, i, e) for kc, what, e in _structure_edits(node, parent)]
    for i, node in enumerate(nodes):
        edits += [(kc, what, i, e) for kc, what, e in _expression_edits(i, node, parent, names, params) if e]
    for kc, what, edit in _whole_edits(base):
        tree = ast.parse(src)
        edit(tree)
        yield kc, what, tree
    for fn in fns:
        for name in names:  # 忘了 return
            tree = ast.parse(src)
            f = next(x for x in _functions(tree) if x.name == fn.name)
            f.body.append(ast.Return(ast.Name(name, ast.Load())))
            yield "KC7", "add return", tree
    # 变量替换数量最多、最容易碰巧，放最后
    for kc, what, i, edit in sorted(edits, key=lambda e: e[1] == "variable"):
        tree = ast.parse(src)
        new_nodes, new_parent = _index(tree)
        edit(new_nodes[i], new_parent)
        yield kc, what, tree


def candidates(src, tests):
    """所有"只改一处"的版本。文字抄错单独先试；抄错和另一处错同时存在时，在改好文字的基础上再试。"""
    try:
        tree = ast.parse(src)
        if not _functions(tree):
            return []
        out, seen, base = [], {_source(ast.parse(src))}, src
        found = _literal_patch(tree, tests)
        if found:
            _apply_patch(tree, found[1])
            base = _source(tree)
            out.append((found[0], "text", base))
            seen.add(base)
        for start in ([src, base] if base != src else [src]):
            for kc, what, new_tree in _single_edits(start):
                try:
                    code = _source(new_tree)
                except (AttributeError, ValueError, TypeError):
                    continue
                if code not in seen:
                    seen.add(code)
                    out.append((kc, what, code))
        return out[:MAX_CANDIDATES]
    except (SyntaxError, RecursionError, ValueError):
        return []
