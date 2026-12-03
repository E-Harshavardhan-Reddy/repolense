import unittest

from app.services.python_analyzer import analyze_python_code


class PythonAnalyzerTests(unittest.TestCase):
    def test_route_decorators_support_methods_and_direct_names(self):
        source = '''
@router.api_route("/users", methods=["GET", "POST"])
def users():
    pass

@app.route("/items", methods=["GET"])
def items():
    pass

@route(path="/direct")
def direct():
    pass

@app.get("/users/{user_id}")
def get_user():
    pass
'''
        result = analyze_python_code(source)

        self.assertTrue(result["success"])
        self.assertEqual(
            [
                (route["method"], route["path"], route["function"])
                for route in result["api_routes"]
            ],
            [
                ("GET", "/users", "users"),
                ("POST", "/users", "users"),
                ("GET", "/items", "items"),
                ("GET", "/direct", "direct"),
                ("GET", "/users/{user_id}", "get_user"),
            ],
        )

    def test_all_argument_kinds_and_direct_class_methods_are_reported(self):
        source = '''
def create_user(user_id, /, name, *args, active=True, **kwargs):
    pass

class UserService:
    def get_user(self, user_id, /, *, include=False):
        def inner(value, /, *, enabled=True):
            pass

    async def update_user(self, user_id, *, active):
        pass
'''
        result = analyze_python_code(source)
        functions = {
            function["name"]: function
            for function in result["functions"]
        }

        self.assertEqual(
            functions["create_user"]["arguments"],
            ["user_id", "name", "args", "active", "kwargs"],
        )
        self.assertEqual(
            functions["create_user"]["argument_types"],
            {
                "positional_only": ["user_id"],
                "positional_or_keyword": ["name"],
                "variadic_positional": "args",
                "keyword_only": ["active"],
                "variadic_keyword": "kwargs",
            },
        )
        self.assertEqual(functions["get_user"]["class_name"], "UserService")
        self.assertEqual(
            functions["update_user"]["class_name"],
            "UserService",
        )
        self.assertIsNone(functions["inner"]["class_name"])
        self.assertEqual(result["classes"][0]["methods"], [
            "get_user",
            "update_user",
        ])


if __name__ == "__main__":
    unittest.main()
