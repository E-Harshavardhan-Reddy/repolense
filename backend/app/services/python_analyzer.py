import ast


HTTP_METHOD_DECORATORS = {
    "GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD",
}
ROUTE_DECORATORS = {"ROUTE", "API_ROUTE"}


def get_call_name(node):
    """
    Convert a function call into a readable name.

    Example:
    connect_db()       -> connect_db
    db.get_users()     -> db.get_users
    """
    if isinstance(node, ast.Name):
        return node.id

    if isinstance(node, ast.Attribute):
        parent = get_call_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr

    return None


class PythonAnalyzer(ast.NodeVisitor):

    def __init__(self):
        self.functions = []
        self.classes = []
        self.imports = []
        self.function_calls = []
        self.api_routes = []
        self.class_stack = []
        self.function_depth = 0

    def visit_FunctionDef(self, node):
        self.visit_function(node, is_async=False)

    def visit_AsyncFunctionDef(self, node):
        self.visit_function(node, is_async=True)

    def visit_function(self, node, is_async):
        arguments = (
            node.args.posonlyargs
            + node.args.args
            + ([node.args.vararg] if node.args.vararg else [])
            + node.args.kwonlyargs
            + ([node.args.kwarg] if node.args.kwarg else [])
        )
        class_name = None
        if self.class_stack:
            current_class, class_function_depth = self.class_stack[-1]
            if self.function_depth == class_function_depth:
                class_name = current_class
        self.functions.append({
            "name": node.name,
            "line": node.lineno,
            "end_line": node.end_lineno,
            "arguments": [arg.arg for arg in arguments],
            "argument_types": {
                "positional_only": [
                    arg.arg for arg in node.args.posonlyargs
                ],
                "positional_or_keyword": [
                    arg.arg for arg in node.args.args
                ],
                "variadic_positional": (
                    node.args.vararg.arg if node.args.vararg else None
                ),
                "keyword_only": [
                    arg.arg for arg in node.args.kwonlyargs
                ],
                "variadic_keyword": (
                    node.args.kwarg.arg if node.args.kwarg else None
                ),
            },
            "class_name": class_name,
            "is_async": is_async,
        })

        self.extract_api_routes(node)
        self.function_depth += 1
        try:
            self.generic_visit(node)
        finally:
            self.function_depth -= 1

    def visit_ClassDef(self, node):

        methods = []

        for item in node.body:
            if isinstance(
                item,
                (ast.FunctionDef, ast.AsyncFunctionDef)
            ):
                methods.append(item.name)

        self.classes.append({
            "name": node.name,
            "line": node.lineno,
            "end_line": node.end_lineno,
            "methods": methods,
        })

        self.class_stack.append((node.name, self.function_depth))
        try:
            self.generic_visit(node)
        finally:
            self.class_stack.pop()

    def visit_Import(self, node):

        for alias in node.names:
            self.imports.append({
                "module": alias.name,
                "alias": alias.asname,
                "line": node.lineno,
                "type": "import",
            })

        self.generic_visit(node)

    def visit_ImportFrom(self, node):

        module = node.module or ""

        for alias in node.names:
            self.imports.append({
                "module": module,
                "name": alias.name,
                "alias": alias.asname,
                "line": node.lineno,
                "type": "from_import",
            })

        self.generic_visit(node)

    def visit_Call(self, node):

        call_name = get_call_name(node.func)

        if call_name:
            self.function_calls.append({
                "name": call_name,
                "line": node.lineno,
            })

        self.generic_visit(node)

    def extract_api_routes(self, node):
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call):
                continue

            func = decorator.func
            decorator_name = (
                func.attr.upper()
                if isinstance(func, ast.Attribute)
                else func.id.upper()
                if isinstance(func, ast.Name)
                else None
            )
            if (
                decorator_name not in HTTP_METHOD_DECORATORS
                and decorator_name not in ROUTE_DECORATORS
            ):
                continue

            route = None
            if decorator.args:
                try:
                    route = ast.literal_eval(decorator.args[0])
                except (TypeError, ValueError):
                    pass
            if not isinstance(route, str):
                for keyword in decorator.keywords:
                    if keyword.arg in {"path", "rule"}:
                        try:
                            route = ast.literal_eval(keyword.value)
                        except (TypeError, ValueError):
                            route = None
                        break

            if isinstance(route, str):
                methods = self.get_route_methods(
                    decorator,
                    decorator_name,
                )
                for method in methods:
                    self.api_routes.append({
                        "method": method,
                        "path": route,
                        "function": node.name,
                        "line": decorator.lineno,
                    })

    @staticmethod
    def get_route_methods(decorator, decorator_name):
        if decorator_name in HTTP_METHOD_DECORATORS:
            return [decorator_name]
        methods_keyword = next(
            (
                keyword
                for keyword in decorator.keywords
                if keyword.arg == "methods"
            ),
            None,
        )
        if methods_keyword is None:
            return ["GET"]

        try:
            methods = ast.literal_eval(methods_keyword.value)
        except (TypeError, ValueError):
            return [decorator_name]
        if isinstance(methods, str):
            methods = [methods]
        if isinstance(methods, (list, tuple, set)):
            normalized = [
                method.upper()
                for method in methods
                if isinstance(method, str)
            ]
            return normalized or [decorator_name]
        return [decorator_name]


def analyze_python_code(source_code):

    try:
        tree = ast.parse(source_code)

    except SyntaxError as error:
        return {
            "success": False,
            "error": str(error),
            "error_line": error.lineno,
        }

    analyzer = PythonAnalyzer()
    analyzer.visit(tree)

    return {
        "success": True,
        "functions": analyzer.functions,
        "classes": analyzer.classes,
        "imports": analyzer.imports,
        "function_calls": analyzer.function_calls,
        "api_routes": analyzer.api_routes,
        "summary": {
            "total_functions": len(analyzer.functions),
            "total_classes": len(analyzer.classes),
            "total_imports": len(analyzer.imports),
            "total_function_calls": len(analyzer.function_calls),
            "total_api_routes": len(analyzer.api_routes),
        },
    }