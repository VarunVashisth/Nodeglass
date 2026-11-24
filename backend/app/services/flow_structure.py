"""Normalize statement structure while syntax trees are available, for persisted CFGs."""

FLOW_VERSION = 2


def is_docstring(node, source):
    if node.type != "expression_statement" or not node.named_children:
        return False
    value = node.named_children[0]
    if value.type not in {"string", "concatenated_string"}:
        return False
    stack = [value]
    while stack:
        current = stack.pop()
        if (
            current.type == "interpolation"
            or current.type == "string_start"
            and b"f" in source[current.start_byte : current.end_byte].lower()
        ):
            return False
        stack.extend(current.named_children)
        # string_start is anonymous in some grammar versions.
        if any(
            c.type == "string_start"
            and b"f" in source[c.start_byte : c.end_byte].lower()
            for c in current.children
        ):
            return False
    return True


def structure(body, source, language):
    python = language == "python"

    def text(node):
        return source[node.start_byte : node.end_byte].decode("utf-8") if node else ""

    def field(node, name):
        return node.child_by_field_name(name)

    def block(node):
        if node is None:
            return []
        if node.type in {"block", "statement_block"}:
            result = []
            previous = None
            for index, child in enumerate(
                c for c in node.named_children if c.type != "comment"
            ):
                if (
                    python
                    and node == body
                    and index == 0
                    and is_docstring(child, source)
                ):
                    continue
                if child.type == "comment":
                    continue
                item = statement(child)
                if previous is not None:
                    item["gap_before"] = source[
                        previous.end_byte : child.start_byte
                    ].decode("utf-8")
                result.append(item)
                previous = child
            return result
        if node.type in {"else_clause", "finally_clause"}:
            return block(field(node, "body") or node.named_children[-1])
        return [statement(node)]

    def may_raise(node):
        if node is None:
            return False
        if node.type in {
            "function_definition",
            "function_declaration",
            "class_definition",
            "class_declaration",
        }:
            return False
        if node.type in {"assignment", "variable_declarator"}:
            value = field(node, "right") or field(node, "value")
            target = field(node, "left") or field(node, "name")
            return may_raise(value) or bool(target and target.type != "identifier")
        if node.type in {
            "identifier",
            "call",
            "call_expression",
            "new_expression",
            "attribute",
            "member_expression",
            "subscript",
            "subscript_expression",
            "binary_operator",
            "binary_expression",
            "await",
            "await_expression",
        }:
            return True
        return any(may_raise(child) for child in node.named_children)

    def truth(node):
        if node is None:
            return None
        if node.type == "parenthesized_expression" and node.named_children:
            return truth(node.named_children[0])
        value = text(node)
        if value in {"True", "true"}:
            return True
        if value in {"False", "false", "None", "null"}:
            return False
        if node.type in {"integer", "float", "number"}:
            try:
                return bool(float(value.replace("_", "")))
            except ValueError:
                return None
        return None

    def base(node, kind, label=None):
        return {
            "kind": kind,
            "label": label or text(node),
            "code": text(node),
            "start_byte": node.start_byte,
            "end_byte": node.end_byte,
            "line": node.start_point.row + 1,
            "end_line": node.end_point.row + 1,
            "column": node.start_point.column,
            "end_column": node.end_point.column,
            "may_raise": may_raise(node),
        }

    def decision(node):
        result = base(node, "condition", text(field(node, "condition")))
        condition = field(node, "condition")
        result["effect_ranges"] = (
            [[condition.start_byte, condition.end_byte]] if condition else []
        )
        result["may_raise"] = may_raise(condition)
        result["truth"] = truth(condition)
        result["yes"] = block(field(node, "consequence"))
        result["no"] = []
        alternatives = node.children_by_field_name("alternative")
        for alt in reversed(alternatives):
            if alt.type == "elif_clause":
                nested = decision(alt)
                nested["no"] = result["no"]
                result["no"] = [nested]
            else:
                result["no"] = block(alt)
        return result

    def statement(node):
        kind = node.type
        if kind in {"if_statement", "elif_clause"}:
            return decision(node)
        if kind in {
            "for_statement",
            "for_in_statement",
            "while_statement",
            "do_statement",
        }:
            condition = text(field(node, "condition"))
            if kind in {"for_in_statement"} or python and kind == "for_statement":
                condition = (
                    f"Next {text(field(node, 'left'))} in {text(field(node, 'right'))}"
                )
            result = base(node, "loop", condition or "True")
            test = field(node, "condition") or field(node, "right")
            result["effect_ranges"] = [[test.start_byte, test.end_byte]] if test else []
            result["may_raise"] = may_raise(test) or kind in {
                "for_statement",
                "for_in_statement",
            }
            result["truth"] = (
                None
                if kind == "for_in_statement" or python and kind == "for_statement"
                else (truth(test) if test else (True if condition == "" else None))
            )
            result.update(
                body=block(field(node, "body")),
                otherwise=block(field(node, "alternative")),
                first_body=kind == "do_statement",
            )
            if not python and kind == "for_statement":
                result["initialize"] = block(field(node, "initializer"))
                result["update"] = block(field(node, "increment"))
            return result
        if kind == "try_statement":
            if any(
                child.type == "except_clause"
                and any(token.type == "*" for token in child.children)
                for child in node.named_children
            ):
                return base(node, "opaque", "Inspect exception-group handling")
            result = base(node, "try", "Try protected operations")
            handlers = [
                c
                for c in node.named_children
                if c.type in {"except_clause", "catch_clause"}
            ]
            result.update(
                body=block(field(node, "body")),
                handlers=[],
                otherwise=[],
                final=[],
                effect_ranges=[],
            )
            for handler in handlers:
                value = field(handler, "value") or field(handler, "parameter")
                h = base(
                    handler,
                    "exception",
                    ("Except " if python else "Catch ")
                    + (text(value) or "any exception"),
                )
                h["effect_ranges"] = []
                h["catch_all"] = not python or value is None
                h["body"] = block(field(handler, "body") or handler.named_children[-1])
                result["handlers"].append(h)
            for child in node.named_children:
                if child.type == "else_clause":
                    result["otherwise"] = block(child)
                elif child.type == "finally_clause":
                    result["final"] = block(child)
            return result
        if kind in {
            "return_statement",
            "raise_statement",
            "throw_statement",
            "break_statement",
            "continue_statement",
        }:
            return base(
                node,
                {
                    "return_statement": "return",
                    "raise_statement": "exception",
                    "throw_statement": "exception",
                    "break_statement": "break",
                    "continue_statement": "continue",
                }[kind],
            )
        if kind == "assert_statement":
            condition = node.named_children[0] if node.named_children else None
            result = base(node, "condition", "Assert " + text(condition))
            result["truth"] = truth(condition)
            result["may_raise"] = may_raise(condition)
            result["effect_ranges"] = (
                [[condition.start_byte, condition.end_byte]] if condition else []
            )
            error = base(node, "exception", "Raise AssertionError")
            result.update(yes=[], no=[error])
            return result
        # Do not claim fallthrough through a construct whose abrupt paths aren't modeled.
        if kind in {
            "with_statement",
            "switch_statement",
            "match_statement",
            "labeled_statement",
        }:
            return base(node, "opaque", "Inspect " + kind.replace("_", " "))
        if kind in {
            "function_definition",
            "function_declaration",
            "class_definition",
            "class_declaration",
            "decorated_definition",
        }:
            return base(node, "operation", "Define " + text(field(node, "name")))
        return base(node, "operation")

    if body.type not in {"block", "statement_block"}:
        return [{**base(body, "return", "Return " + text(body)), "implicit": True}]
    return block(body)
